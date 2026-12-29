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
    match = _SET.fullmatch(normalized.rstrip(".!").strip())
    if not match:
        return None
    candidate = match[1].strip(" \"«»")
    name = valid_preferred_name(candidate)
    return ("set", name) if name else None
