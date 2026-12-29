"""Deterministic drafts for new voice rooms with role-scoped Discord access.

A draft is scoped by the existing guild/channel/requester pending-action store.
Only complete explicit requests become reviewed creation plans.
"""
import json
import re

PREFIX = "p1:voice:"
ROLE = r"(?:<@&([0-9]{15,22})>|&([0-9]{15,22})|([0-9]{15,22}))"
_NAME = re.compile(r"[\w -]{1,64}", re.UNICODE)
_START = re.compile(
    r"^(?:(?:قم\s+ب)?(?:انشاء|انشئ|سوي|سو|اعمل|جهز|create)\s+(?:لي\s+)?)?"
    r"(?:روم صوتي|غرف[هة] صوتي[هة]|قنا[هة] صوتي[هة]|فويس|فويز|voice(?: channel)?)"
    r"(?: جديد[هة]?)?\s+(?:و?سميه|و?سميها|اسمه|اسمها|باسم|named)\s+(.+)$", re.I,
)
_ACCESS_START = re.compile(r"(?:^|\s)(?=(?:(?:كل|جميع)\s+)?(?:الاعضاء|الجميع|الكل)\s+)")
_NEW_CATEGORY = re.compile(r"(?:في |تحت |داخل )?قسم جديد(?: (?:باسم|اسمه) (.+))?$")
_DEFAULT = {"افتراضي", "الصلاحيات الافتراضيه", "صلاحيات افتراضيه", "بدون قيود", "للجميع"}
_CANCEL = {"الغاء", "الغي", "وقف الطلب", "cancel"}
_VISIBLE = r"(?:تراه|يراها|يراه|يشوفونه|يشوفونها|يشوفه|يشوفها|يمكنهم (?:رؤيته|رؤيتها|يشوفونه|يشوفونها)|يقدرون يشوفونه)"
_DENIED = r"(?:(?:لا|ما) ?(?:يمكنهم|يمكنها|يمكن|يقدرون) ?(?:الاتصال|الدخول|يتصلون|يدخلون)(?: به| بها| فيه| فيها)?|(?:لا|ما) ?(?:يتصلون|يدخلون)(?: به| بها| فيه| فيها)?)"
_HIDDEN = r"(?:(?:لا|ما) ?(?:يمكنهم|يمكنها|يمكن|يقدرون) ?(?:يشوفونه|يشوفونها|رؤيته|رؤيتها)|(?:لا|ما) ?(?:يشوفونه|يشوفونها|يرونه|يرونها))"
_BASE = r"(?:(?:كل|جميع) )?(?:الاعضاء|الجميع|الكل) "
_VISIBLE_BASE = re.compile(_BASE + _VISIBLE + r" (?:لكن|بس|و) ?" + _DENIED)
_HIDDEN_BASE = re.compile(_BASE + _HIDDEN + r" (?:و?لا|و?ما) ?" + r"(?:(?:يمكنهم|يمكنها|يمكن|يقدرون) ?)?(?:الاتصال|الدخول|يتصلون|يدخلون)(?: به| بها| فيه| فيها)?")
_ROLE_INTRO = re.compile(r"\s+(?:باستثناء|الا|عدا|ضيف|اضف|و?اضف|و?ضيف)\s+")
_ROLE_WORD = r"(?:رتب[هةت]|الرتب[هةت]|رتب|الرول|رول)"
_ROLE_TAIL = re.compile(r"\s+(?:(?:التي|اللي) )?(?:يمكنها|يمكنهم|تقدر|يقدرون) (?:الاتصال|الدخول)(?: به| بها| فيه| فيها)?$")
 
def normalize(text):
    return " ".join(re.sub(r"[\u064b-\u065f\u0670\u0640]", "", str(text)).translate(
        str.maketrans("أإآى", "اااي")).strip(" .،؟").split())

def name_ok(name):
    return (isinstance(name, str) and bool(_NAME.fullmatch(name))
            and any(c.isalnum() for c in name)
            and not re.search(r"(?:^| )(?:احذف|غير|عدل|ثم|بعدها|اعط|نفذ|لا|ما|صلاحيات|الاعضاء)(?: |$)", normalize(name)))

def _roles(text):
    text = _ROLE_TAIL.sub("", text.strip())
    text = re.sub(r"(?<!\w)و?(?=" + _ROLE_WORD + r"(?:\s|$))" + _ROLE_WORD, " ", text)
    ids = []
    for hit in re.finditer(ROLE, text):
        ids.append(next(x for x in hit.groups() if x))
    remaining = re.sub(ROLE, " ", text)
    if re.sub(r"[\s,،+و]", "", remaining) or len(ids) > 8:
        return None
    return list(dict.fromkeys(ids))

def _access(text):
    if text in _DEFAULT:
        return ("default", [])
    parts = _ROLE_INTRO.split(text, maxsplit=1)
    if _VISIBLE_BASE.fullmatch(parts[0]):
        mode = "visible"
    elif _HIDDEN_BASE.fullmatch(parts[0]):
        mode = "hidden"
    else:
        return None
    roles = _roles(parts[1]) if len(parts) == 2 else []
    return (mode, roles) if roles is not None else None

def _new_category(text, name):
    if text in {"قسم جديد انشاء لها", "انشئ لها قسم جديد", "قسم جديد لها", "قسم جديد"}:
        return name
    match = _NEW_CATEGORY.fullmatch(text)
    if match:
        return match[1] or name
    return None

def pack(draft):
    return PREFIX + json.dumps(draft, ensure_ascii=False, separators=(",", ":"))

def unpack(pending):
    if not isinstance(pending, str) or not pending.startswith(PREFIX):
        return None
    try:
        d = json.loads(pending[len(PREFIX):])
        if (set(d) == {"name", "category", "access", "roles"}
                and name_ok(d["name"]) and (d["category"] is None or name_ok(d["category"]))
                and d["access"] in (None, "default", "visible", "hidden")
                and isinstance(d["roles"], list) and len(d["roles"]) <= 8
                and all(isinstance(x, str) and re.fullmatch(r"[0-9]{15,22}", x) for x in d["roles"])):
            return d
    except (TypeError, ValueError, KeyError):
        pass
    return None

def turn(prompt, pending=None):
    """Return (draft, notice); a complete draft has notice=None."""
    if len(prompt) > 800:
        return None
    raw = " ".join(re.sub(r"[\u064b-\u065f\u0670\u0640]", "", prompt).strip(" .،؟").split())
    text = normalize(prompt)
    if pending:
        draft = unpack(pending)
        if draft is None:
            return None
        if text in _CANCEL:
            return (None, "ألغيت طلب إنشاء الروم، ما تغيّر شيء.")
        category = _new_category(text, draft["name"])
        if category and name_ok(category):
            explicit_category = _NEW_CATEGORY.fullmatch(text)
            draft["category"] = raw[explicit_category.start(1):] if explicit_category and explicit_category[1] else draft["name"]
        elif access := _access(text):
            draft["access"], draft["roles"] = access
        elif draft["access"] in ("visible", "hidden") and (roles := _roles(text)):
            draft["roles"] = roles
        else:
            return (draft, "أكمل طلب الروم الحالي بتحديد القسم أو صلاحيات الدخول ومنشن الرتب، أو اكتب إلغاء.")
    else:
        if "؟" in prompt or "?" in prompt:
            return None
        match = _START.fullmatch(text)
        if not match:
            return None
        rest = match[1].strip()
        original_rest = raw[match.start(1):match.end(1)]
        access_start = _ACCESS_START.search(rest)
        head = rest[:access_start.start()].strip(" ،,") if access_start else rest
        original_head = original_rest[:len(head)]
        access = _access(rest[access_start.end():]) if access_start else None
        category = None
        cat = re.search(r"\s+(?:في|تحت|داخل) قسم جديد(?: (?:باسم|اسمه) (.+))?$", head)
        if cat:
            name = original_head[:cat.start()].strip()
            category = original_head[cat.start(1):cat.end(1)] if cat[1] else name
        else:
            name = original_head
        if not name_ok(name) or (category and not name_ok(category)):
            return None
        draft = {"name": name, "category": category, "access": None, "roles": []}
        if access_start and access is None:
            return (draft, "فهمت اسم الروم. وضّح هل يظهر للجميع أو يكون مخفي، ومنشن الرتب المسموح لها بالدخول.")
        if access:
            draft["access"], draft["roles"] = access
    if draft["access"] is None:
        return (draft, "تبيه بصلاحيات افتراضية، أو مرئي للجميع بدون دخول إلا رتب محددة، أو مخفي؟ وتقدر تقول قسم جديد.")
    if draft["access"] != "default" and not draft["roles"]:
        return (draft, "منشن الرتب اللي تقدر تدخل الروم فقط.")
    return (draft, None)
