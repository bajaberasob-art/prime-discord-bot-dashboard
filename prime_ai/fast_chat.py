"""Conservative fast-path classification for harmless, self-contained chat.

This module does not authorize any Discord action. Unrecognized or compound
requests remain on the regular router; no member, role or channel lookup is
inferred from these patterns.
"""
from __future__ import annotations

import re
import unicodedata

_SOCIAL = re.compile(
    r"(?:هلا|هلا والله|يا هلا|مرحبا|اهلا|اهلين|السلام عليكم|عليكم السلام|"
    r"صباح الخير|مساء الخير|صباح النور|مساء النور|كيفك|كيف حالك|كيف الحال|"
    r"وش اخبارك|ايش اخبارك|شخبارك|شلونك|شكرا|شكرا لك|يعطيك العافيه|"
    r"تسلم|تسلمين|الله يعافيك|عافاك الله|مشكور|مشكوره|كفو|كفو عليك|"
    r"تصبح علي خير|مع السلامه|باي|خلنا نسولف|سولف معي|ابي اسولف|ودي اسولف|"
    r"قول نكته|ضحكني|كيف امورك|كيف يومك|وش مسوي|وش تسوي|"
    r"hi|hey|hello|good morning|good evening|how are you|thanks|thank you|good night|bye)"
)
_SELF = re.compile(
    r"(?:وش اسمك|ايش اسمك|شو اسمك|ما اسمك|اسمك ايش|من انت|مين انت|"
    r"وش انت|انت بوت|هل انت بوت|من صنعك|مين صنعك|من طورك|مين طورك|"
    r"من انشاك|مين انشاك|وش تقدر تسوي|وش وظيفتك|ما وظيفتك|"
    r"what is your name|who are you|who made you|are you a bot|what can you do)"
)
_LEXICAL = re.compile(
    r"(?:وش معني|ايش معني|شو معني|ما معني|عرف لي|اشرح معني|ترجم كلمه|"
    r"what does|meaning of|define) [\w\u0600-\u06ff-]{1,45}(?: [\w\u0600-\u06ff-]{1,45}){0,2}(?: mean)?"
)
# Deny even short questions if they can refer to a server object, permission,
# operation, a pending task or a second instruction.
_BLOCK = re.compile(
    r"(?:^|\s)(?:ثم|وبعدين|وبعدها|بعدها|كمان|ايضا|بس|لكن|مع|"
    r"احذف|امسح|حذف|احظر|حظر|اطرد|طرد|عط|اعط|اعطي|ضيف|اضف|ازاله|"
    r"رتبه|رتب|رول|رولات|قناه|قنوات|روم|رومات|قسم|كاتيقوري|كاتجوري|"
    r"سيرفر|السيرفر|سرفر|الصلاحيه|صلاحيات|صلاحياته|اذن|"
    r"اغلق|اقفل|افتح|غير|عدل|انشي|انشاء|نفذ|ارسل|جدول|ذكرني|"
    r"تايم|ميوت|باند|تكت|تذكر|احفظ|عضو|العضو|"
    r"and|then|also|but|delete|ban|kick|role|channel|server|permission|timeout|mute|"
    r"rename|create|send|schedule|member)(?:\s|$)"
)


def normalize(text):
    if not isinstance(text, str) or len(text) > 120 or any(c in text for c in "\n\r<>@#`"):
        return ""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\u0640\u064b-\u065f\u0670]", "", text)
    text = text.translate(str.maketrans("أإآىة", "ااايه"))
    return " ".join(text.strip().rstrip("؟?!.، ").split())


def kind(text):
    value = normalize(text)
    if not value:
        return ""
    if _SOCIAL.fullmatch(value):
        return "social"
    if _SELF.fullmatch(value):
        return "identity"
    if _LEXICAL.fullmatch(value) and not _BLOCK.search(value):
        return "lexical"
    return ""


def eligible(text, *, pending=False, referenced=False, mentions=False):
    """Never bypass routing for ambiguous continuation or targeted requests."""
    return bool(not pending and not referenced and not mentions and kind(text))
