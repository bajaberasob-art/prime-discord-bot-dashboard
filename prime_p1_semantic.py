"""Model-assisted language interpretation. Model output is a proposal, not an action.

Only the current message is sent to local inference. IDs never originate from
the model; the trusted parser and the router own arguments and confirmation.
"""
from dataclasses import dataclass, replace
import json
import re

from prime_p1_dialogue import checked_chat, conversation_reply
from prime_p1_local import is_question, LocalIntent, normalize, parse_local_intent

# Finite capabilities, unlimited natural-language phrasings. No dynamic command
# names, tool arguments, SQL, Python, shell commands or arbitrary callbacks.
from prime_p1_registry import _MEMBER, _CHANNEL, _ROLE, _READ, _ACTIONS, entry_catalog

def system_for(available=None):
    entries = entry_catalog()
    actions = sorted(_ACTIONS)
    if available is not None:
        actions = [name for name in actions if name in available["actions"]]
        entries = {name: phrase for name, phrase in entries.items() if name in available["entries"]}
    # Compact instructions reserve context for Arabic user text and output.
    return (
        "P1: Interpret Arabic dialects/English/typos. Output ONE JSON object, no markdown. "
        'Explicit action: {"kind":"action","name":"timeout","value":10}. '
        "Actions: " + ",".join(actions) + ". value=timeout minutes, slowmode seconds, clear count; otherwise null. "
        "Never invent amounts or IDs. "
        'Read server info: {"kind":"read","name":"my_level"}. Reads: ' + ",".join(_READ) + ". "
        'Open menu: {"kind":"entry","name":"arcade"}. Menus: ' + ",".join(entries) + ". "
        'Specific game: {"kind":"game","name":"literal game name from request"}. '
        'Math, jokes, greetings and general chat are never actions. Be respectful, never scold or claim repetition. General chat: {"kind":"chat","text":"short Arabic reply"}. '
        'Two channel steps: {"kind":"batch","steps":[{"name":"lock","value":null},{"name":"clear","value":20}]}. '
        "Only lock then clear/slowmode or clear/slowmode then unlock. "
        'Ambiguous/negated/hypothetical/quoted/other multiple actions: {"kind":"clarify"}. '
        "How-to questions are reads, not actions. Never claim execution or invent server facts."
    )


SYSTEM = system_for()

@dataclass(frozen=True)
class Interpretation:
    plan: LocalIntent | None = None
    query: str | None = None
    text: str | None = None
    entry: str | None = None
    batch: tuple | None = None
    game_name: str | None = None


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _clarify(question="وش تقصد بالضبط؟"):
    return Interpretation(plan=LocalIntent("clarify", question=question))


def _action_allowed(prompt):
    value = normalize(prompt)
    if (not value or is_question(prompt) or len(prompt) > 500 or "\n" in prompt or "\r" in prompt
            or any(mark in prompt for mark in ('?', '؟', '"', "'", '«', '»', chr(96)))):
        return False
    if re.search(r"(?:^|\s)(?:لا|لات|مو|مش|ليس|بدون|كيف|هل|ليش|لماذا|لو|اذا|مثلا|ثم|وبعدها|وبعدين|not|don't|never|if|how)(?:\s|$)", value):
        return False
    if re.search(r"^(?:وش|ايش|ماذا|متى|وين|اين|كم|ما هو|ما هي)(?:\s|$)", value):
        return False
    if re.search(r"<#\d+>|@everyone|@here", value):
        return False
    return True


def _evidence(prompt, name, reply_id):
    """Independently bind the requested verb and its direction to the proposal."""
    plan = parse_local_intent(prompt, addressed=True, reply_id=reply_id)
    if plan.command and plan.status in {"ready", "blocked"}:
        if plan.command == "lockdown":
            return name == ("lock" if plan.arguments == "true" else "unlock")
        return name == plan.command

    # Additional dialect forms not covered by the exact command grammar.
    # A mention or a quantity alone is never an instruction.
    from prime_p1_local import _NUMBER
    text = normalize(prompt)
    person = r"(?: <@!?\d{15,22}>)?"
    room = r"(?:الروم|الشات|القناة|القناه|المحادثة)"
    span = (rf"(?:{_NUMBER}\s*(?:دقيقة|دقيقه|دقايق|دقائق|د|m|min|ساعة|ساعه|ساعات|h|يوم|ايام|d)"
            r"|(?:ربع|نص|نصف) ساع[ةه]|دقيقتين|ساعتين|دقيقة)")
    forms = {
        "timeout": rf"(?:ريحنا من|ريح|ريحه|هجد|اكتم|سكت|عطه تايم){person}(?: (?:لمدة )?{span})?",
        "untimeout": rf"(?:خله يرجع يتكلم|رجع له الكلام|شيل الكتم عن|ارفع الكتم عن){person}",
        "lock": rf"(?:خل|خلي) {room} للقراء[ةه](?: بس| فقط)?",
        "unlock": rf"(?:رجع|افتح) الكلام (?:للروم|للشات|في {room})",
        "clear": rf"(?:شيل|امسح|احذف|نظف)(?: اخر)?(?: {_NUMBER})?(?: من الكلام| من الشات| رسال[ةه]| رسا[ئي]ل)?",
        "slowmode": rf"(?:خل|خلي) كل واحد ينتظر {_NUMBER}\s*(?:ثانية|ثواني|دقيقة|دقائق|دقايق)",
        "give_role": r"(?:خل|خلي) <@!?\d{15,22}> معه <@&\d{15,22}>",
    }
    return name in forms and re.fullmatch(forms[name], text) is not None


def _menu_requested(prompt, phrase):
    from prime_p1_services import entry_command
    text = re.sub(r"^(?:ودي|ابي|ابغي|ممكن|لو سمحت|من فضلك) ", "", normalize(prompt))
    target = entry_command(phrase)
    return bool(target and entry_command(text) == target)


def numeric_evidence(prompt, name):
    """Accept only one explicit, independently parsed amount; never infer defaults."""
    from prime_p1_local import _NUMBERS
    text = normalize(re.sub(r"<[@#][^>]*>", " ", prompt))
    if re.search(r"\d\s*[.,٫]\s*\d|-\s*\d|(?:^|\s)(?:او|بين|تقريبا|حوالي)(?:\s|$)", text):
        return set()
    if name == "clear":
        values = [int(x) for x in re.findall(r"(?<!\w)\d{1,6}(?!\w)", text)]
        values += [_NUMBERS[x] for x in text.split() if x in _NUMBERS]
        return set(values) if len(values) == 1 else set()
    units = {"دقيقة": 60, "دقايق": 60, "دقائق": 60, "دقيقه": 60, "m": 60,
             "min": 60, "د": 60, "ساعة": 3600, "ساعه": 3600, "ساعات": 3600,
             "h": 3600, "يوم": 86400, "ايام": 86400, "d": 86400,
             "ثانية": 1, "ثانيه": 1, "ثواني": 1, "s": 1}
    pattern = r"(?<!\w)(\d{1,6}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + r")\s*(" + "|".join(sorted(units, key=len, reverse=True)) + r")(?!\w)"
    matches = []
    for number, unit in re.findall(pattern, text):
        amount = (int(number) if number.isdigit() else _NUMBERS[number]) * units[unit]
        matches.append(amount)
    for phrase, amount in ((r"ربع\s+ساع[ةه]", 900), (r"نص[ف]?\s+ساع[ةه]", 1800),
                           (r"(?<!\w)دقيقتين(?!\w)", 120), (r"(?<!\w)ساعتين(?!\w)", 7200)):
        matches.extend([amount] * len(re.findall(phrase, text)))
    if not matches:
        if re.search(r"(?<!\w)دقيق[ةه](?!\w)", text):
            matches = [60]
    if len(matches) != 1:
        return set()
    seconds = matches[0]
    if name == "timeout":
        return {seconds // 60} if seconds % 60 == 0 else set()
    return {seconds}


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
    direct = conversation_reply(prompt)
    if direct:
        return Interpretation(text=direct)
    kind = item.get("kind")
    if kind == "clarify" and set(item) == {"kind"}:
        return _clarify()
    if kind == "chat" and set(item) == {"kind", "text"}:
        text = item["text"]
        if isinstance(text, str) and text.strip():
            return Interpretation(text=checked_chat(text))
        return None
    if kind == "batch" and set(item) == {"kind", "steps"}:
        steps = item["steps"]
        clauses = re.split(r"\s+(?:ثم|وبعدها|وبعدين|بعدها)\s+", prompt)
        if not isinstance(steps, list) or len(steps) != 2 or len(clauses) != 2:
            return _clarify("حدد خطوتين واضحتين ومقدار كل خطوة.")
        if any(not isinstance(step, dict) or set(step) != {"name", "value"} or not isinstance(step.get("name"), str) for step in steps):
            return None
        names = tuple(step["name"] for step in steps)
        if names not in {("lock", "clear"), ("lock", "slowmode"), ("clear", "unlock"), ("slowmode", "unlock")}:
            return _clarify("المجموعات المدعومة تخص القناة الحالية فقط.")
        plans = []
        for clause, step in zip(clauses, steps):
            result = decode(json.dumps({"kind": "action", **step}), clause)
            if not result or not result.plan or result.plan.status != "ready":
                return _clarify("تعذر التحقق من إحدى الخطوات؛ حددها بوضوح.")
            plans.append(result.plan)
        return Interpretation(batch=tuple(plans))
    name = item.get("name")
    if not isinstance(name, str):
        return None
    if kind == "read" and set(item) == {"kind", "name"} and name in _READ:
        # Own-account lookups must not reinterpret explicit third-party targets.
        if re.search(r"<@!?\d{15,22}>|(?<!\d)\d{15,22}(?!\d)", prompt):
            return _clarify("أستطيع عرض بياناتك أنت والمعلومات العامة المسموحة فقط.")
        return Interpretation(query=_READ[name])
    if kind == "game" and set(item) == {"kind", "name"}:
        literal = normalize(name)
        if (not _action_allowed(prompt) or not 1 <= len(literal) <= 64
                or not re.fullmatch(r"(?:(?:ودي|ابي|ابغي|ممكن) )?(?:العب|شغل|ابدا|نلعب)(?: لعبة)? "
                                    + re.escape(literal) + r"(?: مع الشباب)?", normalize(prompt))
                or re.search(r"<[@#]", prompt)
                or not re.search(r"(?<!\w)" + re.escape(literal) + r"(?!\w)", normalize(prompt))):
            return _clarify("حدد اسم اللعبة التي تريد تشغيلها بوضوح.")
        return Interpretation(game_name=literal)
    entries = entry_catalog()
    if kind == "entry" and set(item) == {"kind", "name"} and name in entries:
        if not _action_allowed(prompt) or not _menu_requested(prompt, entries[name]) or re.search(r"<[@#]", prompt):
            return _clarify("حدد الخدمة التي تريد فتحها دون أهداف إضافية.")
        from prime_p1_services import entry_command
        return Interpretation(entry=entry_command(entries[name]))
    if kind != "action" or set(item) != {"kind", "name", "value"} or name not in _ACTIONS:
        return None
    value = item["value"]
    if value is not None and (type(value) is not int or not 0 <= value <= 40320):
        return None
    if not _action_allowed(prompt) or not _evidence(prompt, name, reply_id):
        return _clarify("ممكن توضّح قصدك أكثر؟")
    if name in {"clear", "timeout", "slowmode"} and value is not None and value not in numeric_evidence(prompt, name):
        return _clarify("حدّد مقدارًا واحدًا واضحًا لهذا الإجراء.")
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
    result = decode(raw, prompt, reply_id=reply_id)
    # Model hints do not grant a registered command. Reject stale/unavailable
    # proposals before the router's final live policy checks.
    available = config.get("_p1_available")
    if result and available is not None:
        def supported(plan):
            if plan.status != "ready":
                return True
            name = ("lock" if plan.arguments == "true" else "unlock") if plan.command == "lockdown" else plan.command
            return name in available["actions"]
        if result.plan and not supported(result.plan):
            return _clarify("هذا الإجراء غير متاح حالياً.")
        if result.batch and not all(supported(plan) for plan in result.batch):
            return _clarify("إحدى خطوات المجموعة غير متاحة حالياً.")
        if result.entry:
            from prime_p1_services import entry_command
            if not any(key in available["entries"] and entry_command(phrase) == result.entry
                       for key, phrase in entry_catalog().items()):
                return _clarify("هذه الخدمة غير متاحة حالياً.")
    return result
