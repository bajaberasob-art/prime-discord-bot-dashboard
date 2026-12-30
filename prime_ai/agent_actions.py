"""Resolve explicit single-action requests without asking a model to plan them."""
import re

from .agent_security import explicit_moderation

LOCAL_ONLY = frozenset({"summon_member", "summon_everyone"})
_CHANNEL = r"<#([0-9]{15,22})>"
_RENAME = re.compile(
    rf"(?:غيّر|غير|عدل|عدّل|بدل|غيّر اسم|غير اسم|عدل اسم|عدّل اسم|تغيير اسم|بدل اسم|اعد تسمية|أعد تسمية|rename)"
    rf" +(?:(?:هذه )?(?:القنا[هة]|الروم|القسم|الكاتيجوري|channel|category)(?: +{_CHANNEL})?|<#([0-9]{{15,22}})>) +(?:إلى|الى|لـ|to) +"
    r'(?:"([^"\r\n]{1,100})"|«([^»\r\n]{1,100})»|([^\s<>"«»]{1,100}))', re.IGNORECASE,
)
_MODE = re.compile(rf"(افتح|اقفل|أقفل|قفل|unlock|lock) +(?:القناة|الروم|channel)(?: +{_CHANNEL})?", re.IGNORECASE)
_TOPIC = re.compile(
    rf"(?:غيّر|غير|حدد|اضبط|عيّن|عين) +(?:موضوع|وصف) +(?:القناة|الروم)(?: +{_CHANNEL})?"
    r' +(?:إلى|الى) +(?:"([^"\r\n]{1,1024})"|«([^»\r\n]{1,1024})»)',
)
_SUMMON = re.compile(r"(?:استدع|استدعي|استدعي لي|منشن|ناد|نادي|summon) +(<@!?[0-9]{15,22}>|@everyone|الكل|الجميع)", re.IGNORECASE)


def ban_history_request(prompt):
    """Keep malformed combined bans out of the general planner."""
    return bool(re.match(r"^(?:احظر|أحظر|بند|ban)\s", prompt.strip(), re.I)
                and re.search(r"(?:حذف|مسح|delete|purge)", prompt.split(" بسبب «", 1)[0], re.I))


def explicit_action(prompt, channel_id):
    text = re.sub(r"^(?:ابي|أبي|ابغى|أبغى|ودي|اريد|أريد|بدي|لو سمحت) +", "", prompt.strip(), count=1)
    if hit := re.fullmatch(r"(.+?) بسبب «([^«»@<>\r\n]{1,200})»", text):
        if " بسبب " in hit[1]:
            return None
        step = explicit_action(hit[1], channel_id)
        if not step and (duration := timeout_turn(hit[1], None)) and duration[1]:
            step = {"tool": "timeout_member", "arguments": {"user_id": duration[0], "minutes": duration[1]}}
        if step and step["tool"] in {"kick_member", "ban_member", "timeout_member", "unban_member"}:
            step["arguments"]["reason"] = hit[2]
            return step
        return None
    if hit := re.fullmatch(r"(?:احظر|أحظر|بند|ban) +<@!?([0-9]{15,22})> +(?:مع حذف|واحذف) +رسائله +(?:اخر|آخر) +([1-7١-٧]) +(?:يوم|ايام|أيام)", text):
        return {"tool": "ban_member", "arguments": {"user_id": hit[1]}, "delete_days": int(hit[2])}
    if hit := re.fullmatch(r"(?:احذف القناة|امسح الروم|حذف قناة) +<#([0-9]{15,22})>", text):
        return {"tool": "delete_channel", "arguments": {"channel_id": hit[1]}}
    if hit := re.fullmatch(r"(?:فك الحظر عن|فك الباند عن|الغ حظر|unban) +([0-9]{15,22})", text):
        return {"tool": "unban_member", "arguments": {"user_id": hit[1]}}
    if hit := re.fullmatch(r'(?:ارسل|أرسل|انشر) +(?:في +)?(هنا|<#[0-9]{15,22}>) +(?:"([^"\r\n]{1,1500})"|«([^»\r\n]{1,1500})»)', text):
        target = str(channel_id) if hit[1] == "هنا" else hit[1][2:-1]
        return {"tool": "send_message", "arguments": {"channel_id": target, "content": hit[2] or hit[3]}}
    if step := directory_action(text):
        return step
    if step := explicit_moderation(text):
        return step
    if match := _RENAME.fullmatch(text):
        channel_mention, standalone_mention, quoted, arabic_quoted, word = match.groups()
        target = channel_mention or standalone_mention
        name = quoted or arabic_quoted or word
        if not target and re.search(r"القسم|الكاتيجوري|category", text.split(" إلى ")[0].split(" الى ")[0], re.I):
            return None
        if not name.strip() or any(ord(c) < 32 for c in name):
            return None
        return {"tool": "rename_channel", "arguments": {"channel_id": target or str(channel_id), "name": name}}
    if match := _MODE.fullmatch(text):
        verb, target = match.groups()
        mode = "open" if verb.casefold() in {"افتح", "unlock"} else "read_only"
        return {"tool": "set_channel_mode", "arguments": {"channel_id": target or str(channel_id), "mode": mode}}
    if match := _TOPIC.fullmatch(text):
        target, quoted, arabic_quoted = match.groups()
        return {"tool": "set_channel_topic",
                "arguments": {"channel_id": target or str(channel_id), "topic": quoted or arabic_quoted}}
    if match := _SUMMON.fullmatch(text):
        target = match[1]
        args = {"channel_id": str(channel_id)}
        if target.startswith("<@"):
            args["user_id"] = target.strip("<@!>")
            return {"tool": "summon_member", "arguments": args}
        return {"tool": "summon_everyone", "arguments": args}
    return None


_MEMBER = r"<@!?([0-9]{15,22})>"
_ROLE = r"<@&([0-9]{15,22})>"
_NAME = r'(?:«([^»\r\n]{1,90})»|"([^"\r\n]{1,90})"|([^\s<>"«»]{1,90}))'
_TIMEOUT = re.compile(
    rf"(?:(?:عط|اعط|أعط|عطي) +{_MEMBER} +تايم [اأ]وت|(?:تايم [اأ]وت|timeout) +{_MEMBER})(?: +(.+))?",
    re.I,
)
_DURATION = re.compile(r"(?:لمدة |لمده )?([0-9٠-٩]{1,5}|عشر|عشرة|خمس|خمسة|ثلاث|ثلاثة|اربع|أربع|ست|سبع|ثمان|تسع|عشرين|ثلاثين|ربع|نص|نصف) *(دقيقة|دقيقه|دقائق|دقايق|د|m|min|ساعة|ساعه|ساعات|h)", re.I)
_WORDS = {"ثلاث": 3, "ثلاثة": 3, "اربع": 4, "أربع": 4, "ست": 6, "سبع": 7,
          "ثمان": 8, "تسع": 9, "عشرين": 20, "ثلاثين": 30, "عشر": 10, "عشرة": 10, "خمس": 5, "خمسة": 5}


def timeout_turn(prompt, pending):
    """Return (target, minutes) only for a local timeout or its pending duration."""
    if pending:
        match = re.fullmatch(r"p1:timeout:([0-9]{15,22})", pending)
        if not match:
            return None
        uid, duration = match[1], prompt.strip()
    else:
        match = _TIMEOUT.fullmatch(prompt.strip())
        if not match:
            return None
        uid, duration = match[1] or match[2], match[3]
    if not duration:
        return uid, None
    duration = re.sub(r"^(?:لمدة|لمده) +", "", duration.strip())
    if duration in {"ساعتين", "ساعة", "ساعه", "دقيقة", "دقيقه", "دقيقتين"}:
        return uid, {"ساعتين": 120, "ساعة": 60, "ساعه": 60, "دقيقتين": 2}.get(duration, 1)
    hit = _DURATION.fullmatch(duration)
    if not hit:
        return (uid, None) if pending else None
    amount, unit = hit.groups()
    hours = unit.startswith("س") or unit.lower() == "h"
    if amount in {"ربع", "نص", "نصف"}:
        minutes = (15 if amount == "ربع" else 30) if unit in {"ساعة", "ساعه"} else None
    else:
        minutes = (int(amount) if amount.isdigit() else _WORDS[amount]) * (60 if hours else 1)
    return uid, minutes if minutes and 1 <= minutes <= 10080 else None


def directory_action(text):
    if hit := re.fullmatch(rf"(?:احذف|امسح) (?:رتب[هة]|رول) +{_ROLE}", text):
        return {"tool": "delete_role", "arguments": {"role_id": hit[1]}}
    if hit := re.fullmatch(rf"(?:غير|غيّر|عدل|عدّل|بدل) اسم (?:رتب[هة]|رول) +{_ROLE} +(?:الى|إلى) +{_NAME}", text):
        return {"tool": "edit_role", "arguments": {"role_id": hit[1], "name": hit[2] or hit[3] or hit[4]}}
    if hit := re.fullmatch(rf"(?:غير|غيّر|عدل|عدّل|بدل) لون (?:رتب[هة]|رول) +{_ROLE} +(?:الى|إلى) +(#?[0-9a-fA-F]{{6}})", text):
        return {"tool": "edit_role", "arguments": {"role_id": hit[1], "color": "#" + hit[2].lstrip("#")}}
    if hit := re.fullmatch(rf"(?:عط|اعط|أعط|امنح|عطي) +{_MEMBER} +(?:رتب[هة] +)?{_ROLE}", text):
        return {"tool": "assign_role", "arguments": {"user_id": hit[1], "role_id": hit[2]}}
    if hit := re.fullmatch(rf"(?:شيل|اسحب|ازل|أزل) +(?:رتب[هة] +)?{_ROLE} +من +{_MEMBER}", text):
        return {"tool": "remove_role", "arguments": {"user_id": hit[2], "role_id": hit[1]}}
    if hit := re.fullmatch(rf"(?:غير|غيّر|بدل) +(?:لقب|اسم) +{_MEMBER} +(?:الى|إلى) +{_NAME}", text):
        return {"tool": "set_member_nickname", "arguments": {"user_id": hit[1], "nickname": hit[2] or hit[3] or hit[4]}}
    if hit := re.fullmatch(rf"(?:سوي|سو|انشئ|أنشئ|افتح) +(?:قنا[هة]|روم) +(?:باسم|اسمها|اسمه) +{_NAME} +(?:تحت|داخل) +(?:قسم +)?{_CHANNEL}", text):
        return {"tool": "create_channel", "arguments": {"name": hit[1] or hit[2] or hit[3], "category_id": hit[4]}}
    if hit := re.fullmatch(rf"(?:سوي|سو|انشئ|أنشئ|افتح) +(قنا[هة]|روم|رتب[هة]) +(?:باسم|اسمها|اسمه) +{_NAME}", text):
        if text.startswith("افتح") and hit[1].startswith("رت"):
            return None
        tool = "create_role" if hit[1].startswith("رت") else "create_channel"
        return {"tool": tool, "arguments": {"name": hit[2] or hit[3] or hit[4]}}
    return None


def standalone(message, prompt, bot_id):
    return (not getattr(message, "reference", None)
            and not getattr(message, "attachments", None) and not getattr(message, "edited_at", None)
            and not getattr(message, "webhook_id", None)
            and getattr(message, "content", "").strip() in {
                prompt, *(name + " " + prompt for name in ("إيجوس", "ايجوس", "AIGES", "aiges", "A1", "a1", "برايم", "P1", "p1")),
                f"<@{bot_id}> " + prompt, f"<@!{bot_id}> " + prompt})


def clarification(prompt, pending, channel_id):
    """An exact follow-up can supply one missing argument, never a second operation."""
    text = prompt.strip()
    if pending:
        state = re.fullmatch(r"p1:arg:(rename|nickname|grant|revoke|topic):([0-9]{15,22})", pending)
        if not state:
            return None
        kind, target = state.groups()
    else:
        for kind, pattern in (
            ("rename", rf"(?:غير|غيّر|بدل|عدل) اسم (?:القنا[هة]|الروم|{_CHANNEL})"),
            ("topic", rf"(?:غير|غيّر|حدد|عدل) (?:موضوع|وصف) (?:القنا[هة]|الروم|{_CHANNEL})"),
            ("nickname", rf"(?:غير|غيّر|عدل) (?:لقب|اسم) {_MEMBER}"),
            ("grant", rf"(?:عط|عطي|اعط|أعط|امنح) {_MEMBER} رتب[هة]"),
            ("revoke", rf"(?:شيل|اسحب) رتب[هة] من {_MEMBER}"),
        ):
            if match := re.fullmatch(pattern, text):
                target = match[1] or str(channel_id)
                break
        else:
            return None
    key = f"p1:arg:{kind}:{target}"
    if kind in {"grant", "revoke"}:
        question = "منشن الرتبة المطلوبة، أو اكتب إلغاء."
    elif kind == "topic":
        question = "اكتب وصف القناة بين « »، أو اكتب إلغاء."
    else:
        question = "وش الاسم الجديد؟ لو أكثر من كلمة اكتبه بين « »، أو اكتب إلغاء."
    if not pending:
        return key, question, None
    if text.casefold().strip(" .") in {"الغاء", "إلغاء", "الغ", "ألغ", "خلاص", "cancel", "لا", "وقف الطلب"}:
        return None, "ألغيت الطلب.", None
    if text in {"اي", "أي", "ايوه", "نعم", "تمام", "أكيد", "موافق", "اوكي"}:
        return key, question, None
    phrases = {"rename": f"غير اسم <#{target}> إلى {text}",
               "topic": f"غير موضوع القناة <#{target}> إلى {text}",
               "nickname": f"غير لقب <@{target}> إلى {text}",
               "grant": f"عط <@{target}> رتبة {text}",
               "revoke": f"شيل رتبة {text} من <@{target}>"}
    candidate = phrases[kind]
    if kind == "revoke" and not re.fullmatch(_ROLE, text):
        return key, question, None
    return key, question, candidate if explicit_action(candidate, channel_id) else None

def named_rename(prompt, guild):
    """Resolve an explicitly named channel locally, never choose between duplicates."""
    from .category_preview import name_key
    hit = re.fullmatch(r'(?:غير|غيّر|عدل|عدّل|بدل) (?:اسم )?(قناة|قناه|روم|قسم|كاتيجوري) (.+?) (?:إلى|الى) (.+)', prompt.strip())
    if not hit or "<#" in hit[2] or "؟" in prompt or "?" in prompt:
        return None
    kind, query, new = hit.groups()
    query = query.strip('«»"')
    new = new.strip()
    if new.startswith(('«','"')) and new.endswith(('»','"')):
        new = new[1:-1]
    if (not new or len(new) > 100 or any(c in new for c in '«»"\r\n')
            or re.search(r" (?:ثم|وبعدها|واحذف|وغير|واقفل|وافتح|وانشئ) ", new)):
        return None
    key = name_key(query)
    if not key:
        return None
    is_category = kind in {"قسم", "كاتيجوري"}
    candidates = [item for item in getattr(guild, "channels", ())
                  if (getattr(getattr(item, "type", None), "value", None) == 4) == is_category
                  and name_key(getattr(item, "name", "")) == key]
    if len(candidates) != 1:
        return "", len(candidates)
    return f"غير اسم <#{candidates[0].id}> إلى «{new}»", 1
