"""Compile complete, explicit requests only. No model output may configure jail."""
import re

from . import agent_actions, agent_builder

_START = r"(?:لو سمحت |ممكن )?(?:سوي|سو|جهز|جهّز|ابني|ابن|أنشئ|انشئ|اعمل|create|build)(?: لي|لي)? "
_JAIL = r"(?:السجن|سجن|الجيل|جيل|jail)"
_BIND = re.compile(r"[,، ]+و?اربط(?:ه|ها|هم)? (?:بأمر |بامر |مع أمر |مع امر |ب)" + _JAIL + r"$", re.I)
_CATEGORY = re.compile(_START + r"(?:قنوات )?(?:كاتيجوريجي|كاتيجوري|كاتجوري|كاتيقوري|كتقوري|قسم|تصنيف|category) (?:باسم |اسمه |اسمها )?(.+)", re.I)
_CHILDREN = re.compile(r"\s*(?:[،,:]| و?(?:حط |سوي )?(?:تحته|تحتها|فيه|فيها|يضم|يشمل|مع) )\s*")
_SEPARATOR = re.compile(r"\s*[,،+]\s*|\s+و(?:\s+|(?=شات|فعاليات|[إا]علانات|قناة|روم|صوتي|تسجيل|نتائج))")
_DEFAULT = ["شات السجن", "فعاليات السجن", "إعلانات السجن"]


def _private_layout(text):
    match = re.fullmatch(_START + r"(?:قسم|كاتيجوري) (?:باسم )?([\w-]+) خاص (?:برتب[هة]|لرتب[هة]) (?:جديد[هة] )?(?:باسم |اسمها )?([\w-]+)[،,]? (?:و?فيه|و?تحته|و?حط فيه) (.+)", text)
    if not match or re.search(r"سجن|jail|صلاحيات|موجود[هة]|منشن", text, re.I):
        return None
    category, role, children = match.groups()
    rows = [["role", role, 0, 0], ["category", category, 0, 1]]
    for name in _SEPARATOR.split(children):
        room = re.fullmatch(r"(?:و(?=روم|قناة|صوتي|شات))?(?:(?:روم|قنا[هة]) )?(?:(صوتي[هة]?) )?([\w-]+)", name)
        if not room:
            return None
        rows.append(["voice" if room[1] else "text", room[2], 2, 0])
    return agent_builder.compile_layout(rows)


def layout(prompt):
    """Compile several category clauses atomically and rebase their references."""
    if len(prompt) > 800:
        return None
    clauses = re.split(r"(?:[،,؛;] *| +ثم +| +و)(?:و)?(?=(?:" + _START +
                       r")?(?:قسم|كاتيجوري|تصنيف|category) )", prompt.strip(), flags=re.I)
    if len(clauses) == 1:
        return _section(prompt)
    if len(clauses) > 6 or not re.match(_START, clauses[0], re.I):
        return None
    rows = []
    for clause in clauses:
        steps = _section(clause if re.match(_START, clause, re.I) else "سوي " + clause)
        if not steps or any(s["layout"].get("jail") for s in steps):
            return None
        base = len(rows)
        for step in steps:
            spec = step["layout"]
            rows.append([spec["kind"], step["arguments"]["name"],
                         spec["parent"] and base + spec["parent"],
                         spec["role"] and base + spec["role"]])
    return agent_builder.compile_layout(rows)


def _section(prompt):
    if len(prompt) > 800:
        return None
    text = " ".join(prompt.strip(" .").replace("سوِّ", "سو").replace("سوِّ", "سو").split())
    if local := _private_layout(text):
        return local
    bind = _BIND.search(text)
    body = text[:bind.start()] if bind else text
    template = re.fullmatch(_START + r"(?:قسم|كاتيجوري) (البطولات|الفعاليات|الدعم) (?:كامل|متكامل|بقنواته)", body)
    if template and not bind:
        name = template[1]
        children = {
            "البطولات": ["تسجيل البطولات", "نتائج البطولات", "صوتي مباريات البطولات"],
            "الفعاليات": ["إعلانات الفعاليات", "شات الفعاليات", "صوتي مسرح الفعاليات"],
            "الدعم": ["أسئلة متكررة", "دعم عام"],
        }[name]
    elif re.fullmatch(_START + r"(?:نظام |قسم |كاتيجوري )?" + _JAIL + r"(?: كامل| متكامل| كامل بقنواته)?", body, re.I):
        name, children = "السجن", _DEFAULT
        bind = bind or "نظام " in body or "كامل" in body
    elif match := _CATEGORY.fullmatch(body):
        parts = _CHILDREN.split(match[1], maxsplit=1)
        if len(parts) != 2:
            return None
        name, rest = parts
        rest = re.sub(r"^(?:و?حط |و?سوي )?(?:تحته |تحتها |فيه |فيها |داخله )?(?:قنوات )?", "", rest)
        children = _SEPARATOR.split(rest)
    else:
        return None
    jail = bool(re.fullmatch(_JAIL, name, re.I))
    if not jail and (bind or re.search(r"سجن|jail|خاص|سري|مخفي|صلاحيات", body, re.I)):
        return None
    rows = [["category", name, 0, 0]]
    for child in children:
        child = re.sub(r"^و(?=شات|فعاليات|[إا]علانات|قناة|روم|صوتي|تسجيل|نتائج)", "", child)
        child = re.sub(r"^(?:قناة|قناه|روم) ", "", child)
        voice = re.match(r"^(?:صوتي[هة]?|voice) ", child)
        label = child[voice.end():] if voice else child
        if (not label or len(label.split()) > 5 or
                re.search(r"(?:^| )و?(?:اسجن|احذف|اربط\w*|خاص\w*|اقفل|افتح|لا|بدون|ثم|بعدها|خلي\w*|اعط\w*|صلاحيات)(?: |$)", label)):
            return None
        if jail and (voice or not re.fullmatch(r"(?:شات|دردشة|فعاليات|[إا]علانات)(?: السجن)?", label)):
            return None
        row = ["voice" if voice else "text", label, 1, 0]
        if row not in rows:
            rows.append(row)
    if jail and bind and not any(r[1].startswith(("شات", "دردشة")) for r in rows[1:]):
        rows.insert(1, ["text", "شات السجن", 1, 0])
    steps = agent_builder.compile_layout(rows)
    if jail:
        for step in steps:
            spec = step["layout"]
            spec["jail"] = "private"
            if bind and spec["kind"] == "text":
                spec["jail"] = "read" if step["arguments"]["name"].startswith(("إعلانات", "اعلانات")) else "chat"
        if bind:
            steps[-1]["layout"]["bind_jail"] = True
    return steps


def actions(prompt, channel_id):
    """Never split a quoted payload, accept only fully understood changes."""
    if len(prompt) > 1500:
        return None
    parts, start = [], 0
    for token in re.finditer(r'"[^"]*"|«[^»]*»|["«»]|(?:[,،]| ثم | وبعدها ) *و?| و(?=اقفل|افتح|غير|قفل|سوي|سو |عط|شيل|اسحب|انشئ|أنشئ)', prompt):
        if token[0][0] in '"«»':
            if len(token[0]) == 1:
                return None
            continue
        parts.append(prompt[start:token.start()])
        start = token.end()
    parts.append(prompt[start:])
    if len(parts) < 2:
        return None
    steps = []
    for part in parts:
        part = part.strip()
        if steps and steps[-1] and steps[-1]["tool"] in {"rename_channel", "set_channel_topic", "set_channel_mode"}:
            cid = steps[-1]["arguments"]["channel_id"]
            if part in {"افتحها", "افتحه", "اقفلها", "اقفله", "قفلها", "قفله"}:
                part = ("افتح" if part.startswith("افتح") else "اقفل") + f" القناة <#{cid}>"
            elif hit := re.fullmatch(r"(?:غير|عدّل|عدل) (اسم|وصف|موضوع)(?:ها|ه) (?:الى|إلى) (.+)", part):
                part = f"غير {hit[1]} القناة <#{cid}> إلى {hit[2]}"
        if steps and steps[-1] and steps[-1]["tool"] in {"assign_role", "remove_role", "set_member_nickname"}:
            uid = steps[-1]["arguments"]["user_id"]
            if hit := re.fullmatch(r"(?:غير|عدل) (?:اسمه|لقبه) (?:الى|إلى) (.+)", part):
                part = f"غير لقب <@{uid}> إلى {hit[1]}"
            elif hit := re.fullmatch(r"(?:عطه|عطيه) (?:رتب[هة] )?(<@&[0-9]{15,22}>)", part):
                part = f"عط <@{uid}> رتبة {hit[1]}"
        steps.append(agent_actions.explicit_action(part, channel_id))
    # An implicit channel after creation could mean the new channel, not the current one.
    if any(s and s["tool"] == "create_channel" for s in steps) and any(
        s and "channel_id" in s["arguments"] and "<#" not in part for part, s in zip(parts, steps)
    ):
        return None
    if all(s and s["tool"] in {
        "rename_channel", "set_channel_mode", "set_channel_topic", "create_role",
        "create_channel", "set_member_nickname", "assign_role", "remove_role",
    } for s in steps):
        return steps
    return None
