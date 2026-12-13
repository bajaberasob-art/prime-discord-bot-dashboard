"""Model-assisted language interpretation. Model output is a proposal, not an action.

Only the current message is sent to local inference. IDs never originate from
the model; the trusted parser and the router own arguments and confirmation.
"""
from dataclasses import dataclass, replace
import json
import re

from prime_p1_local import LocalIntent, normalize, parse_local_intent

# Finite capabilities, unlimited natural-language phrasings. No dynamic command
# names, tool arguments, SQL, Python, shell commands or arbitrary callbacks.
_MEMBER = {"timeout": "تايم", "untimeout": "عيش", "warn": "حذر",
           "kick": "اطرد", "ban": "احظر", "jail": "اسجن", "unjail": "فك السجن",
           "vmute": "اكتم مايك", "vunmute": "فك كتم المايك", "vkick": "افصل صوتيا",
           "deafen": "امنع السماع", "undeafen": "استعد السماع"}
_CHANNEL = {"lock": "قفل الشات", "unlock": "افتح الشات", "clear": "نظف", "slowmode": "تمهل"}
_ROLE = {"give_role", "take_role"}
_READ = {
    "my_level": "مستواي", "my_roles": "رتبي", "my_tickets": "تذاكري",
    "my_wallet": "رصيدي", "my_application": "حالة طلبي", "games": "الالعاب المتاحة",
    "rules": "القوانين", "events": "الفعاليات", "applications": "التقديم",
    "support": "الدعم", "store": "وين المتجر", "members": "عدد الاعضاء",
    "server": "اسم السيرفر", "permissions": "وش صلاحياتك", "help": "وش تقدر تسوي",
    "timeout_help": "كيف اعطي تايم", "clear_help": "كيف انظف الشات",
    "lock_help": "كيف اقفل الشات",
}
_ACTIONS = frozenset(_MEMBER) | frozenset(_CHANNEL) | _ROLE
_ENTRY = {"arcade": "افتح قائمة الالعاب", "profile": "اعرض بروفايلي",
          "rank": "اعرض بطاقة مستواي", "apply": "افتح مركز الخدمات",
          "shop": "افتح متجر الالعاب", "party": "افتح العاب الروم",
          "practice": "افتح التدريب", "history": "سجل مبارياتي",
          "world": "افتح المواجهات العالمية"}

SYSTEM = (
    "Interpret the Arabic or English user's meaning, including dialects and typos. "
    "Return ONLY one JSON object. Never execute or claim execution. "
    'For an explicit request: {"kind":"action","name":"timeout","value":10} '
    "Allowed action names: " + ",".join(sorted(_ACTIONS)) + ". "
    "value is integer minutes for timeout, seconds for slowmode, count for clear; "
    "null if unspecified or not needed. Never invent amounts. No target IDs in JSON. "
    'For a server information question: {"kind":"read","name":"my_level"} '
    "Allowed read names: " + ",".join(_READ) + ". "
    'To open a native service menu: {"kind":"entry","name":"arcade"}. '
    "Allowed entry names: " + ",".join(_ENTRY) + ". "
    'For general chat or a general question: {"kind":"chat","text":"brief Arabic answer"}. '
    'If unclear, multiple actions, negated, hypothetical or quoted: {"kind":"clarify"}. '
    "Questions about how to perform actions are help, not action requests. "
    "Do not invent server facts. Output exactly one object, no Markdown."
)

@dataclass(frozen=True)
class Interpretation:
    plan: LocalIntent | None = None
    query: str | None = None
    text: str | None = None
    entry: str | None = None


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _clarify(question="لم أتأكد من قصدك؛ حدد طلباً واحداً والهدف والمدة أو العدد عند الحاجة."):
    return Interpretation(plan=LocalIntent("clarify", question=question))


def _action_allowed(prompt):
    value = normalize(prompt)
    if (not value or len(prompt) > 500 or "\n" in prompt or "\r" in prompt
            or any(mark in prompt for mark in ('?', '؟', '"', "'", '«', '»', chr(96)))):
        return False
    if re.search(r"(?:^|\s)(?:لا|لات|مو|مش|ليس|بدون|كيف|هل|ليش|لماذا|لو|اذا|مثلا|ثم|وبعدها|وبعدين|not|don't|never|if|how)(?:\s|$)", value):
        return False
    if re.search(r"^(?:وش|ايش|ماذا|متى|وين|اين|كم|ما هو|ما هي)(?:\s|$)", value):
        return False
    if re.search(r"<#\d+>|@everyone|@here", value):
        return False
    return True


def decode(raw, prompt, *, reply_id=None):
    """Validate an untrusted interpretation against actual message evidence."""
    if not isinstance(raw, str) or len(raw) > 1200:
        return None
    try:
        item = json.loads(raw, object_pairs_hook=_unique_keys)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(item, dict):
        return None
    kind = item.get("kind")
    if kind == "clarify" and set(item) == {"kind"}:
        return _clarify()
    if kind == "chat" and set(item) == {"kind", "text"}:
        text = item["text"]
        if isinstance(text, str) and text.strip():
            return Interpretation(text=text.strip()[:900])
        return None
    name = item.get("name")
    if not isinstance(name, str):
        return None
    if kind == "read" and set(item) == {"kind", "name"} and name in _READ:
        # Own-account lookups must not reinterpret explicit third-party targets.
        if re.search(r"<@!?\d{15,22}>|(?<!\d)\d{15,22}(?!\d)", prompt):
            return _clarify("أستطيع عرض بياناتك أنت والمعلومات العامة المسموحة فقط.")
        return Interpretation(query=_READ[name])
    if kind == "entry" and set(item) == {"kind", "name"} and name in _ENTRY:
        if not _action_allowed(prompt) or re.search(r"<[@#]", prompt):
            return _clarify("حدد الخدمة التي تريد فتحها دون أهداف إضافية.")
        from prime_p1_services import entry_command
        return Interpretation(entry=entry_command(_ENTRY[name]))
    if kind != "action" or set(item) != {"kind", "name", "value"} or name not in _ACTIONS:
        return None
    if not _action_allowed(prompt):
        return _clarify("لا أستطيع اعتبار السؤال أو النفي أو الطلب المركب أمراً للتنفيذ.")
    value = item["value"]
    if value is not None and (type(value) is not int or not 0 <= value <= 40320):
        return None
    members = set(re.findall(r"<@!?(\d{15,22})>", normalize(prompt)))
    roles = set(re.findall(r"<@&(\d{15,22})>", normalize(prompt)))
    # Bare IDs are not guessed as members by the model-assisted path.
    if len(members) > 1 or len(roles) > 1:
        return _clarify("حدد هدفاً واحداً بوضوح.")
    if name in _MEMBER or name in _ROLE:
        member = next(iter(members), None)
        if reply_id and member and member != str(reply_id):
            return _clarify("المنشن والرد يشيران إلى عضوين مختلفين؛ من تقصد؟")
        member = member or (str(reply_id) if reply_id else None)
        if not member or not re.fullmatch(r"\d{15,22}", member):
            return _clarify("حدد العضو بمنشن أو رد على رسالته.")
        mention = "<@" + member + ">"
        if name in _ROLE:
            if len(roles) != 1 or value is not None:
                return _clarify("حدد العضو والرتبة بمنشن واضح لكل منهما.")
            role = "<@&" + next(iter(roles)) + ">"
            canonical = f"عط {mention} رتبة {role}" if name == "give_role" else f"اسحب رتبة {role} من {mention}"
        elif roles:
            return _clarify("حدد عضواً واحداً دون منشن رتبة.")
        elif name == "timeout":
            if value is None:
                return Interpretation(plan=LocalIntent("clarify", "timeout", member, "كم مدة الكتم؟"))
            canonical = f"تايم {mention} {value}m"
        elif name == "warn":
            if value is not None:
                return None
            reason = re.search(r"\s(?:بسبب|السبب)\s+([^<>]{1,160})$", normalize(prompt))
            if not reason:
                return _clarify("اذكر العضو وسبب التحذير بوضوح.")
            canonical = f"حذر {mention} بسبب {reason[1]}"
        else:
            if value is not None:
                return None
            canonical = _MEMBER[name] + " " + mention
    else:
        if members or roles:
            return _clarify("هذا إجراء للقناة الحالية؛ أعد الطلب دون أهداف إضافية.")
        if name in {"clear", "slowmode"}:
            if value is None:
                if name == "clear":
                    return Interpretation(plan=LocalIntent("clarify", "clear", question="كم رسالة تريد حذفها؟"))
                return _clarify("حدد مدة التمهل بالثواني أو الدقائق.")
            canonical = f"نظف {value}" if name == "clear" else f"تمهل {value}s"
        else:
            if value is not None:
                return None
            canonical = _CHANNEL[name]
    plan = parse_local_intent(canonical, addressed=True)
    if plan.status == "ready":
        # Even normally immediate actions need a human confirmation when inferred.
        plan = replace(plan, confirm=True)
    if plan.status not in {"ready", "clarify", "blocked"}:
        return None
    return Interpretation(plan=plan)


async def interpret(prompt, config, *, reply_id=None):
    from prime_p1_neural import answer
    raw = await answer(prompt, config, routing=True)
    return decode(raw, prompt, reply_id=reply_id)
