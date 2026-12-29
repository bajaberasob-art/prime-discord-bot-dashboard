"""Explicit, self-owned preferred name requests for the AI member profile."""

from __future__ import annotations

import re
import unicodedata

_MARKS = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_SET = re.compile(
    r"^(?:(?:تذكر|احفظ|سجل|خل في بالك)\s+(?:أن\s+|ان\s+)?|"
    r"(?:please\s+))?"
    r"(?:اسمي(?: المفضل)?|إسمي|نادني|ناديني|تناديني|سميني|سمني|"
    r"(?:أبيك|ابيك|أبغاك|ابغاك|أبغى|ابغى|ابي|أبي)\s+(?:تناديني|تنادي(?:ني)?|تسميني)|"
    r"call me|my name is|my preferred name is)\s*[:：]?\s+(.+)$",
    re.I,
)
_QUERY = re.compile(
    r"^(?:(?:وش|ايش|أيش|شو|شنو|ما|ما هو)\s+(?:هو\s+)?(?:اسمي|إسمي|اسمي المفضل)|"
    r"تذكر\s+اسمي|تعرف\s+اسمي|what(?:'s| is) my (?:preferred )?name)$",
    re.I,
)
_CLEAR = re.compile(
    r"^(?:انس(?:ى|َ)?|امسح|احذف|أحذف|شيل|forget|clear)\s+"
    r"(?:اسمي(?: المفضل)?|إسمي|الاسم المفضل حقي|my (?:preferred )?name)$",
    re.I,
)
# Do not treat questions, conjunctions or imperative clauses as a nickname.
_DISALLOWED = {
    "وش", "ايش", "أيش", "شو", "شنو", "من", "ما", "كيف", "ليش", "هل",
    "و", "بس", "او", "أو", "ثم", "مع", "اذا", "إذا", "ولا", "عشان",
    "احذف", "امسح", "تجاهل", "نفذ", "اعط", "عط", "غير", "بدل",
    "مو", "مش", "هنا", "في", "هذا", "هذي", "هي", "هو", "الحين",
    "انت", "أنت", "انتي", "أنتي", "الروم", "القناة",
    "ignore", "delete", "and", "or", "the", "you", "your", "instructions",
}


def valid_preferred_name(value: object) -> str:
    """Accept a small name-like value, not arbitrary text or instructions."""
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value).strip()
    if not 1 <= len(value) <= 40 or len(value.split()) > 3:
        return ""
    if not any(ch.isalpha() for ch in value):
        return ""
    for ch in value:
        if not (ch.isalpha() or ch.isdecimal() or ch in " _-'’"):
            return ""
    for word in value.split():
        folded = word.casefold()
        if folded in _DISALLOWED or (folded.startswith(("و", "ف")) and folded[1:] in _DISALLOWED):
            return ""
    return value


def preferred_name_request(text: object) -> tuple[str, str] | None:
    raw = str(text or "").strip()
    if len(raw) > 160 or "\n" in raw or "\r" in raw:
        return None
    normalized = _MARKS.sub("", raw)
    normalized = re.sub(r"[ \t]+", " ", normalized).strip()
    query = normalized.rstrip("?؟.!").strip()
    if _QUERY.fullmatch(query):
        return ("get", "")
    if _CLEAR.fullmatch(query):
        return ("clear", "")
    if "?" in normalized or "؟" in normalized:
        return None
    public_match = re.fullmatch(
        r"(?:نادوني|خل الكل يناديني|خلي الكل يناديني|قول للكل ينادوني|my public name is)\s+(.+)",
        normalized.rstrip(".!").strip(), re.I,
    )
    if public_match:
        name = valid_preferred_name(public_match[1].strip(" \"«»"))
        return ("set_public", name) if name else None
    match = _SET.fullmatch(normalized.rstrip(".!").strip())
    if not match:
        return None
    candidate = match[1].strip(" \"«»")
    name = valid_preferred_name(candidate)
    return ("set", name) if name else None


# Fixed, low-risk topics only. Never infer or store sensitive demographics,
# relationships, diagnoses or arbitrary conversation text from member messages.
_INTERESTS = {
    "الألعاب": ("العاب", "الالعاب", "gaming", "games"),
    "Blood Strike": ("بلود سترايك", "blood strike"),
    "GTA": ("gta", "gta v", "جي تي اي"),
    "البرمجة": ("برمجه", "البرمجه", "programming", "coding"),
    "التقنية": ("تقنيه", "التقنيه", "technology", "tech"),
    "التصميم": ("تصميم", "التصميم", "design"),
    "كرة القدم": ("كره القدم", "الكوره", "كوره", "football", "soccer"),
    "الرياضة": ("رياضه", "الرياضه", "sports"),
    "الأنمي": ("انمي", "الانمي", "anime"),
    "الأفلام": ("افلام", "الافلام", "movies", "films"),
    "القراءة": ("قراءه", "القراءه", "reading"),
    "الموسيقى": ("موسيقي", "الموسيقي", "music"),
    "السيارات": ("سيارات", "السيارات", "cars"),
    "العلوم": ("علوم", "العلوم", "science"),
}
DIALECTS = {"السعوديه": "سعودية", "سعوديه": "سعودية", "سعودي": "سعودية",
            "الخليجيه": "خليجية", "خليجيه": "خليجية", "خليجي": "خليجية",
            "اليمنيه": "يمنية", "يمنيه": "يمنية", "يمني": "يمنية",
            "الحضرميه": "حضرمية", "حضرميه": "حضرمية", "حضرمي": "حضرمية",
            "الفصحي": "فصحى", "فصحي": "فصحى"}

def _normalized(value):
    value = _MARKS.sub("", str(value or "")).casefold()
    return " ".join(value.translate(str.maketrans("أإآىة", "ااايه")).strip().split())

def valid_interests(value):
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(x for x in value if isinstance(x, str) and x in _INTERESTS))[:10]

def preference_request(text):
    """Recognize explicit long-term settings; one-off requests are not permanent."""
    raw = str(text or "").strip()
    if len(raw) > 220 or "\n" in raw or "\r" in raw:
        return None
    value = _normalized(raw).rstrip("؟?.!").strip()
    if value in {"وش تفضيلاتي", "اعرض تفضيلاتي", "وش اهتماماتي", "اعرض اهتماماتي", "ذاكرتي المصغره", "my preferences"}:
        return ("get", {})
    if value in {"امسح تفضيلاتي", "احذف تفضيلاتي", "انس تفضيلاتي", "انسي تفضيلاتي", "clear my preferences"}:
        return ("clear", {})
    if value in {"خل اسمي خاص", "خلي اسمي خاص", "لا تشارك اسمي المفضل", "make my name private"}:
        return ("set", {"preferred_name_public": False})
    if "?" in raw or "؟" in raw:
        return None
    match = re.fullmatch(r"(?:تذكر|احفظ|سجل) (?:اني |انا |انني )?(?:احب|اهتم ب|افضل) (.+)", value)
    remove = re.fullmatch(r"(?:انس|انسي|احذف|امسح) (?:اهتمامي ب|اني احب )\s*(.+)", value)
    if match or remove:
        query = (match or remove)[1].strip()
        labels = [label for label, aliases in _INTERESTS.items() if query in aliases or query == _normalized(label)]
        if labels:
            return ("remove_interest" if remove else "add_interest", {"interest": labels[0]})
    # Scope persistent preferences to clear requests directed at the bot.
    prefix = re.fullmatch(r"(?:دايم|دايما|دائما|من اليوم|من الحين|من الان|تذكر اني افضل|احفظ اني افضل|افضل) (.+)", value)
    if not prefix:
        return None
    command = prefix[1]
    if re.fullmatch(r"(?:رد علي |رد |الردود |ردودك تكون |خل ردودك )?(?:مختصره?|باختصار)", command):
        return ("set", {"response_length": "short"})
    if re.fullmatch(r"(?:رد علي |رد |الردود |ردودك تكون |خل ردودك )?(?:مفصله?|بالتفصيل)", command):
        return ("set", {"response_length": "long"})
    if re.fullmatch(r"(?:بدون (?:مزح|طقطقه)|لا (?:تمزح معي|تطقطق علي)|خلك جاد معي|الجدّيه)", command):
        return ("set", {"tone_preference": "serious"})
    if re.fullmatch(r"(?:خلك خفيف معي|امزح معي|طقطق معي|المزح)", command):
        return ("set", {"tone_preference": "playful"})
    if re.fullmatch(r"(?:رد علي )?بدون ايموجي|لا تستخدم ايموجي", command):
        return ("set", {"emoji_usage": 0})
    if re.fullmatch(r"(?:رد علي )?(?:بايموجي|استخدم ايموجي)", command):
        return ("set", {"emoji_usage": 35})
    if re.fullmatch(r"(?:رد علي |كلمني |تكلم معي )?(?:بالانجليزي|بالانجليزيه|انجليزي)", command):
        return ("set", {"language": "English"})
    if re.fullmatch(r"(?:رد علي |كلمني |تكلم معي )?(?:بالعربي|بالعربيه|عربي)", command):
        return ("set", {"language": "Arabic"})
    dialect = re.fullmatch(r"(?:كلمني |رد علي |تكلم معي )?(?:باللهجه |بلهجه |ب)(.+)", command)
    if dialect and dialect[1] in DIALECTS:
        return ("set", {"arabic_dialect": DIALECTS[dialect[1]]})
    return None

def summarize_preferences(profile):
    parts = []
    preferred = valid_preferred_name(profile.get("preferred_name"))
    if preferred:
        parts.append("اسمك المفضل: " + preferred + (" (متاح للسؤال من الأعضاء)" if profile.get("preferred_name_public") is True else " (خاص بالملف)"))
    if profile.get("response_length") in ("short", "long"):
        parts.append("الردود: " + ("مختصرة" if profile["response_length"] == "short" else "مفصلة"))
    if profile.get("tone_preference") in ("serious", "playful"):
        parts.append("الأسلوب: " + ("بدون طقطقة" if profile["tone_preference"] == "serious" else "مزاح خفيف"))
    if profile.get("arabic_dialect") in DIALECTS.values():
        parts.append("اللهجة: " + profile["arabic_dialect"])
    if profile.get("language") in ("Arabic", "English"):
        parts.append("اللغة: " + ("العربية" if profile["language"] == "Arabic" else "الإنجليزية"))
    if profile.get("emoji_usage") == 0:
        parts.append("بدون إيموجي")
    elif profile.get("emoji_usage") == 35:
        parts.append("إيموجي باعتدال")
    interests = valid_interests(profile.get("interests"))
    if interests:
        parts.append("اهتماماتك: " + "، ".join(interests))
    return "\n".join(parts) or "ما عندي تفضيلات محفوظة لك للحين."
