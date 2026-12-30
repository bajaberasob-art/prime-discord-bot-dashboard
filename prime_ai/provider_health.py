"""Per-provider capacity, circuit state, and redacted per-guild metrics."""

import asyncio
import math
from collections import Counter, OrderedDict, deque
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from weakref import WeakKeyDictionary

import aiohttp

from .concurrency import DEFAULT_ACTIVE_REQUESTS

LABELS = {"groq": "Groq", "openrouter": "OpenRouter Free", "cloudflare": "Cloudflare Workers AI",
          "gemini": "Google Gemini", "xkiro": "xKiro", "explabs": "Experiential Labs"}
KEYS = {label: key for key, label in LABELS.items()}
# Experiential is environment-opt-in, and ranks after guild-configured routes.
DEFAULT_ORDER = tuple(key for key in LABELS if key != "explabs")
_header_sink = ContextVar("provider_headers", default=None)
_loops = WeakKeyDictionary()


@dataclass
class Circuit:
    rpm_limit: int | None = None
    inflight: int = 0
    cooldown_until: float = 0
    failures: int = 0
    opened: bool = False
    latency: float = 0
    success: float = 1
    status: int = 503
    limits: dict = field(default_factory=dict)
    minute: deque = field(default_factory=deque)
    day: str = ""
    daily_requests: int = 0

    def prune(self, now):
        while self.minute and self.minute[0][0] <= now - 60:
            self.minute.popleft()

    def available(self, now):
        self.prune(now)
        return (self.cooldown_until <= now and self.inflight < (1 if self.opened else DEFAULT_ACTIVE_REQUESTS)
                and (self.rpm_limit is None or len(self.minute) < self.rpm_limit))


def routes():
    loop = asyncio.get_running_loop()
    if loop not in _loops:
        _loops[loop] = ({}, OrderedDict())
    return _loops[loop]


def circuit(name, model):
    table = routes()[0]
    key = (name, model)
    if key not in table:
        table[key] = Circuit(rpm_limit=300 if name == LABELS["cloudflare"] else
                                   10 if name == LABELS["explabs"] else None)
    return table[key]


def observe_headers(headers):
    sink = _header_sink.get()
    if sink is None or not isinstance(headers, Mapping):
        return
    for name in ("requests", "tokens", "requests-per-minute", "requests-per-day"):
        for kind in ("limit", "remaining"):
            value = str(headers.get(f"x-ratelimit-{kind}-{name}", ""))
            if value.isascii() and value.isdecimal() and len(value) <= 12:
                sink[f"{name}_{kind}"] = int(value)


def retry_delay(raw, default=30):
    try:
        return min(86400, max(1, float(raw)))
    except (TypeError, ValueError):
        try:
            when = parsedate_to_datetime(str(raw))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return min(86400, max(1, (when - datetime.now(timezone.utc)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            return default


def begin(state):
    state.inflight += 1
    day = datetime.now(timezone.utc).date().isoformat()
    if state.day != day:
        state.day, state.daily_requests = day, 0
    state.daily_requests += 1
    attempt = [asyncio.get_running_loop().time(), None]
    state.minute.append(attempt)
    return _header_sink.set({}), attempt


def finish(state, token, *, guild_id, name, model, elapsed, error, tokens=None, fallback=False, cancelled=False):
    state.inflight -= 1
    limits = _header_sink.get()
    header_token, attempt = token
    _header_sink.reset(header_token)
    attempt[1] = tokens if type(tokens) is int else None
    if cancelled:
        return
    if limits:
        state.limits = limits
    state.latency = (state.latency * .8 + elapsed * .2) if state.latency else elapsed
    state.success = state.success * .8 + (0 if error else .2)
    status = getattr(error, "status_code", None)
    if error is None:
        if state.cooldown_until <= asyncio.get_running_loop().time():
            state.failures = 0
            state.opened = False
            state.cooldown_until = 0
        reason = None
    elif status == 429:
        state.status = 429
        delay = retry_delay(getattr(error, "retry_after", None))
        if str(error) == "cloudflare_local_daily_budget":
            now = datetime.now(timezone.utc)
            delay = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
        state.cooldown_until = max(state.cooldown_until, asyncio.get_running_loop().time() + delay)
        state.opened = True
        reason = ("quota" if str(error) in {"cloudflare_local_daily_budget", "xkiro_free_token_quota_exceeded"}
                  else "rate_limit")
    elif status in {401, 402, 403, 404}:
        state.status = status
        delay = max(120, retry_delay(getattr(error, "retry_after", None), default=0))
        state.cooldown_until = max(state.cooldown_until, asyncio.get_running_loop().time() + delay)
        state.opened = True
        reason = f"http_{status}"
    else:
        reason = ("timeout" if isinstance(error, TimeoutError) else
                  "connection" if isinstance(error, aiohttp.ClientError) else
                  f"http_{status}" if status else "invalid_response")
        state.failures += 1
        retry_after = getattr(error, "retry_after", None)
        if state.failures >= 2 or state.opened or retry_after:
            state.status = status or (504 if reason == "timeout" else 503)
            delay = retry_delay(retry_after, default=min(90, 8 * state.failures))
            state.cooldown_until = max(state.cooldown_until, asyncio.get_running_loop().time() + delay)
            state.opened = True
    if guild_id is not None:
        metrics = routes()[1]
        key = (guild_id, name, model)
        entry = metrics.setdefault(key, Counter())
        entry["failed" if reason else "successful"] += 1
        if reason:
            entry[f"reason:{reason}"] += 1
        entry["elapsed_ms"] += int(elapsed * 1000)
        if type(tokens) is int:
            entry["tokens"] += tokens
            entry["metered"] += 1
        entry["fallbacks"] += int(fallback)
        metrics.move_to_end(key)
        if len(metrics) > 2400:
            metrics.popitem(last=False)


def choose(attempts, order):
    rank = {key: index for index, key in enumerate(order)}
    def score(attempt):
        name, model, _ = attempt
        state = circuit(name, model)
        limits = state.limits
        quota_penalty = sum(
            1 for unit in ("requests", "tokens", "requests-per-minute", "requests-per-day")
            if limits.get(f"{unit}_remaining", 1) == 0
        )
        return (rank.get(KEYS[name], len(rank)) * 1.4 + state.inflight * .65
                + (1 - state.success) * 3 + min(state.latency, 8) / 3
                + quota_penalty * 2)
    return min(attempts, key=score)


def snapshot(guild_id, *, xkiro_model=None):
    states, metrics = routes()
    now = asyncio.get_running_loop().time()
    day = datetime.now(timezone.utc).date().isoformat()
    rows = {}
    for (name, model), state in states.items():
        if name == LABELS["xkiro"] and xkiro_model is not None and model != xkiro_model:
            continue
        state.prune(now)
        entry = metrics.get((guild_id, name, model), Counter())
        total = entry["successful"] + entry["failed"]
        # Report the full remaining second, without floating-point boundary noise.
        remaining = max(0.0, state.cooldown_until - now)
        cooldown_seconds = max(1, math.ceil(round(remaining, 6))) if remaining else 0
        rows[KEYS[name]] = {
            "model": model, "inflight": state.inflight,
            "health": "cooldown" if state.cooldown_until > now else "probe" if state.opened else "available",
            "cooldown_seconds": cooldown_seconds,
            "limits": state.limits, "successful": entry["successful"], "failed": entry["failed"],
            "observed_rpm": len(state.minute), "rpm_limit": state.rpm_limit,
            "observed_rpd": state.daily_requests if state.day == day else 0,
            "observed_tpm": sum(value or 0 for _, value in state.minute),
            "average_ms": round(entry["elapsed_ms"] / total) if total else None,
            "success_percent": round(100 * entry["successful"] / total, 1) if total else None,
            "tokens": entry["tokens"], "metered_requests": entry["metered"],
            "fallbacks": entry["fallbacks"],
            "errors": {key.removeprefix("reason:"): count for key, count in entry.items() if key.startswith("reason:")},
        }
    return rows
