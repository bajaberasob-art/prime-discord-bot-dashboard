"""Activity rules. Event time and day boundaries use UTC+3, independent of host TZ."""
from dataclasses import dataclass
import random

GROUPS = {
    "profile": ("profile", "rank"),
    "top": ("top", "leaderboard"),
    "wallet": ("wallet", "work", "daily", "راتب", "مهماتي", "missions"),
    "bank": ("pay", "deposit", "withdraw"),
    "shop": ("shop", "store", "market", "متجر"),
}
TASKS = {"messages": (50, 100), "minutes": (30, 150), "peers": (5, 75)}
LABELS = dict(text="الكتابي", voice="الصوتي", messages="رسائل", minutes="دقائق صوتية",
              peers="أعضاء مختلفون رددت عليهم", complete="جميع المهمات", streak="الاستمرار", level="المستويات")


def defaults():
    rules = {}
    for key, target, amount in [("text", 120, 5), ("voice", 300, 15),
                                ("streak", 7, 500), ("level", 1, 100), ("complete", 1, 250),
                                *((k, *v) for k, v in TASKS.items())]:
        rules[key] = dict(on=True, target=target, low=amount, high=amount)
    return dict(enabled=False, command_channel="", cap=2000, rules=rules, include=[], exclude=[], ignored=[],
                mute=True, deaf=True, boost={}, start=0, hours=0, factor=200,
                routes={k: [] for k in GROUPS}, bypass=[], mode="guide",
                hint="{member} استخدم الأمر في {channel}", ttl=5, bare=False)


def validate(c, channels, texts, roles):
    def number(n, lo, hi):
        if type(n) is not int or not lo <= n <= hi:
            raise ValueError(f"القيمة المطلوبة بين {lo} و{hi}.")

    def ids(items, available):
        if type(items) is not list or any(type(x) is not str or x not in available for x in items):
            raise ValueError("راجع القنوات والرتب المختارة.")
        if len(items) != len(set(items)):
            raise ValueError("اختيار مكرر.")

    def shape(obj, keys):
        if type(obj) is not dict or obj.keys() != set(keys):
            raise ValueError("حدّث الصفحة وأعد المحاولة.")

    if isinstance(c, dict):
        c.setdefault("command_channel", "")
    shape(c, defaults())
    if c["command_channel"] != "":
        ids([c["command_channel"]], texts)
    shape(c["rules"], LABELS)
    shape(c["routes"], GROUPS)
    for k in ("enabled", "mute", "deaf", "bare"):
        if type(c[k]) is not bool:
            raise ValueError("خيار غير صالح.")
    for k, rule in c["rules"].items():
        shape(rule, ("on", "low", "high", "target"))
        if type(rule["on"]) is not bool:
            raise ValueError("راجع تفعيل المكافآت.")
        lower, upper = dict(text=(10, 86400), voice=(60, 86400), minutes=(1, 1440),
                            peers=(1, 100), messages=(1, 10000), streak=(2, 365)).get(k, (1, 1))
        number(rule["target"], lower, upper)
        number(rule["low"], 0, 1000000)
        number(rule["high"], rule["low"], 1000000)
    for key, lo, hi in (("cap", 1, 10000000), ("start", 0, 23), ("hours", 0, 24),
                        ("factor", 100, 500), ("ttl", 1, 60)):
        number(c[key], lo, hi)
    for k in ("include", "exclude"):
        ids(c[k], channels)
    if set(c["include"]) & set(c["exclude"]):
        raise ValueError("لا يمكن احتساب قناة واستثناؤها معًا.")
    for k in ("bypass", "ignored"):
        ids(c[k], roles)
    for targets in c["routes"].values():
        ids(targets, texts)
    if type(c["boost"]) is not dict:
        raise ValueError("راجع مضاعفات الرتب.")
    ids(list(c["boost"]), roles)
    for value in c["boost"].values():
        number(value, 100, 500)
    if c["mode"] not in ("silent", "guide", "delete", "forward"):
        raise ValueError("طريقة توجيه غير صالحة.")
    if type(c["hint"]) is not str or not 1 <= len(c["hint"].strip()) <= 240 or "{channel}" not in c["hint"]:
        raise ValueError("أضف {channel} إلى التنبيه، بحد أقصى 240 حرفًا.")
    return c


def day(ts):
    return (ts + 10800) // 86400


@dataclass(frozen=True)
class Event:
    guild: int
    user: int
    ts: int
    kind: str
    value: int
    boost: int = 100
    digest: str = ""
    peer: int = 0
    source: int = 0


def apply(c, state, e):
    """Apply once. Caller commits state, wallet delta and audit together."""
    today = day(e.ts - 1 if e.kind == "voice" else e.ts)
    if not c["enabled"] or state.get("day", today) > today:
        return {}
    rules = c["rules"]
    if e.kind == "text":
        if e.value <= state.get("msg", 0) or e.ts - state.get("last", -1000) < 8:
            return {}
        recent = {k: t for k, t in state.get("recent", {}).items() if e.ts - t < 120}
        if e.digest in recent:
            return {}
        recent[e.digest] = e.ts
        state.update(msg=e.value, last=e.ts, recent=recent)
    elif e.kind == "voice":
        seconds = min(e.value, e.ts - state.get("tick", 0), 60)
        if seconds <= 0:
            return {}
        state["tick"] = e.ts
    else:
        previous = max(state.get(e.kind, 0), e.source)
        if previous >= e.value:
            return {}
        state[e.kind] = e.value

    if state.get("day") != today:
        state.update(day=today, earned={}, done=[], messages=0, seconds=0, peers=[])
    gains = {}

    def award(k, count=1):
        r = rules[k]
        if not r["on"] or count <= 0:
            return
        left = c["cap"] - sum(state["earned"].values())
        if left <= 0:
            return
        timed = ((e.ts // 3600 + 3 - c["start"]) % 24) < c["hours"]
        scale = e.boost * (c["factor"] if timed else 100)
        amount = min(left, random.randint(r["low"], r["high"]) * count * scale // 10000)
        if amount:
            state["earned"][k] = state["earned"].get(k, 0) + amount
            gains[k] = gains.get(k, 0) + amount

    if e.kind == "text":
        state["messages"] += 1
        if e.peer and e.peer != e.user and e.peer not in state["peers"] and len(state["peers"]) < 100:
            state["peers"].append(e.peer)
        if e.ts - state.get("paid", -86400) >= rules["text"]["target"]:
            award("text")
            state["paid"] = e.ts
    elif e.kind == "voice":
        state["seconds"] += seconds
        count, state["carry"] = divmod(state.get("carry", 0) + seconds, rules["voice"]["target"])
        award("voice", count)
    else:
        award("level", e.value - previous)
        return gains
    if state.get("active") != today:
        state["streak"] = state.get("streak", 0) + 1 if state.get("active") == today - 1 else 1
        state["active"] = today
        if state["streak"] % rules["streak"]["target"] == 0:
            award("streak")
    tasks = progress(state)
    enabled = [k for k in TASKS if rules[k]["on"]]
    for k in enabled:
        if k not in state["done"] and tasks[k] >= rules[k]["target"]:
            state["done"].append(k)
            award(k)
    if enabled and set(enabled) <= set(state["done"]) and "complete" not in state["done"]:
        state["done"].append("complete")
        award("complete")
    return gains


def progress(state):
    return dict(messages=state.get("messages", 0), minutes=state.get("seconds", 0) // 60,
                peers=len(state.get("peers", [])))
