"""Pure, provider-free P1 command recognition. Never executes a Discord action."""
from dataclasses import dataclass
import re
import unicodedata

_TRANSLATE = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹أإآى', '01234567890123456789اااي')
_ID = r'[0-9]{15,22}'
_TARGET = rf'(?:<@!?{_ID}>|{_ID})'
_NUMBERS = {'واحد': 1, 'اثنين': 2, 'ثلاث': 3, 'اربع': 4, 'خمس': 5, 'ست': 6, 'سبع': 7, 'ثمان': 8, 'تسع': 9, 'عشر': 10, 'عشرين': 20, 'ثلاثين': 30, 'عشرون': 20, 'ثلاثون': 30, 'اربعين': 40, 'خمسين': 50, 'ستين': 60, 'سبعين': 70, 'ثمانين': 80, 'تسعين': 90, 'مية': 100, 'مئة': 100, 'مائه': 100, 'صفر': 0}
_UNITS = {'m': 1, 'min': 1, 'د': 1, 'دقيقة': 1, 'دقايق': 1, 'دقائق': 1, 'h': 60, 'ساعة': 60, 'ساعات': 60, 'd': 1440, 'يوم': 1440, 'ايام': 1440}
_NUMBER = r'(?:[0-9]{1,6}|' + '|'.join(_NUMBERS) + ')'
_DURATION = rf'(?P<number>{_NUMBER})\s*(?P<unit>{"|".join(_UNITS)})'
_MUTE = r'(?:تايم\s*اوت|تايم|timeout|ميوت|كتم)'
_UNMUTE = r'(?:عيش|فك\s+(?:الكتم|الميوت|التايم\s*اوت)|ان\s*ميوت|untimeout|unmute)'
_FILL = r'(?:(?:عط|عطي|اعط|اعطي|اعطيني|عطني|ادي|اديه|اديله|سوي|سو|حط|ابغي|ابي|اريد)\s+)?'


@dataclass(frozen=True)
class LocalIntent:
    status: str
    command: str = ''
    arguments: str = ''
    question: str = ''
    confirm: bool = False


def is_question(value: str) -> bool:
    """Check before normalization strips punctuation or an alias replaces it."""
    return any(mark in unicodedata.normalize("NFKC", value) for mark in ("?", "؟", "⸮"))


def normalize(value: str) -> str:
    value = unicodedata.normalize('NFKC', str(value)).translate(_TRANSLATE).casefold()
    value = ''.join(c for c in value if not unicodedata.combining(c) and c != 'ـ')
    return ' '.join(value.split()).strip(' .!؟?،')


# A single wake-name parser is shared by Discord and dashboard sandbox.
# Match whole names only at the beginning, never embedded mentions or substrings.
_P1_WAKE = re.compile(r"^\s*(?:(?:يا|hey|hi|hello|yo)\s+)?(?:p1|aiges|إيجوس|ايجوس|a1|prime|برايم)(?=$|[\s,،:;.!؟?…—-])", re.I)


def strip_p1_wake(text: str) -> tuple[bool, str]:
    value = str(text or "")
    match = _P1_WAKE.match(value)
    if not match:
        return False, value
    return True, value[match.end():].lstrip(" \t,،:;.!…—-").strip()


def _number(value: str) -> int:
    return int(value) if value.isascii() and value.isdigit() else _NUMBERS[value]


def _id(value: str | None) -> str | None:
    if value is None:
        return None
    match = re.fullmatch(rf'(?:<@!?({_ID})>|({_ID}))', str(value))
    return (match.group(1) or match.group(2)) if match else None


def _target(explicit: str | None, reply_id: str | None) -> tuple[str | None, str]:
    mentioned, replied = _id(explicit), _id(reply_id)
    if (explicit and not mentioned) or (reply_id and not replied):
        return None, 'حدد عضواً واحداً بمنشن صحيح.'
    if mentioned and replied and mentioned != replied:
        return None, 'المنشن والرد يشيران إلى عضوين مختلفين؛ من تقصد؟'
    target = mentioned or replied
    return target, '' if target else 'من العضو المقصود؟ اذكره بمنشن.'


def parse_local_intent(prompt: str, *, addressed: bool, reply_id: str | None = None) -> LocalIntent:
    """Return a canonical slash route only for explicitly addressed, complete grammar.

    Caller must enforce guild/channel access, current member resolution, confirmation,
    and existing command policy. No fuzzy matching or external planning here.
    """
    if not addressed or len(prompt) > 300 or '\n' in prompt or '\r' in prompt:
        return LocalIntent('unmatched')
    text = normalize(prompt)
    if not text or is_question(prompt) or any(c in text for c in ('"', "'", '«', '»', '`')):
        return LocalIntent('unmatched')
    if re.search(r'(?:^|\s)(?:لا|لات|مو|مش|ليس|بدون|كيف|هل|ليش|لماذا|لو|اذا|مثلا)(?:\s|$)', text):
        return LocalIntent('unmatched')
    match = re.fullmatch(r'(قفل|اقفل|اغلق|سكر|فتح|افتح|فك قفل)\s+(?:الشات|المحادثة|المحادثه|القناة|القناه|الروم)', text)
    if match:
        return LocalIntent('ready', 'lockdown', 'true' if match[1] in {'قفل', 'اقفل', 'اغلق', 'سكر'} else 'false')
    match = re.fullmatch(rf'(?:نظف|نضف|امسح|احذف|مسح|تنظيف)(?:\s+(?:المحادثة|المحادثه|الشات|الرسائل|الرسايل|الروم|القناة|القناه))?(?:\s+(?:اخر\s+)?(?P<count>{_NUMBER})(?:\s+(?:رسالة|رساله|رسائل|رسايل))?)?', text)
    if match:
        if not match['count']:
            return LocalIntent('clarify', 'clear', question='كم رسالة تريد حذفها من القناة الحالية؟')
        count = _number(match['count'])
        if not 1 <= count <= 100:
            return LocalIntent('blocked', 'clear', question='حدد عدداً من 1 إلى 100.')
        return LocalIntent('ready', 'clear', str(count), confirm=True)
    match = re.fullmatch(rf'{_FILL}{_UNMUTE}(?:\s+(?P<target>{_TARGET}))?', text)
    if match:
        target, question = _target(match['target'], reply_id)
        return LocalIntent('ready', 'untimeout', target, confirm=True) if target else LocalIntent('clarify', 'untimeout', question=question)
    patterns = (
        rf'{_FILL}{_MUTE}(?:\s+(?P<target>{_TARGET}))?(?:\s+(?:لمدة\s+)?{_DURATION})?',
        rf'{_FILL}(?P<target>{_TARGET})\s+{_MUTE}(?:\s+(?:لمدة\s+)?{_DURATION})?',
    )
    for pattern in patterns:
        match = re.fullmatch(pattern, text)
        if not match:
            continue
        target, question = _target(match['target'], reply_id)
        if not target:
            return LocalIntent('clarify', 'timeout', question=question)
        if not match['number']:
            return LocalIntent('clarify', 'timeout', target, 'كم مدة الكتم؟')
        minutes = _number(match['number']) * _UNITS[match['unit']]
        if not 1 <= minutes <= 40320:
            return LocalIntent('blocked', 'timeout', question='مدة الكتم من دقيقة إلى 28 يوماً.')
        return LocalIntent('ready', 'timeout', f'{target} {minutes}')
    match = re.fullmatch(rf'(?:تمهل|سلو مود|slowmode)\s+(?P<count>{_NUMBER})\s*(?P<unit>ثانية|ثواني|دقيقة|دقائق|دقايق|s|m)', text)
    if match:
        seconds = _number(match['count']) * (60 if match['unit'] in {'دقيقة', 'دقائق', 'دقايق', 'm'} else 1)
        if not 0 <= seconds <= 21600:
            return LocalIntent('blocked', question='التمهل من صفر إلى 21600 ثانية.')
        return LocalIntent('ready', 'slowmode', str(seconds), confirm=True)
    if text in {'الغ التمهل', 'الغي التمهل', 'فك التمهل'}:
        return LocalIntent('ready', 'slowmode', '0', confirm=True)
    voice_verbs = {'اكتم مايك': 'vmute', 'كتم مايك': 'vmute',
                   'فك كتم المايك': 'vunmute', 'فك كتم مايك': 'vunmute',
                   'افصل صوتيا': 'vkick', 'افصل من الصوت': 'vkick',
                   'امنع السماع': 'deafen', 'استعد السماع': 'undeafen'}
    voice = "|".join(sorted(map(re.escape, voice_verbs), key=len, reverse=True))
    match = re.fullmatch(rf'(?P<verb>{voice})(?:\s+(?P<target>{_TARGET}))?', text)
    if match:
        target, question = _target(match['target'], reply_id)
        return LocalIntent('ready', voice_verbs[match['verb']], target, confirm=True) if target else LocalIntent('clarify', question=question)
    # Role changes require explicit mentions; never guess a privileged role.
    match = re.fullmatch(rf'(?:عط|اعط|امنح)\s+(?P<member><@!?{_ID}>)\s+(?:رتبة\s+)?(?P<role><@&{_ID}>)', text)
    if match:
        target, question = _target(match['member'], reply_id)
        if not target:
            return LocalIntent('clarify', question=question)
        return LocalIntent('ready', 'give_role', target + ' ' + match['role'][3:-1], confirm=True)
    match = re.fullmatch(rf'(?:اسحب|شيل|ازل)\s+(?:رتبة\s+)?(?P<role><@&{_ID}>)\s+من\s+(?P<member><@!?{_ID}>)', text)
    if match:
        target, question = _target(match['member'], reply_id)
        if not target:
            return LocalIntent('clarify', question=question)
        return LocalIntent('ready', 'take_role', target + ' ' + match['role'][3:-1], confirm=True)
    # Explicit, single-member sanctions. Never infer a target, ban deletion
    # period, or warning reason. The existing Slash callbacks own execution.
    verbs = {"حذر": "warn", "انذر": "warn", "تحذير": "warn",
             "اطرد": "kick", "طرد": "kick", "kick": "kick",
             "احظر": "ban", "حظر": "ban", "باند": "ban", "ban": "ban",
             "اسجن": "jail", "سجن": "jail", "فك السجن": "unjail", "فك سجن": "unjail"}
    sanction = "|".join(sorted(map(re.escape, verbs), key=len, reverse=True))
    match = re.fullmatch(rf'(?P<verb>{sanction})(?:\s+(?P<target>{_TARGET}))?(?:\s+(?:بسبب|السبب)\s+(?P<reason>[^<>]{{1,160}}))?', text)
    if match:
        command = verbs[match['verb']]
        target, question = _target(match['target'], reply_id)
        if not target:
            return LocalIntent('clarify', question=question)
        reason = match['reason']
        if command == 'warn' and not reason:
            return LocalIntent('clarify', question='اذكر العضو وسبب التحذير في طلب واحد.')
        if command == 'unjail' and reason:
            return LocalIntent('blocked', question='فك السجن لا يحتاج إلى سبب.')
        args = target + (' 0' if command == 'ban' else '')
        if reason:
            # No additional targets or argument injection.
            args += ' ' + reason
        return LocalIntent('ready', command, args, confirm=True)
    if re.search(rf'(?:^|\s)(?:{sanction})(?:\s|$)', text):
        return LocalIntent('clarify', question='حدد إجراءً واحداً وعضواً واحداً بمنشن؛ اذكر السبب عند الحاجة.')
    if re.search(rf'(?:^|\s)(?:{_MUTE}|{_UNMUTE}|نظف|نضف|امسح|احذف|قفل|اقفل|افتح)(?:\s|$)', text):
        return LocalIntent('clarify', question='حدد إجراءً واحداً واضحاً مع الهدف والمدة أو العدد عند الحاجة.')
    return LocalIntent('unmatched')



_ALIAS_CANONICAL = {
    "timeout": "تايم", "untimeout": "عيش", "clear": "نظف",
    "lock": "قفل الشات", "unlock": "افتح الشات", "warn": "حذر",
    "kick": "اطرد", "ban": "احظر", "jail": "اسجن", "unjail": "فك السجن",
    "vmute": "اكتم مايك", "vunmute": "فك كتم المايك", "vkick": "افصل صوتيا",
    "deafen": "امنع السماع", "undeafen": "استعد السماع", "slowmode": "تمهل",
}
_ALIAS_FORBIDDEN = {"لا", "مو", "مش", "ليس", "بدون", "كيف", "هل", "ليش",
                    "لماذا", "لو", "اذا", "مثلا", "الغاء", "الغي", "cancel", "p1", "prime", "إيجوس", "ايجوس", "aiges", "a1", "برايم"}


def validate_local_aliases(raw: str) -> dict[str, str]:
    if not isinstance(raw, str) or len(raw) > 2000:
        raise ValueError("invalid_p1_aliases")
    result = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        if line.count("=") != 1:
            raise ValueError("invalid_p1_aliases")
        alias, command = line.split("=", 1)
        alias, command = normalize(alias), command.strip().casefold()
        if (not re.fullmatch(r"[a-z\u0621-\u064a]+(?: [a-z\u0621-\u064a]+){0,3}", alias)
                or len(alias) > 40 or set(alias.split()) & _ALIAS_FORBIDDEN
                or command not in _ALIAS_CANONICAL or alias in result
                or parse_local_intent(alias, addressed=True).status != "unmatched"
                or any(alias.startswith(old + " ") or old.startswith(alias + " ") for old in result)):
            raise ValueError("invalid_p1_aliases")
        result[alias] = command
        if len(result) > 30:
            raise ValueError("invalid_p1_aliases")
    return result


def parse_taught_intent(prompt: str, *, addressed: bool, reply_id=None, aliases="") -> LocalIntent:
    plan = parse_local_intent(prompt, addressed=addressed, reply_id=reply_id)
    if not addressed or plan.status != "unmatched" or not aliases:
        return plan
    if len(prompt) > 300 or "\n" in prompt or "\r" in prompt or is_question(prompt):
        return plan
    value = normalize(prompt)
    if any(c in value for c in ('"', "'", '«', '»', chr(96))):
        return plan
    try:
        mapping = validate_local_aliases(aliases)
    except ValueError:
        return plan
    for alias, command in mapping.items():
        if value == alias or value.startswith(alias + " "):
            suffix = value[len(alias):].strip()
            if command in {"lock", "unlock"} and suffix:
                return LocalIntent("clarify", question="حدد القناة الحالية دون إضافات.")
            return parse_local_intent((_ALIAS_CANONICAL[command] + " " + suffix).strip(),
                                      addressed=True, reply_id=reply_id)
    return plan



def parse_named_intent(prompt: str, members, *, reply_id=None, aliases="") -> LocalIntent:
    """Exact names only, and only when a substitution fits the command grammar.

    Caller supplies a complete, current guild member cache. No fuzzy guesses,
    no replacement in reasons, and no replacement of an explicit ID.
    """
    baseline = parse_taught_intent(prompt, addressed=True, reply_id=reply_id, aliases=aliases)
    if baseline.status == "ready" or len(prompt) > 300 or "\n" in prompt or "\r" in prompt:
        return baseline
    if is_question(prompt) or re.search(_TARGET, prompt):
        return baseline
    value = normalize(prompt)
    if any(c in value for c in ('"', "'", '«', '»', chr(96))):
        return baseline
    # The reason is not a target. Keep it unchanged in each substitution.
    prefix, sep, reason = re.split(r"(\s+(?:بسبب|السبب)\s+)", value, maxsplit=1) if re.search(r"\s+(?:بسبب|السبب)\s+", value) else (value, "", "")
    words = prefix.split()
    if len(words) > 12:
        return baseline
    # Validate possible target positions before scanning the guild member cache.
    # General chat and knowledge questions therefore never scan thousands of names.
    candidates = {}
    spans = set()
    sentinel = "<@123456789012345678>"
    for i in range(len(words)):
        for j in range(i+1, min(len(words), i+4)+1):
            hypothetical = " ".join(words[:i] + [sentinel] + words[j:]) + sep + reason
            parsed = parse_taught_intent(hypothetical, addressed=True, aliases=aliases)
            if parsed.command in {"timeout", "untimeout", "warn", "kick", "ban", "jail", "unjail", "vmute", "vunmute", "vkick", "deafen", "undeafen"} and parsed.status in {"ready", "clarify"}:
                spans.add(" ".join(words[i:j]))
    if not spans:
        return baseline
    for member in members:
        if not re.fullmatch(_ID, str(member.id)):
            continue
        for name in (getattr(member, "name", ""), getattr(member, "display_name", "")):
            key = normalize(name)
            if key in spans and len(key) >= 2:
                candidates.setdefault(key, set()).add(str(member.id))
    found = {}
    for i in range(len(words)):
        for j in range(i+1, min(len(words), i+4)+1):
            key = " ".join(words[i:j])
            for member_id in candidates.get(key, ()):
                revised = " ".join(words[:i] + [f"<@{member_id}>"] + words[j:]) + sep + reason
                # Test grammar without reply first, then explicitly compare reply.
                plan = parse_taught_intent(revised, addressed=True, aliases=aliases)
                if plan.command in {"timeout", "untimeout", "warn", "kick", "ban", "jail", "unjail", "vmute", "vunmute", "vkick", "deafen", "undeafen"} and plan.status in {"ready", "clarify"}:
                    found[(member_id, plan.command, plan.arguments)] = plan
    if len(found) > 1:
        return LocalIntent("clarify", question="الاسم غير فريد؛ حدد العضو بمنشن.")
    if found:
        (member_id, _, _), plan = next(iter(found.items()))
        if reply_id and str(reply_id) != member_id:
            return LocalIntent("clarify", question="الاسم والرد يشيران إلى عضوين مختلفين؛ من تقصد؟")
        return plan
    return baseline



def parse_composite(prompt: str, *, addressed: bool):
    """Bounded channel-only composites; no arbitrary action chaining."""
    if not addressed or not re.search(r"\s+ثم\s+", prompt):
        return None
    parts = re.split(r"\s+ثم\s+", prompt)
    if len(parts) != 2 or len(prompt) > 300:
        return ()
    plans = tuple(parse_local_intent(part, addressed=True) for part in parts)
    if not all(plan.status == "ready" for plan in plans):
        return ()
    first, second = plans
    if ((first.command == "lockdown" and first.arguments == "true" and second.command in {"clear", "slowmode"})
            or (first.command == "slowmode" and second.command == "lockdown" and second.arguments == "false")
            or (first.command == "clear" and second.command == "lockdown" and second.arguments == "false")):
        return plans
    return ()
