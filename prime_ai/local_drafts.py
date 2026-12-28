"""Recognise complete literals. Feed them through the same validators as remote drafts."""
import json
import re

from .agent_brain import Decision

_DAYS = ("الاثنين", "الثلاثاء", "الاربعاء", "الخميس", "الجمعة", "السبت", "الاحد")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩أإ", "0123456789اا")
_QUOTE = r'(?:«([^»]+)»|"([^"]+)")'
_CUSTOM = re.compile(r"(سوي|سو|أنشئ|انشئ|اعمل|عدل|عدّل)(?: لي)? (?:أمر|امر) (\.[\w-]+) "
                     r"(?:يرد(?: ب)?|يرسل|يقول|بنتيجة) ?" + _QUOTE +
                     r"(?: مع زر (?:قبول|موافقة) (?:يعطي |يمنح )?(?:رتبة )?<@&[0-9]{15,22}>)?")
_SCHEDULE = re.compile(r"(ذكرني|ذكرنا|ذكّرني|ذكّرنا|ارسل|انشر التوب|انشر|اعلن|اقفل|قفل|اعرض التوب)"
                       r"(?: (?:في )?(هنا|<#[0-9]{15,22}>))? (.+?)(?: " + _QUOTE + r")?")
_SERVICE_EVENT = re.compile(
    r"عند (فتح تذكرة|اغلاق تذكرة|إغلاق تذكرة|وصول تقديم|تقديم طلب)(?: جديد[ةه]?)?(?: لنموذج (?:رقم )?#?([1-9][0-9]{0,8}))?[,،]? "
    r"(?:ارسل|انشر)(?: (?:في )?(هنا|<#[0-9]{15,22}>))? " + _QUOTE)
_JOIN = re.compile(r"(?:اذا انضم عضو|عند دخول عضو|عند انضمام عضو|كل ما يدخل عضو)(?: جديد)?[,،]?"
                   + r" (?:ارسل|انشر)(?: (?:في )?(هنا|<#[0-9]{15,22}>))? " + _QUOTE)


def custom(text):
    match = _CUSTOM.fullmatch(text.strip())
    if not match:
        return None
    return json.dumps(dict(title="", text=match[3] or match[4], icon=False,
                           button="موافق" if "<@&" in text else ""), ensure_ascii=False)


def timing(text):
    text = text.translate(_DIGITS).replace("ً", "").replace("الجمعه", "الجمعة")
    if match := re.fullmatch(r"بعد (\d{1,5}|خمس|عشر|ربع|نص|نصف) *(دقايق|دقائق|دقيقه|دقيقة|ساعه|ساعة|ساعات)", text):
        value, unit = match.groups()
        if value in {"نص", "نصف", "ربع"}:
            if unit not in {"ساعه", "ساعة"}:
                return None
            minutes = 15 if value == "ربع" else 30
        else:
            n = int(value) if value.isdigit() else {"خمس": 5, "عشر": 10}[value]
            minutes = n * (60 if unit.startswith("س") else 1)
        return "once", "+" + str(minutes)
    if text in ("بعد ساعة", "بعد ساعه", "بعد ساعتين", "بعد دقيقتين"):
        return "once", "+" + str({"بعد ساعتين": 120, "بعد دقيقتين": 2}.get(text, 60))
    match = re.fullmatch(r"(كل يوم|يوميا|كل (?:يوم )?\w+) (?:الساع[هة] )?([0-9]{1,2})(?::([0-9]{2}))? ?(مساء|صباحا|صباح|ص|م)?", text)
    if not match:
        return None
    date, hour, minute, part = match.groups()
    hour = int(hour)
    if part:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if part.startswith("م") else 0)
    elif not minute and 1 <= hour <= 12:
        return None
    if hour >= 24 or int(minute or 0) >= 60:
        return None
    clock = f"{hour:02}:{minute or '00'}"
    if date in {"كل يوم", "يوميا"}:
        return "daily", clock
    day = date.split()[-1]
    day = day if day.startswith("ال") else "ال"+day
    if day in _DAYS:
        return "weekly", f"{_DAYS.index(day)} {clock}"


def schedule(request):
    # Normalise syntax only, never the message that will actually be sent.
    if len(request) > 1500 or "\n" in request:
        return None
    raw = request.strip()
    text = raw.translate(_DIGITS)
    conditions = {}
    if conditional := re.fullmatch(r"(?:اذا انضم عضو|عند انضمام عضو)(?: جديد)?(?: عمر حسابه (?:على الاقل |من )?([0-9]{1,4}) (?:يوم|ايام))?(?: وعدد الاعضاء (اقل من|اكثر من) ([0-9]{1,8}))?[,،]? ((?:ارسل|انشر) .+)", text):
        if conditional[1]:
            conditions["age_days"] = int(conditional[1])
        if conditional[2]:
            conditions["below" if conditional[2] == "اقل من" else "above"] = int(conditional[3])
        if conditions:
            raw = "عند انضمام عضو " + raw[conditional.start(4):]
            text = raw.translate(_DIGITS)
    if hit := _SERVICE_EVENT.fullmatch(text):
        target, repeat, when = hit[3], "event", ""
        kind = {"فتح تذكرة": "ticket_open", "اغلاق تذكرة": "ticket_closed",
                "إغلاق تذكرة": "ticket_closed"}.get(hit[1], "application_new")
        if hit[2]:
            if kind != "application_new":
                return None
            conditions["form_id"] = int(hit[2])
    elif hit := _JOIN.fullmatch(text):
        target, kind, repeat, when = hit[1], "join", "event", ""
    elif hit := _SCHEDULE.fullmatch(text):
        verb, target = hit[1], hit[2]
        when_pair = timing(hit[3])
        if not when_pair:
            return None
        repeat, when = when_pair
        kind = ("lock" if verb in {"اقفل", "قفل"} else "top" if verb.endswith("التوب")
                else "remind" if verb.startswith("ذ") else "post")
        if kind == "lock" and not target:
            return None
    else:
        return None
    index = hit.lastindex
    literal = raw[slice(*hit.span(index))] if index in (hit.re.groups-1, hit.re.groups) else ""
    if bool(literal) != (kind in {"join", "post", "remind", "ticket_open", "ticket_closed", "application_new"}):
        return None
    return json.dumps(dict(kind=kind, text=literal, repeat=repeat, when=when, **conditions,
                           target="mention" if target and target.startswith("<") else "here"), ensure_ascii=False)


def route(text):
    if len(text) > 1500:
        return None
    if custom(text):
        return Decision("EDIT_CUSTOM" if text.strip().startswith("ع") else "CUSTOM")
    if schedule(text):
        return Decision("SCHEDULE")
    if text.strip() in {"اعرض المهام", "مهامي المجدولة", "وش المهام المجدولة", "جدول المهام"}:
        return Decision("JOBS")
    if hit := re.fullmatch(r"(وقف|أوقف|اوقف|استأنف|استئناف|الغ|ألغ) المهمة [a-fA-F0-9]{8}", text.strip()):
        return Decision("RESUME_JOB" if hit[1].startswith("است") else
                        "CANCEL_JOB" if hit[1].endswith("لغ") else "PAUSE_JOB")
