"""Turn-local P1 style hints. Only fixed phrases can enter the system prompt."""
import re
import unicodedata

from .agent_routing import agent_enabled


def _normalize(text):
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"[ـً-ْ]", "", text).translate(str.maketrans("أإآى", "اااي"))


_DIALECTS = {
    "حضرمي": "حضرمية خفيفة",
    "يمني": "يمنية طبيعية",
    "سعودي": "سعودية دارجة",
    "خليجي": "خليجية بسيطة",
    "فصح": "عربية فصحى واضحة",
}
_REQUEST = re.compile(
    r"(?:^|\s)(?:باللهجه\s+|باللهجة\s+|بلهجة\s+|ب(?:ال)?|تكلم\s+|كلمني\s+|رد\s+)"
    r"(?:ال)?(حضرمي|يمني|سعودي|خليجي|فصح)(?:ة|ه|ي)?\b"
)
_SENSITIVE = re.compile(
    r"انتحار|وفاة|\bتوفي\b|\bمات\b|عزاء|مريض|مكتئب|اكتئاب|تنمر|ابتزاز|تحرش|تهديد|"
    r"مضايق|متضايق|مخنوق|زعلان|خايف|مقهور|فضفض|تعبان|حزين|اشتكي|شكوي|"
    r"\b(?:grief|depressed|bullied|harassed|sad|suicidal|died)\b"
)
_SERIOUS = re.compile(
    r"بدون (?:مزح|مزاح|طقطقة|ضحك)|لا (?:تمزح|تمزح معي|تطقطق)|بجدية|خلك جاد|خلنا جد|"
    r"صلاحيات|بلاغ|حظر|باند|عقوبة|تايم اوت|مشكلة|ما يشتغل|تعطل|"
    r"\b(?:serious|no jokes?|permissions|ban|timeout|error)\b"
)
_PLAY = re.compile(r"ه{3,}|😂|🤣|طقطق|امزح|مزح|نكتة|ضحكني|\b(?:lol|lmao|roast|joke)\b")
_GAME = re.compile(r"\b(?:ال)?قيم\b|رانكد|سكواد|نوب|كلتش|هدشوت|بلود سترايك|\b(?:gg|clutch|ranked|squad|blood strike)\b")
_GREET = re.compile(r"(?:هلا+|هلا والله|السلام عليكم|مرحبا|يا هلا|اهلين|كيفك|وش اخبارك|hi|hey|hello)[ !؟?.]*")
_STYLE = {
    "support": "رد بتفهّم وهدوء، اعترف بشعوره دون تهوين، واسأل سؤالاً واحداً إن احتجت. بلا مزاح أو ضحك.",
    "staff": "هذه قناة الإدارة. جاوب باختصار ووضوح، وميّز الاقتراح عن نتيجة التنفيذ. بلا مزاح.",
    "serious": "جاوب بجدية ووضوح. أعطِ أول خطوة مفيدة وتجنب المزاح واللوم.",
    "greeting": "رد بتحية قصيرة على قدّ تحيته، وغيّر الصياغة عن آخر تحية. لا تعرض قائمة خدمات.",
    "play": "جارِ المزحة برد ذكي قصير عن الموقف نفسه. تجنب التجريح أو استهداف شخص آخر. لا تشرح النكتة.",
    "game": "استخدم مفردات اللعب اللي استعملها العضو. تفاعل مع اللقطة دون اختراع نتيجة أو ادعاء أنك شاهدتها.",
    "chat": "سولف بعفوية وخذ آخر نقطة قالها العضو. لا تعِد كلامه ولا تختم كل رسالة بسؤال.",
}


def guidance(text, config, context, personality, preferences, *, mode, internal):
    if (not text or internal or mode not in {"CHAT", "ASSISTANT"}
            or not agent_enabled(config)):
        return ""
    value = _normalize(text)
    staff = str(context.get("channel", {}).get("id", "")) == str(config["talk_channel"]["channel_id"])
    serious = (staff or _SERIOUS.search(value) or context.get("intent") in {"ADMIN_COMMAND", "SERVER_ACTION"}
               or personality.get("seriousness", 0) >= 80)
    humor = personality.get("humor", 35) > 0 and preferences.get("tone_preference") != "serious"
    if _SENSITIVE.search(value):
        tone = "support"
    elif serious:
        tone = "staff" if staff else "serious"
    elif _GREET.fullmatch(value.strip()):
        tone = "greeting"
    elif humor and _PLAY.search(value):
        tone = "play"
    elif _GAME.search(value):
        tone = "game"
    else:
        tone = "chat"

    lines = ["أسلوب A1 لهذه الرسالة فقط", _STYLE[tone]]
    if re.search(r"[\u0600-\u06ff]", value):
        lines.append("جاوب بالعربية الطبيعية. أبقِ الاسم أو المصطلح التقني بلغته فقط إذا احتاجه الرد.")
    if not humor:
        lines.append("التزم برد خالٍ من المزاح حتى لو طلبه العضو.")
    elif preferences.get("tone_preference") == "playful" and tone == "chat":
        lines.append("يفضل العضو المزاح الخفيف إذا ناسَب موضوع الرسالة؛ لا تجعله إلزاميًا.")
    if re.search(r"بالتفصيل|فصل لي|اشرح لي خطوة خطوة|in detail", value):
        lines.append("اشرح بالتفصيل المطلوب حتى لو كان الأسلوب المعتاد مختصراً.")
    elif preferences.get("response_length") == "short" or re.search(r"اختصر|باختصار|الزبدة|briefly", value):
        lines.append("أعطِ الخلاصة في جملة أو جملتين.")
    if (tone == "support" or serious or not config.get("response", {}).get("emoji", True)
            or not personality.get("emoji_usage", 15) or preferences.get("emoji_usage") == 0
            or re.search(r"بدون ايموجي|no emoji", value)):
        lines.append("بدون إيموجي.")
    else:
        lines.append("إن ناسب السياق استخدم إيموجي واحداً كحد أقصى.")

    request = next(reversed(list(_REQUEST.finditer(value))), None)
    dialect = request.group(1) if request else _normalize(
        preferences.get("arabic_dialect") or personality.get("arabic_dialect")
    ).removeprefix("ال").removesuffix("ة")
    if dialect == "فصحي":
        dialect = "فصح"
    if dialect in _DIALECTS:
        lines.append("عند الرد بالعربية استخدم صياغة " + _DIALECTS[dialect] + " دون مبالغة.")
    else:
        lines.append("راعِ اللغة واللهجة المختارة، وإلا جارِ لغة المتحدث ومفرداته بلا افتراض جنسيته.")
    lines.append("السياق الحساس يقدّم على المزاح ولو ضحك العضو. لا تدّع أنك إنسان أو أنك نفّذت إجراء.")
    return "\n".join(lines)
