"""Bounded P1 conversation and feedback: transient, isolated, no raw failure logs."""
from collections import OrderedDict, Counter
import re
import time
from prime_p1_local import normalize

MAX_SESSIONS = 128
TTL = 180
_MAX_GUILDS = 64
_metrics = OrderedDict()
_feedback = OrderedDict()


def safe_text(value, limit=180):
    # Avoid mentions, identifiers, URLs, credentials, and multiline content.
    value = str(value).strip()
    if (not value or len(value) > limit or re.search(
            r"[@<>]|\d{6,}|https?://|www\.|(?:token|password|secret|api.?key|كلمة السر|كلمة المرور|توكن)", value, re.I)
            or "\n" in value or "\r" in value):
        return None
    return value


class ChatContext:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.items = OrderedDict()

    def get(self, key):
        row = self.items.get(key)
        if not row or row[0] <= self.clock():
            self.items.pop(key, None)
            return ()
        return row[1]

    def clear(self, key):
        self.items.pop(key, None)

    def put(self, key, user, reply):
        user, reply = safe_text(user), safe_text(reply, 240)
        if not user or not reply:
            self.clear(key)
            return
        history = self.get(key)
        self.items.pop(key, None)
        self.items[key] = (self.clock() + TTL, (history + ((user, reply),))[-2:])
        while len(self.items) > MAX_SESSIONS:
            self.items.popitem(last=False)

    def clear_guild(self, guild_id):
        for key in list(self.items):
            if key[0] == guild_id:
                self.clear(key)


def _bucket(store, guild_id, factory):
    if guild_id not in store:
        store[guild_id] = factory()
        while len(store) > _MAX_GUILDS:
            store.popitem(last=False)
    store.move_to_end(guild_id)
    return store[guild_id]


def observe(guild_id, result, elapsed_ms):
    if result not in {"action", "read", "entry", "chat", "clarify", "invalid", "unavailable"}:
        return
    row = _bucket(_metrics, guild_id, Counter)
    row[result] += 1
    row["total"] += 1
    row["latency_ms"] += max(0, min(int(elapsed_ms), 120000))


def snapshot(guild_id):
    row = _metrics.get(guild_id, {})
    total = row.get("total", 0)
    return {"counts": {k: row.get(k, 0) for k in ("action", "read", "entry", "chat", "clarify", "invalid", "unavailable")},
            "total": total, "average_ms": round(row.get("latency_ms", 0) / total) if total else 0,
            "recognized_pct": round(100 * sum(row.get(k, 0) for k in ("action", "read", "entry", "chat")) / total, 1) if total else None}


def feedback(guild_id, prompt, reason):
    # Record only explicitly volunteered samples, not private message history.
    sample = safe_text(normalize(prompt), 120)
    if not sample or reason not in {"clarify", "invalid", "unavailable"}:
        return False
    row = _bucket(_feedback, guild_id, OrderedDict)
    row[sample] = (time.monotonic() + 86400, reason)
    while len(row) > 20:
        row.popitem(last=False)
    return True


def feedback_rows(guild_id):
    row = _feedback.get(guild_id, {})
    now = time.monotonic()
    for sample in list(row):
        if row[sample][0] <= now:
            del row[sample]
    return [{"phrase": sample, "reason": reason} for sample, (_, reason) in row.items()]


def remove_feedback(guild_id, sample):
    return _feedback.get(guild_id, {}).pop(sample, None) is not None
