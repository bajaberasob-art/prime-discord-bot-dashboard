"""Closed set of actions. Schedules use Asia/Aden (UTC+3)."""

from datetime import datetime, timezone, timedelta
import time
from .store import clean, number, require, transaction

DEFAULT = dict(
    enabled=False,
    dual=False,
    world=False,
    channel="",
    staff="",
    greeting="حيّاك",
    edition="",
    stock=30,
    price=100,
    reward=0,
    project="",
    goal=10000,
    question="",
    answer="",
    rules=[],
    aliases="",
    responses=[],
    revision=0,
)
ADEN = timezone(timedelta(hours=3))
EVENTS = ("join", "text", "voice", "weekly", "daily", "raid", "sla", "project")
ACTIONS = ("post", "points", "digest", "tournament", "advice")


def validate(raw):
    require(isinstance(raw, dict))
    cfg = {**DEFAULT, **{k: v for k, v in raw.items() if k in DEFAULT}}
    for k in ("enabled", "dual", "world"):
        require(type(cfg[k]) is bool)
    for k, cap in (
        ("price", 100000),
        ("stock", 10000),
        ("goal", 10000000),
        ("reward", 10),
        ("revision", 2**31),
    ):
        cfg[k] = number(cfg[k], cap, 0 if k in ("reward", "revision") else 1)
    for k in ("channel", "staff"):
        if cfg[k] != "":
            cfg[k] = str(number(cfg[k], 2**63 - 1))
    for k in ("greeting", "edition", "project", "question", "answer"):
        if cfg[k] != "":
            cfg[k] = clean(cfg[k], 180 if k == "question" else 60)
    require(bool(cfg["question"]) == bool(cfg["answer"]), "أدخل اللغز والإجابة معاً")
    require(
        len(cfg["question"].split("|")) == len(cfg["answer"].split("|")) <= 6,
        "طابق عدد الألغاز مع الإجابات حتى ست مراحل",
    )
    if cfg["question"]:
        require(
            all(x.strip() for k in ("answer", "question") for x in cfg[k].split("|"))
        )
    from prime_p1_local import validate_local_aliases

    validate_local_aliases(cfg["aliases"])
    for k in ("rules", "responses"):
        require(isinstance(cfg[k], list) and len(cfg[k]) <= 20)
    responses = {}
    for r in cfg["responses"]:
        require(isinstance(r, dict))
        name = clean(r.get("name"), 32)
        require(name not in responses)
        responses[name] = clean(r.get("text"), 450)
    cfg["responses"] = [dict(name=k, text=v) for k, v in responses.items()]
    rules = []
    for r in cfg["rules"]:
        require(isinstance(r, dict))
        event, action = r.get("event"), r.get("action")
        require(event in EVENTS and action in ACTIONS)
        if action == "points":
            require(event in ("text", "voice"), "النقاط متاحة للترقية فقط")
        if action == "tournament":
            require(event in ("weekly", "daily"), "البطولات للمواعيد فقط")
        if event in ("raid", "sla") or action == "advice":
            require(cfg["staff"], "اختر قناة خاصة للإدارة")
        elif action != "points":
            require(cfg["channel"], "اختر قناة النشر")
        role = r.get("role", "")
        if role != "":
            require(event in ("join", "text", "voice"))
            role = str(number(role, 2**63 - 1))
        rules.append(
            dict(
                event=event,
                action=action,
                role=role,
                threshold=number(r.get("threshold", 1), 10000),
                amount=number(
                    r.get("amount", 10), 100, 2 if action == "tournament" else 1
                ),
                hour=number(r.get("hour", 21), 23, 0),
                day=number(r.get("day", 3), 6, 0),
                text=clean(r.get("text", "PRIME"), 320),
            )
        )
    cfg["rules"] = rules
    return cfg


def match(cfg, event, value=1, roles=(), now=None):
    now = now or datetime.now(ADEN)
    for index, r in enumerate(cfg["rules"]):
        if r["event"] != event or (r["role"] and r["role"] not in roles):
            continue
        if event in ("weekly", "daily") and (
            r["hour"] != now.hour or (event == "weekly" and r["day"] != now.weekday())
        ):
            continue
        if event in ("text", "voice", "raid", "sla") and value < r["threshold"]:
            continue
        yield index, r


async def publish(s, raw, actor, approve=False, owner=False):
    old = await s.get("config", 0, DEFAULT)
    cfg = validate(raw)
    require(cfg["revision"] == old["revision"], "الإعدادات تغيرت. أعد التحميل")
    require(
        owner or approve or cfg["dual"] == old["dual"],
        "تغيير الموافقة الثنائية لمالك السيرفر",
    )
    if old["dual"] and not approve:
        await s.put(
            "pending",
            0,
            dict(actor=str(actor), config=cfg, expires=int(time.time()) + 86400),
        )
        return "pending"
    if approve:
        pending = await s.get("pending")
        require(
            pending
            and pending["actor"] != str(actor)
            and pending["config"] == cfg
            and pending["expires"] > time.time(),
            "يلزم مسؤول آخر وطلب صالح",
        )
    cfg["revision"] += 1
    await s.put(
        "history",
        cfg["revision"],
        dict(
            actor=str(actor),
            at=int(time.time()),
            before=old,
            proposer=pending["actor"] if approve else str(actor),
        ),
    )
    await s.put("config", 0, cfg)
    await s.drop("pending", 0)
    await s.db.execute(
        """DELETE FROM prime_community_state WHERE guild_id=? AND kind='history'
        AND cast(ref as integer)<=?""",
        (s.guild, cfg["revision"] - 40),
    )
    return "saved"


async def reserve(gid, cfg, index, event, scope, uid):
    r = cfg["rules"][index]
    key = f"{event}:{scope}:{index}"
    if r["action"] == "points":
        key = f"reward:{event}:{uid}:{scope}"
    async with transaction(gid, True) as s:
        current = await s.get("config", 0, DEFAULT)
        if (
            not current["enabled"]
            or current["revision"] != cfg["revision"]
            or await s.get("claim", key)
        ):
            return None
        await s.put("claim", key, int(time.time()))
        if r["action"] == "points":
            await s.money(uid, r["amount"], uid, "level_automation", key)
        return key
