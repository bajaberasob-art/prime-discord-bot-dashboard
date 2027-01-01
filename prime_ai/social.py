"""AIGES SOCIAL: isolated policy, lightweight attention and process-local metrics.

No message text is retained by the attention engine. All durable conversation
storage remains scoped to public_chat and the existing member consent policy.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
import re
import time

DEFAULTS = {
    "style": "adaptive", "length": 40, "humor": 45, "emoji": 20,
    "initiative": 65, "attention": "smart", "mood": True,
    "room_cooldown": 4, "member_cooldown": 8, "anti_spam": True,
    "memory": True, "personalization": True, "shared_context": True,
    "long_memory": True, "typing": True,
    "identity_memory": True, "group_depth": 16, "public_persona": "",
}
STYLES = {
    "friendly": "ودود وعفوي، لا يتكلف الرسمية",
    "playful": "مرح وخفيف الظل دون سخرية جارحة",
    "formal": "هادئ ومحترم وواضح",
    "adaptive": "يتكيف مع لغة وأسلوب الرسالة الحالية وتفضيلات العضو العامة دون افتراض شخصيته",
}
INT_RANGES = {"length": (0,100), "humor": (0,100), "emoji": (0,100),
              "initiative": (0,100), "room_cooldown": (1,60), "member_cooldown": (1,120), "group_depth": (1,24)}

def normalize(value=None):
    if value is None:
        value = {}
    if not isinstance(value, dict) or set(value) - set(DEFAULTS):
        raise ValueError("invalid_social_settings")
    cfg = {**DEFAULTS, **value}
    if not isinstance(cfg["style"], str) or cfg["style"] not in STYLES or cfg["attention"] not in ("smart", "all", "addressed"):
        raise ValueError("invalid_social_style")
    for key, (low, high) in INT_RANGES.items():
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError("invalid_social_" + key)
    for key, default in DEFAULTS.items():
        if type(default) is bool and type(cfg[key]) is not bool:
            raise ValueError("invalid_social_" + key)
    if not isinstance(cfg["public_persona"], str) or len(cfg["public_persona"]) > 4000:
        raise ValueError("invalid_social_public_persona")
    return cfg

def settings(config):
    return normalize(config.get("social", {}))

def reply_chars(cfg):
    return 120 + cfg["length"] * 480 // 100

def reply_tokens(cfg):
    return 64 + cfg["length"] * 116 // 100

_QUESTION = re.compile(r"(?:[?؟]|^(?:وش|ايش|إيش|كيف|هل|وين|من|متى|كم|ليش|ليه|لماذا|ما هو|what|why|how|where|when|who|can you)(?:\s|$))", re.I)
_GREETING = re.compile(r"^(?:السلام عليكم|هلا|اهلا|أهلا|مرحبا|صباح الخير|مساء الخير|hello|hi|hey)(?:\s|$|[!،.])", re.I)
_LOW_SIGNAL = re.compile(r"^(?:[\W_]+|(?:هههه+|اوك|اوكي|تمام|طيب|يب|اي|ok|lol|😂|👍)[\s!.؟?]*)$", re.I)
_SERIOUS = re.compile(r"(?:مشكلة|مشكلتي|تعبان|حزين|زعلان|خايف|محتاج مساعد|urgent|serious|sad|help me)", re.I)
_PLAYFUL = re.compile(r"هههه|😂|🤣|\blol\b|طقطق", re.I)

def mood_hint(prompt):
    if _SERIOUS.search(prompt):
        return "الرسالة تطلب دعمًا أو تحمل كلامًا جديًا: ساعد بهدوء وبلا مزاح"
    if _PLAYFUL.search(prompt):
        return "الرسالة فيها مزاح ظاهر: خذ المزاح بخفة وأدب"
    return "حوار عادي؛ لا تستنتج مشاعر أو صفات شخصية بلا دليل"

def style_instruction(cfg, prompt):
    return (
        f"أسلوب AIGES SOCIAL: {STYLES[cfg['style']]}. "
        f"طول الرد أقصاه {reply_chars(cfg)} حرف؛ أعط الجواب أولًا. "
        f"المزاح {cfg['humor']} من 100 والإيموجي {cfg['emoji']} من 100؛ "
        "إذا كانت القيمة صفرًا لا تستخدمه، ولا تكرر التحية. "
        "راعِ تفضيل العضو الصريح إذا توفر دون إظهار بيانات خاصة. "
        + (mood_hint(prompt) + "." if cfg["mood"] else "")
    )

@dataclass
class Room:
    seen: int = 0
    skipped: int = 0
    replied: int = 0
    errors: int = 0
    active: int = 0
    elapsed_ms: int = 0
    tokens: int = 0
    metered: int = 0
    requests: int = 0
    last_reply: float = -10000
    last_member: int | None = None
    members: OrderedDict = field(default_factory=OrderedDict)
    legacy_corrections: OrderedDict = field(default_factory=OrderedDict)

class Attention:
    """Synchronous reservation makes bursts safe even across concurrent tasks."""
    def __init__(self, clock=time.monotonic, maximum_rooms=256):
        self.clock = clock
        self.rooms = OrderedDict()
        self.maximum_rooms = maximum_rooms
        self.started = clock()

    def _room(self, key):
        room = self.rooms.get(key)
        if room is None:
            if len(self.rooms) >= self.maximum_rooms:
                idle = next((k for k,r in self.rooms.items() if not r.active), None)
                if idle is None:
                    return None
                del self.rooms[idle]
            room = self.rooms[key] = Room()
        self.rooms.move_to_end(key)
        return room

    def begin(self, key, member, message_id, prompt, cfg, *, addressed=False, explicit=False, human_reply=False):
        room = self._room(key)
        if room is None:
            return None
        room.seen += 1
        now = self.clock()
        previous = room.members.get(member)
        digest = hashlib.blake2s(prompt.casefold().strip().encode(), digest_size=12).digest()
        def skip():
            room.skipped += 1
            return None
        if not prompt.strip() or room.active >= 2:
            return skip()
        if not addressed:
            if cfg["attention"] == "addressed":
                return skip()
            if room.active or now-room.last_reply < cfg["room_cooldown"]:
                return skip()
            if previous and now-previous[0] < cfg["member_cooldown"]:
                return skip()
            if cfg["anti_spam"] and previous and previous[1] == digest and now-previous[0] < 90:
                return skip()
            if cfg["attention"] == "smart":
                if human_reply:
                    return skip()
                continuation = room.last_member == member and now-room.last_reply < 90
                opener = _GREETING.search(prompt) or _QUESTION.search(prompt)
                if not continuation and not opener:
                    if _LOW_SIGNAL.fullmatch(prompt) or len(prompt.strip()) < 3:
                        return skip()
                    chance = int.from_bytes(hashlib.blake2s(str(message_id).encode(), digest_size=2).digest(), "big") % 100
                    if chance >= cfg["initiative"]:
                        return skip()
        elif not explicit and cfg["anti_spam"] and previous and previous[1] == digest and now-previous[0] < 5:
            return skip()
        room.active += 1
        room.members[member] = (now, digest)
        room.members.move_to_end(member)
        while len(room.members) > 128:
            room.members.popitem(last=False)
        return room, now, member

    def may_correct_legacy(self, key, member):
        room = self._room(key)
        if room is None:
            return False
        return self.clock() - room.legacy_corrections.get(member, -100000) >= 600

    def corrected_legacy(self, key, member):
        room = self._room(key)
        if room is not None:
            room.legacy_corrections[member] = self.clock()
            room.legacy_corrections.move_to_end(member)
            while len(room.legacy_corrections) > 128:
                room.legacy_corrections.popitem(last=False)

    def finish(self, reservation, outcome):
        room, started, member = reservation
        room.active = max(0, room.active-1)
        if outcome == "reply":
            room.replied += 1
            room.elapsed_ms += max(0, int((self.clock()-started)*1000))
            room.last_reply = self.clock()
            room.last_member = member
        elif outcome == "error":
            room.errors += 1
        else:
            room.skipped += 1

    def record_usage(self, key, tokens):
        room = self.rooms.get(key)
        if room is not None:
            room.requests += 1
            if type(tokens) is int and tokens >= 0:
                room.tokens += tokens
                room.metered += 1

    def snapshot(self, key):
        room = self.rooms.get(key) or Room()
        return {"seen": room.seen, "replied": room.replied, "skipped": room.skipped,
                "errors": room.errors, "active": room.active,
                "avg_ms": round(room.elapsed_ms / room.replied) if room.replied else None,
                "tokens": room.tokens, "metered": room.metered, "requests": room.requests,
                "uptime_seconds": int(self.clock()-self.started)}

ATTENTION = Attention()

