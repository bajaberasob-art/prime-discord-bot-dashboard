"""xKiro free text chat, with authenticated pricing verification."""

import asyncio
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from weakref import WeakKeyDictionary

import aiohttp

from .errors import AIProviderUnavailable
from .provider_health import observe_headers, retry_delay

BASE_URL = "https://api.xkiro.com/v1"
DEFAULT_MODEL = "qwen/qwen3.8-omni-flash:free"
MODELS = {
    DEFAULT_MODEL: "Qwen 3.8 Omni Flash",
    "qwen/qwen3.8-max:free": "Qwen 3.8 Max",
    "qwen/qwen3.7-plus:free": "Qwen 3.7 Plus",
    "cohere/aya-expanse-32b": "Cohere Aya Expanse 32B",
}
CATALOG_TTL = 30
_accounts = WeakKeyDictionary()


def configured():
    return bool(os.getenv("XKIRO_API_KEY", "").strip())


def seconds_until_reset():
    now = datetime.now(timezone.utc)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return math.ceil((midnight - now).total_seconds())


@dataclass
class Account:
    key: str = field(repr=False)
    catalog: dict = field(default_factory=dict)
    catalog_expires: float = 0
    catalog_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    usage: dict | None = None
    usage_expires: float = 0
    usage_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    blocked_until: float = 0
    qwen_active: int = 0


def _account():
    loop = asyncio.get_running_loop()
    key = os.getenv("XKIRO_API_KEY", "").strip()
    state = _accounts.get(loop)
    if state is None or state.key != key:
        state = _accounts[loop] = Account(key)
    return state


def quota_wait():
    return max(0, math.ceil(_account().blocked_until - asyncio.get_running_loop().time()))


def quota_error():
    error = AIProviderUnavailable("xkiro_free_token_quota_exceeded", status_code=429)
    error.retry_after = quota_wait() or seconds_until_reset()
    return error


def has_capacity(model):
    return not quota_wait() and (not model.startswith("qwen/") or _account().qwen_active < 2)


def _status_error(response, body):
    details = body.get("error") if isinstance(body, dict) else None
    code = response.headers.get("X-Error-Code") or (details.get("code") if isinstance(details, dict) else None)
    if not isinstance(code, str):
        code = None
    status = response.status
    if status == 200:
        status = 429 if code in {"free_token_quota_exceeded", "token_quota_exceeded",
                                 "rate_limit_exceeded", "concurrency_limit_exceeded",
                                 "auto_cooldown", "plan_window_exceeded"} else 502
    known_quota = code == "free_token_quota_exceeded"
    error = AIProviderUnavailable("xkiro_free_token_quota_exceeded" if known_quota else
                                  f"xkiro_status_{status}", status_code=429 if known_quota else status)
    error.retry_after = response.headers.get("Retry-After")
    if not error.retry_after and response.headers.get("X-Should-Retry", "").lower() == "false":
        error.retry_after = 60
    return error


async def _json(session, state, method, path, *, body=None):
    kwargs = {"headers": {"Authorization": f"Bearer {state.key}"},
              "allow_redirects": False}
    if body is not None:
        kwargs["json"] = body
    async with session.request(method, BASE_URL + path, **kwargs) as response:
        if method == "POST":
            observe_headers(response.headers)
        try:
            data = await response.json(content_type=None)
        except (ValueError, aiohttp.ContentTypeError):
            data = None
        if response.status != 200 or (isinstance(data, dict) and data.get("error") is not None):
            error = _status_error(response, data)
            if error.status_code in {401, 402, 403, 404, 429}:
                state.catalog_expires = state.usage_expires = 0
            if str(error) == "xkiro_free_token_quota_exceeded":
                delay = max(seconds_until_reset(), retry_delay(error.retry_after, default=0))
                state.blocked_until = max(state.blocked_until, asyncio.get_running_loop().time() + delay)
                error.retry_after = delay
            raise error
        if not isinstance(data, dict):
            raise AIProviderUnavailable("xkiro_invalid_response", status_code=502)
        return data


def _verified_free(row):
    if (row.get("modality") != "chat" or row.get("access_tier") != "free"
            or row.get("billing") != "free"
            or any(row.get(flag) for flag in ("discontinued", "promotional", "payg",
                                               "pay_as_you_go", "long_context_threshold_tokens"))):
        return False
    price = row.get("pricing")
    return (isinstance(price, dict) and price.get("currency") == "USD"
            and price.get("unit") == "per_1m_tokens" and {"input", "output"} <= price.keys()
            and all(type(value) in {int, float} and value == 0
                    for key, value in price.items() if key not in {"currency", "unit"}))


async def _catalog(session, state):
    loop = asyncio.get_running_loop()
    async with state.catalog_lock:
        if state.catalog_expires > loop.time():
            return state.catalog
        state.catalog = {}
        data = await _json(session, state, "GET", "/models")
        rows = data.get("data")
        if not isinstance(rows, list):
            raise AIProviderUnavailable("xkiro_catalog_unverified", status_code=503)
        for model in MODELS:
            matches = [row for row in rows if isinstance(row, dict) and row.get("id") == model]
            if len(matches) == 1 and _verified_free(matches[0]):
                state.catalog[model] = matches[0]
        state.catalog_expires = loop.time() + CATALOG_TTL
        return state.catalog


async def refresh_usage(session):
    if not configured():
        return
    state = _account()
    async with state.usage_lock:
        now = asyncio.get_running_loop().time()
        if state.usage_expires > now:
            return
        async with asyncio.timeout(3):
            data = await _json(session, state, "GET", "/usage")
        free = data.get("free_tokens")
        if (not isinstance(free, dict) or not {"used_today", "remaining", "limit_per_day"} <= free.keys()
                or type(free["used_today"]) is not int or free["used_today"] < 0
                or any(free[key] is not None and type(free[key]) is not int
                       for key in ("remaining", "limit_per_day"))):
            raise AIProviderUnavailable("xkiro_usage_unavailable", status_code=503)
        state.usage = {"kind": "actual", "used": free["used_today"],
                       "remaining": free["remaining"], "limit": free["limit_per_day"],
                       "checked_at": datetime.now(timezone.utc).isoformat()}
        state.usage_expires = now + min(60, seconds_until_reset())


def usage_snapshot():
    if not configured():
        return None
    state = _account()
    wait = quota_wait()
    usage = state.usage if state.usage_expires > asyncio.get_running_loop().time() else None
    return {**(usage or {"kind": "unknown"}), "cooldown_seconds": wait}


class XKiroProvider:
    async def complete(self, session, payload, *, timeout_seconds):
        model = payload.get("model")
        if not configured() or model not in MODELS or payload.get("response_format"):
            raise AIProviderUnavailable("xkiro_model_unverified", status_code=403)
        messages = payload["messages"]
        if any(item.get("media_parts") or not isinstance(item.get("content"), str)
               or item.get("role") not in {"system", "user", "assistant"} for item in messages):
            raise AIProviderUnavailable("xkiro_text_only", status_code=400)
        state = _account()
        if quota_wait():
            raise quota_error()
        if not has_capacity(model):
            raise AIProviderUnavailable("xkiro_capacity", status_code=503)
        qwen = model.startswith("qwen/")
        state.qwen_active += int(qwen)
        try:
            async with asyncio.timeout(timeout_seconds):
                row = (await _catalog(session, state)).get(model)
                if row is None:
                    raise AIProviderUnavailable("xkiro_model_unverified", status_code=403)
                access = row.get("access")
                if not isinstance(access, dict) or access.get("available") is not True:
                    if isinstance(access, dict) and access.get("reason") == "free_token_quota_exceeded":
                        state.blocked_until = max(state.blocked_until,
                                                  asyncio.get_running_loop().time() + seconds_until_reset())
                        raise quota_error()
                    raise AIProviderUnavailable("xkiro_model_unavailable", status_code=403)
                if quota_wait():
                    raise quota_error()
                body = {"model": model, "messages": [{"role": item["role"], "content": item["content"]}
                                                    for item in messages],
                        "max_tokens": max(1, min(1024, int(payload.get("max_tokens", 320)))),
                        "stream": False}
                if qwen:
                    body["reasoning_effort"] = "off"
                data = await _json(session, state, "POST", "/chat/completions", body=body)
        finally:
            state.qwen_active -= int(qwen)
        try:
            answer = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise AIProviderUnavailable("xkiro_invalid_response", status_code=502) from error
        if not isinstance(answer, str) or not answer.strip():
            raise AIProviderUnavailable("xkiro_empty_response", status_code=502)
        usage = data.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        return answer.strip(), tokens if type(tokens) is int and tokens >= 0 else None
