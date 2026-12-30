"""Deterministic Arabic administrative intake.

This module only compiles the current user's literal request. It never writes to
Discord, changes policy, or asks a model to invent a target. The existing
executor revalidates all IDs, permissions, and confirmations.
"""
from __future__ import annotations

import re
import json
import unicodedata
from dataclasses import dataclass, replace
from typing import Any

from . import agent_actions, category_preview

_ID = r"[0-9]{15,22}"
_MENTION = {
    "member": re.compile(r"<@!?(" + _ID + r")>"),
    "role": re.compile(r"<@&(" + _ID + r")>"),
    "channel": re.compile(r"<#(" + _ID + r")>"),
}
_QUOTES = ('«', '"')
_PREFIX = r"(?:(?:لو سمحت|تكفى|تكفا|ابي|ابغى|ابغي|ودي|اريد|بدي) +)?"
# Only recognize a command shaped like an imperative. A question, negation, or
# future request must not become a write because a word resembles a command.
_QUERY = re.compile(r"^(?:لا|كيف|هل|وش|ايش|شو|ليش|لماذا|ما|اذا|إذا|لو(?! سمحت)|تقدر|تقدرين) +")
_FUTURE = re.compile(r"^(?:بكره|بكرة|غدا|لاحقا)\b|(?:^| )(?:بكره|بكرة|غدا|كل يوم|كل اسبوع|الساعة +[0-9٠-٩]|الساعه +[0-9٠-٩]|بعد +(?:[0-9٠-٩]+ +)?(?:ساعه|ساعة|ساعتين|دقيقه|دقيقة|دقيقتين|يوم|نص ساعة|نص ساعه|ربع ساعة))")
_COMPOUND = re.compile(r"(?:^| )(?:ثم|وبعدها|بعدها|واحذف|وامسح|واحظر|واطرد|وغير|وعدل|واقفل|وافتح|واعط|وعط|وشيل|وسوي|وانشئ|واضف|وارسل)(?: |$)")
_LOCAL_MULTI = frozenset({"rename_channel", "set_channel_topic", "set_channel_mode",
                         "create_channel", "create_role", "edit_role", "set_member_nickname",
                         "assign_role", "remove_role"})

@dataclass(frozen=True)
class Intake:
    canonical: str = ""
    steps: tuple[dict, ...] = ()
    question: str = ""
    missing: tuple[str, str] | None = None
    pending_prompt: str = ""


_FOLD = str.maketrans("أإآى", "اااي")


def _syntax(text):
    """Fold syntax only, retaining raw source for literal labels and messages."""
    return "".join(" " if ch.isspace() else ch.translate(_FOLD) for ch in text)


def _unquote(value):
    value = value.strip()
    if value.startswith("«") and value.endswith("»"):
        return value[1:-1]
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    return value


def _outside(text):
    # Mask literals when checking for a second command or a question.
    return re.sub(r'«[^»\r\n]*»|"[^"\r\n]*"', lambda hit: " " * len(hit[0]), text)


def _literal(value, maximum):
    raw = _unquote(value)
    if (not raw.strip() or len(raw) > maximum or any(unicodedata.category(c) in {"Cc", "Cs"} for c in raw)
            or any(c in raw for c in '«»"')):
        return None
    return raw


def _name_key(value):
    # Arabic diacritics and tatweel are optional for lookup only.
    value = category_preview.name_key(value)
    return "".join(c for c in value.translate(str.maketrans("أإآى", "اااي")) if c != "ـ"
                   and not ("\u064b" <= c <= "\u065f"))


def _target(guild, kind, query, *, category=None, reply_id=None, current_id=None):
    raw = _unquote(query).strip()
    mention = _MENTION[kind].fullmatch(raw)
    if mention:
        if kind == "channel" and category is not None:
            item = next((c for c in getattr(guild, "channels", ()) if str(c.id) == mention[1]), None)
            if item is not None and (getattr(getattr(item, "type", None), "value", None) == 4) != category:
                return "", "المنشن لا يطابق نوع القناة أو القسم المطلوب."
        return mention[1], ""
    if re.fullmatch(_ID, raw):
        return raw, ""
    norm = _name_key(raw)
    if kind == "member" and norm in {"هذا", "هذا الشخص", "هذا العضو", "هالشخص", "العضو هذا", "صاحب الرساله", "صاحب الرسالة"}:
        return (str(reply_id), "") if reply_id else ("", "رد على رسالة العضو نفسه أو منشنه.")
    if kind == "channel" and category is not True and norm in {"هنا", "هذي", "هذي القناه", "هذي القناة", "هذه القناه", "هذه القناة", "القناه الحاليه", "القناة الحالية", "القناه", "القناة", "الروم", "هالروم", "هالقناه"}:
        return (str(current_id), "") if current_id else ("", "منشن القناة المطلوبة.")
    if not norm or any(c in raw for c in "<>@") or norm in {"الكل", "الجميع", "كل الاعضاء", "جميع الاعضاء", "everyone", "here"}:
        return "", "حدد هدفًا واحدًا بالمنشن أو المعرّف."
    attr = {"member": "members", "role": "roles", "channel": "channels"}[kind]
    candidates = list(getattr(guild, attr, ()) or ())
    if kind == "channel" and category is not None:
        candidates = [x for x in candidates if (getattr(getattr(x, "type", None), "value", None) == 4) == category]
    fields = ("name", "display_name", "global_name") if kind == "member" else ("name",)
    matches = {}
    for candidate in candidates:
        cid = str(getattr(candidate, "id", ""))
        if not re.fullmatch(_ID, cid):
            continue
        names = {_name_key(getattr(candidate, f, "") or "") for f in fields}
        if norm in names:
            matches[cid] = candidate
    label = {"member": "العضو", "role": "الرتبة", "channel": "القناة أو القسم"}[kind]
    if len(matches) > 1:
        return "", f"لقيت {len(matches)} أهداف بالاسم نفسه. منشن {label} المطلوب حتى ما أعدل هدفًا غلط."
    if not matches:
        return "", f"ما لقيت {label} بهذا الاسم ضمن البيانات المتاحة. منشنه أو أرسل معرّفه."
    identifier, member = next(iter(matches.items()))
    # A unique display-name match in a partial member cache isn't conclusive.
    if kind == "member" and getattr(guild, "chunked", True) is False and raw.casefold() != str(getattr(member, "name", "")).casefold():
        return "", "قائمة الأعضاء غير مكتملة. منشن العضو للتأكد من هويته."
    return identifier, ""


def _reply_member(message, referenced, bot_id):
    """Use only a verified same-channel reference to a human member."""
    ref = getattr(message, "reference", None)
    if not ref or not referenced or getattr(ref, "message_id", None) != getattr(referenced, "id", None):
        return None
    if (getattr(getattr(referenced, "guild", None), "id", None) != getattr(message.guild, "id", None)
            or getattr(getattr(referenced, "channel", None), "id", None) != getattr(message.channel, "id", None)):
        return None
    author = getattr(referenced, "author", None)
    if not author or getattr(author, "bot", False) or getattr(author, "id", None) == bot_id:
        return None
    return getattr(author, "id", None)


def _canonical(text, channel_id):
    step = agent_actions.explicit_action(text, channel_id)
    if not step:
        return Intake(question="فهمت نوع الإجراء، لكن البيانات ما تطابق الصيغة الآمنة. حدّد الهدف والنص أو المدة المطلوبة.")
    return Intake(canonical=text, steps=(step,))


def _single_impl(prompt, guild, cid, reply_id=None, *, allow_existing=False, failures=None):
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1500 or "\n" in prompt:
        return None
    raw = prompt.strip()
    syntax = _syntax(raw)
    outside = _outside(syntax)
    if ("؟" in outside or "?" in outside or _QUERY.search(syntax)
            or _FUTURE.search(outside) or _COMPOUND.search(outside)):
        return None
    if not allow_existing and agent_actions.explicit_action(raw, cid):
        return None
    if allow_existing and agent_actions.explicit_action(raw, cid):
        return _canonical(raw, cid)
    # Convenience prefix belongs to the syntax only, not the payload.
    lead = re.match(_PREFIX, syntax)
    raw, syntax = raw[lead.end():], syntax[lead.end():]

    def extract(hit, key):
        return raw[slice(*hit.span(key))] if hit.group(key) is not None else ""

    def resolve(kind, query, category=None):
        target, error = _target(guild, kind, query, category=category, reply_id=reply_id, current_id=cid)
        if error and failures is not None:
            failures.append((kind, query))
        return target, error

    def finish(canonical):
        return _canonical(canonical, cid)

    # A direct current-channel instruction may use an unquoted multiword name.
    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|بدل) +(?:اسم +)?(?:القناة|القناه|الروم|هنا) +(?:الي|الى|لـ|to) +(?P<value>.+)", syntax):
        value = _literal(extract(hit, "value"), 100)
        return Intake(question="حدد الاسم الجديد كاملًا.") if not value else finish(f"غير اسم <#{cid}> إلى «{value}»")

    # Rename, close/open, topic, and delete are targeted by ID or exact name.
    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|بدل|اعد تسمية) +(?:اسم +)?(?P<kind>قناة|قناه|الروم|روم|القناة|القناه|قسم|القسم|كاتيجوري|كاتقوري|category|channel) +(?P<target>.+?) +(?:الي|الى|لـ|to) +(?P<value>.+)", syntax, re.I):
        is_category = hit["kind"] in {"قسم", "القسم", "كاتيجوري", "كاتقوري", "category"}
        target, error = resolve("channel", extract(hit, "target"), is_category)
        value = _literal(extract(hit, "value"), 100)
        return Intake(question=error or "حدد الاسم الجديد كاملًا.") if error or not value else finish(f"غير اسم <#{target}> إلى «{value}»")

    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|حدد|اضبط|عين) +(?:اسم +)?(?:وصف|موضوع) +(?:القناة|القناه|قناة|قناه|روم|الروم)(?: +(?P<target>.+?))? +(?:الي|الى|لـ|to) +(?P<value>.+)", syntax):
        target, error = resolve("channel", extract(hit, "target") or "هنا", False)
        value = _literal(extract(hit, "value"), 1024)
        return Intake(question=error or "حدد الوصف الجديد.") if error or not value else finish(f"غير وصف القناة <#{target}> إلى «{value}»")

    if hit := re.fullmatch(r"(?P<verb>افتح|اقفل|قفل|سكر|اغلق|فتح|قفل|lock|unlock) +(?:(?:القناة|القناه|قناة|قناه|الروم|روم) +)?(?P<target>.+)", syntax, re.I):
        # Don't reinterpret creation, scheduled locks or an unspecified noun.
        if re.search(r"(?:باسم|اسمها|اسمه|تحت|داخل) ", outside):
            return None
        target, error = resolve("channel", extract(hit, "target"), False)
        if error and not re.match(r"(?:القناة|القناه|قناة|قناه|الروم|روم|هنا|هذي|هالقناه|هالروم|<#)", syntax.split(" ", 1)[1]):
            return None
        verb = "افتح" if hit["verb"].lower() in {"افتح", "فتح", "unlock"} else "اقفل"
        return Intake(question=error) if error else finish(f"{verb} القناة <#{target}>")

    if hit := re.fullmatch(r"(?:احذف|امسح|حذف) +(?:قناة|قناه|روم|القناة|القناه|الروم) +(?P<target>.+)", syntax):
        target, error = resolve("channel", extract(hit, "target"), False)
        return Intake(question=error) if error else finish(f"احذف القناة <#{target}>")

    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|بدل) +(?:اسم +)?(?:الرتبة|الرتبه|رتبة|رتبه|رول|الرول) +(?P<target>.+?) +(?:الي|الى|لـ|to) +(?P<value>.+)", syntax):
        target, error = resolve("role", extract(hit, "target"))
        value = _literal(extract(hit, "value"), 90)
        return Intake(question=error or "حدد اسم الرتبة الجديد.") if error or not value else finish(f"غير اسم رتبة <@&{target}> إلى «{value}»")

    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|بدل) +لون +(?:الرتبة|الرتبه|رتبة|رتبه|رول|الرول) +(?P<target>.+?) +(?:الي|الى|لـ|to) +(?P<color>#?[0-9a-fA-F]{6})", syntax):
        target, error = resolve("role", extract(hit, "target"))
        return Intake(question=error) if error else finish(f"غير لون رتبة <@&{target}> إلى #{hit['color'].lstrip('#')}")

    if hit := re.fullmatch(r"(?:احذف|امسح|حذف) +(?:رتبة|رتبه|رول|الرتبة|الرتبه|الرول) +(?P<target>.+)", syntax):
        target, error = resolve("role", extract(hit, "target"))
        return Intake(question=error) if error else finish(f"احذف رتبة <@&{target}>")

    if hit := re.fullmatch(r"(?:عط|اعط|عطي|امنح|اعطي|حط) +(?P<member>.+?) +(?:رتبة|رتبه|رول) +(?P<role>.+)", syntax):
        member, error = resolve("member", extract(hit, "member"))
        role, error2 = resolve("role", extract(hit, "role"))
        return Intake(question=error or error2) if error or error2 else finish(f"عط <@{member}> رتبة <@&{role}>")

    if hit := re.fullmatch(r"(?:شيل|اسحب|ازل|احذف) +(?:رتبة|رتبه|رول) +(?P<role>.+?) +من +(?P<member>.+)", syntax):
        role, error = resolve("role", extract(hit, "role"))
        member, error2 = resolve("member", extract(hit, "member"))
        return Intake(question=error or error2) if error or error2 else finish(f"شيل رتبة <@&{role}> من <@{member}>")

    if hit := re.fullmatch(r"(?:غير|غيّر|عدل|عدّل|بدل) +(?:لقب|اسم عرض|نك نيم|نك) +(?P<target>.+?) +(?:الي|الى|لـ|to) +(?P<value>.+)", syntax):
        member, error = resolve("member", extract(hit, "target"))
        value = _literal(extract(hit, "value"), 32)
        return Intake(question=error or "حدد اللقب الجديد، بحد أقصى 32 حرفًا.") if error or not value else finish(f"غير لقب <@{member}> إلى «{value}»")

    # Creation is local only when it is an ordinary text channel or role.
    # Private permissions and voice drafts keep their specialist routes.
    if hit := re.fullmatch(r"(?:سوي|سو|انشئ|انشي|اعمل|جهز|انشيء) +(?:قناة|قناه|روم)(?: +نصي[هة])? +(?:باسم |اسمها |اسمه )?(?P<value>.+?)(?: +(?:تحت|داخل) +(?:قسم +)?(?P<category>.+))?", syntax):
        value = _literal(extract(hit, "value"), 90)
        if not value or re.search(r"(?:صوتي|صوتيه|خاص|مخفي|صلاحي|مع |وفيه |وتحته |تحت |داخل )", _outside(syntax)):
            # An explicit parent after a valid simple label is supported below.
            if not hit["category"] or not value or re.search(r"(?:صوتي|صوتيه|خاص|مخفي|صلاحي|مع |وفيه |وتحته )", _outside(syntax)):
                return None
        if hit["category"]:
            target, error = resolve("channel", extract(hit, "category"), True)
            return Intake(question=error) if error else finish(f"سوي قناة باسم «{value}» تحت قسم <#{target}>")
        return finish(f"سوي قناة باسم «{value}»")

    if hit := re.fullmatch(r"(?:سوي|سو|انشئ|انشي|اعمل|جهز) +(?:رتبة|رتبه|رول) +(?:باسم |اسمها |اسمه )?(?P<value>.+)", syntax):
        value = _literal(extract(hit, "value"), 90)
        if not value or re.search(r"(?:صلاحي|مع |خلي |تعطي |لون |خاص ب)", _outside(syntax)):
            return None
        return finish(f"سوي رتبة باسم «{value}»")

    if hit := re.fullmatch(r"(?:فك|الغ|ازل) +(?:الحظر|الباند|البان) +(?:عن +)?(?P<target>.+)", syntax):
        value = extract(hit, "target").strip()
        mention = _MENTION["member"].fullmatch(value)
        identifier = mention[1] if mention else value if re.fullmatch(_ID, value) else None
        if not identifier:
            return Intake(question="العضو المحظور قد لا يكون في قائمة الأعضاء. أرسل معرّفه الرقمي لتنفيذ فك الحظر.", missing=("member", value))
        return finish(f"فك الحظر عن {identifier}")

    # Reasons are literals, not additional instructions. Never translate
    # jail/voice-mute into timeout: they are different moderation actions.
    reason = ""
    if reason_hit := re.fullmatch(r"(?P<body>.+?) +بسبب +(?P<reason>.+)", syntax):
        reason = _literal(extract(reason_hit, "reason"), 200) or ""
        if not reason or any(c in reason for c in "@<>"):
            return None
        raw = extract(reason_hit, "body")
        syntax = _syntax(raw)
    reason_suffix = f" بسبب «{reason}»" if reason else ""

    if hit := re.fullmatch(r"(?P<verb>احظر|حظر|بند|باند|اطرد|طرد|kick|ban) +(?P<target>.+)", syntax, re.I):
        # Ban-with-history has its own reviewed grammar; don't silently drop it.
        if re.search(r"(?:حذف|مسح|delete|purge)", syntax, re.I):
            return None
        member, error = resolve("member", extract(hit, "target"))
        verb = "اطرد" if hit["verb"].lower() in {"اطرد", "طرد", "kick"} else "احظر"
        return Intake(question=error) if error else finish(f"{verb} <@{member}>{reason_suffix}")

    # Parse the longest valid duration tail first. A name can contain spaces.
    timed = re.fullmatch(r"(?:(?:عط|اعط|عطي|اعطي) +(?P<before>.+?) +(?:تايم +اوت|تايم-اوت|timeout)|(?:تايم +اوت|تايم-اوت|timeout) +(?P<after>.+))(?P<tail>.*)", syntax, re.I)
    if timed:
        if timed["before"]:
            query = extract(timed, "before")
            duration = extract(timed, "tail").strip()
        else:
            payload = extract(timed, "after")
            options = [(payload[:m.start()].strip(), payload[m.start():].strip())
                       for m in re.finditer(r" +", payload)]
            valid = [(q, d) for q, d in options if q and _minutes(d)]
            if not valid:
                if re.search(r"[0-9٠-٩]", payload) and not _MENTION["member"].fullmatch(payload.strip()):
                    return Intake(question="المدة غير واضحة أو خارج الحد المسموح. اكتب الطلب كاملًا مع مدة صحيحة.")
                member, error = resolve("member", payload)
                if error:
                    return Intake(question=error)
                return Intake(question="كم مدة التايم أوت؟ اكتب عشر دقايق أو ساعة.", missing=("duration", ""),
                              pending_prompt=f"تايم اوت <@{member}>{reason_suffix}")
            query, duration = valid[0]
        minutes = _minutes(duration)
        member, error = resolve("member", query)
        if error:
            return Intake(question=error)
        if not minutes:
            return Intake(question="حدد مدة التايم أوت، مثل عشر دقايق أو ساعة.", missing=("duration", "") if not duration else None,
                          pending_prompt=f"تايم اوت <@{member}>{reason_suffix}" if not duration else "")
        return finish(f"timeout <@{member}> {minutes} min{reason_suffix}")

    if hit := re.fullmatch(r"(?:ارسل|انشر) +في +(?:قناة|قناه|روم) +(?P<target>.+?) +(?P<value>«[^»]+»|\"[^\"]+\")", syntax):
        target, error = resolve("channel", extract(hit, "target"), False)
        value = _literal(extract(hit, "value"), 1500)
        return Intake(question=error or "حدد نص الرسالة بين علامتي اقتباس.") if error or not value else finish(f"ارسل في <#{target}> «{value}»")

    return None


def _single(prompt, guild, cid, reply_id=None, *, allow_existing=False):
    failures = []
    result = _single_impl(prompt, guild, cid, reply_id, allow_existing=allow_existing, failures=failures)
    if result and result.question and result.missing is None and failures:
        kind, query = failures[0]
        if query and prompt.count(query) == 1:
            return replace(result, missing=(kind, query))
        return replace(result, question=result.question + " أعد الطلب كاملًا بالمنشن.")
    return result


def _minutes(duration):
    duration = re.sub(r"^(?:لمدة|لمده|مده|مدة) +", "", duration.strip())
    duration = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in duration)
    key = " ".join(_syntax(duration).split())
    named = {"يوم": 1440, "يومين": 2880, "ساعه ونص": 90, "ساعة ونصف": 90,
             "ساعة وربع": 75, "ساعتين ونص": 150, "ساعتين ونصف": 150}
    if key in named:
        return named[key]
    if match := re.fullmatch(r"([1-7]) +(?:يوم|ايام)", key):
        return int(match[1]) * 1440
    val = agent_actions.timeout_turn(f"timeout <@123456789012345678> {duration}", None)
    return val[1] if val and val[1] else None


def _parts(prompt):
    """Split explicit compound requests outside quoted payloads only."""
    parts, start = [], 0
    for match in re.finditer(r'«[^»]*»|"[^"]*"|[«»"]|(?: +ثم +| +وبعدها +| +بعدها +| +و\s*(?=غير|عدل|اقفل|افتح|سكر|اغلق|عط|اعط|شيل|اسحب|سوي|انشئ))', prompt):
        if match[0][0] in _QUOTES or match[0] == "»":
            if len(match[0]) == 1:
                return ()
            continue
        parts.append(prompt[start:match.start()].strip())
        start = match.end()
    return (*parts, prompt[start:].strip())


def resolve(prompt: str, message: Any, referenced=None, bot_id=0, *, pending=False):
    if (getattr(message, "edited_at", None) or getattr(message, "webhook_id", None)
            or getattr(message, "attachments", None)):
        return None
    guild, cid = message.guild, message.channel.id
    ref = _reply_member(message, referenced, bot_id)
    parts = _parts(prompt)
    if len(parts) > 1:
        if len(parts) > 5:
            return None
        values = [_single(part, guild, cid, ref, allow_existing=True) for part in parts]
        if not all(values):
            return None
        if any(value.steps and value.steps[0]["tool"] not in _LOCAL_MULTI for value in values):
            return Intake(question="افصل العقوبات والحذف والإجراءات الحساسة عن بقية الطلب. لم تبدأ أي خطوة.")
        if missing := next((value for value in values if value.question), None):
            field = missing.missing
            if field and (field[0] == "duration" or prompt.count(field[1]) != 1):
                field = None
            return Intake(question="لم يبدأ أي إجراء في الخطة. " + missing.question, missing=field)
        if not all(value.steps for value in values):
            return None
        steps = tuple(value.steps[0] for value in values)
        # Existing plan verifier retains policy, unique targets, and configuration.
        return Intake(steps=steps)
    return _single(prompt, guild, cid, ref, allow_existing=bool(pending or referenced is not None))


_STATUS = re.compile(r"^(?:وش صار علي|ايش صار علي|ايش حصل في|وش نتيجة|اعرض نتيجة|اعرض حالة|حالة|نتيجة|وين وصل) (?:اخر امر|اخر طلب|اخر عملية|الامر|الطلب|العملية|التنفيذ|الخطة|خطتي)$")

def status_request(prompt):
    return bool(_STATUS.fullmatch(" ".join(_syntax(prompt).split()).strip("؟?")))


def status(operation, explain=None):
    if not operation:
        return "ما لقيت عملية إدارية مسجلة لك في هذا السيرفر."
    steps = operation.get("steps") or []
    counts = {key: sum(step.get("status") == key for step in steps)
              for key in ("SUCCESS", "FAILED", "PENDING", "SKIPPED")}
    states = {"SUCCESS": "اكتمل", "FAILED": "تعثّر", "RUNNING": "جاري التنفيذ",
              "PENDING": "بانتظار التأكيد", "CANCELLED": "ملغي", "EXPIRED": "انتهت صلاحية الطلب"}
    state = states.get(operation.get("status"), "غير معروف")
    text = (f"حالة آخر طلب إداري: {state}.\n"
            f"نجح: {counts['SUCCESS']} · تعثّر: {counts['FAILED']} · متبقٍ: {counts['PENDING'] + counts['SKIPPED']}.")
    from . import bulk_rename
    if counts["FAILED"] or bulk_rename.is_full(steps):
        # Use stored categories, never invent detailed cause when old receipts
        # only saved the exception class.
        errors = sorted({str(step.get("error_detail") or step.get("error", ""))[:100] for step in steps if step.get("error")})
        if errors:
            text += "\nالأخطاء المسجلة: " + "، ".join((explain(error) + " [" + error + "]") if explain else error for error in errors)
    if operation.get("status") == "PENDING":
        text += "\nلم يبدأ التنفيذ؛ وافق من لوحة المراجعة."
    text += f"\nمعرّف العملية: {operation.get('operation_id', '')}"
    return text[:1800]

PENDING = "p1:admin-local:"


def pending_context(prompt, intake):
    if not intake or not intake.missing:
        return None
    kind, query = intake.missing
    prompt = intake.pending_prompt or prompt
    if kind == "duration" or (query and prompt.count(query) == 1):
        packed = PENDING + json.dumps({"prompt": prompt, "kind": kind, "query": query}, ensure_ascii=False)
        return packed if len(packed) <= 1500 else None
    return None


def continue_pending(context, reply):
    """Only fill a specifically stored field; never accept a second operation."""
    if not isinstance(context, str) or not context.startswith(PENDING):
        return None
    if reply.strip().casefold() in {"إلغاء", "الغاء", "الغ", "ألغ", "cancel", "وقف الطلب", "خلاص"}:
        return "", "ألغيت الطلب. ما تغيّر شيء."
    try:
        state = json.loads(context[len(PENDING):])
        prompt, kind, query = state["prompt"], state["kind"], state["query"]
        if not isinstance(prompt, str) or len(prompt) > 1500 or not isinstance(query, str):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        return "", "انتهت تفاصيل الطلب. اكتب طلبًا جديدًا."
    value = reply.strip()
    if kind == "duration":
        if not _minutes(value):
            return None, "اكتب مدة صحيحة، مثل عشر دقايق، أو إلغاء."
        # Preserve a reason if the original request included it.
        if " بسبب " in prompt:
            base, reason = prompt.split(" بسبب ", 1)
            return base + " " + value + " بسبب " + reason, ""
        return prompt + " " + value, ""
    if kind not in _MENTION or not query or prompt.count(query) != 1:
        return "", "تعذر استعادة الهدف. أعد الطلب كاملًا."
    mention = _MENTION[kind].fullmatch(value)
    if not mention and not re.fullmatch(_ID, value):
        return None, "أرسل المنشن أو المعرّف المطلوب فقط، أو اكتب إلغاء."
    identifier = mention[1] if mention else value
    prefix = {"member": "@", "role": "@&", "channel": "#"}[kind]
    return prompt.replace(query, f"<{prefix}{identifier}>", 1), ""
