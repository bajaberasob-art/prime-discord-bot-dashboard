"""Resolve explicit single-action requests without asking a model to plan them."""
import re

from .agent_security import explicit_moderation

LOCAL_ONLY = frozenset({"summon_member", "summon_everyone"})
_CHANNEL = r"<#([0-9]{15,22})>"
_RENAME = re.compile(
    rf"(?:غيّر|غير|غيّر اسم|غير اسم|تغيير اسم|بدل اسم|اعد تسمية|أعد تسمية|rename)"
    rf" +(?:(?:هذه )?(?:القناة|الروم|channel)(?: +{_CHANNEL})?|<#([0-9]{{15,22}})>) +(?:إلى|الى|لـ|to) +"
    r'(?:"([\w -]{1,90})"|«([\w -]{1,90})»|([\w-]{1,90}))', re.IGNORECASE,
)
_MODE = re.compile(rf"(افتح|اقفل|أقفل|قفل|unlock|lock) +(?:القناة|الروم|channel)(?: +{_CHANNEL})?", re.IGNORECASE)
_TOPIC = re.compile(
    rf"(?:غيّر|غير|حدد|اضبط|عيّن|عين) +(?:موضوع|وصف) +(?:القناة|الروم)(?: +{_CHANNEL})?"
    r' +(?:إلى|الى) +(?:"([^"\r\n]{1,1024})"|«([^»\r\n]{1,1024})»)',
)
_SUMMON = re.compile(r"(?:استدع|استدعي|استدعي لي|منشن|ناد|نادي|summon) +(<@!?[0-9]{15,22}>|@everyone|الكل|الجميع)", re.IGNORECASE)


def explicit_action(prompt, channel_id):
    text = prompt.strip()
    if hit := re.fullmatch(r"(?:احذف القناة|امسح الروم|حذف قناة) +<#([0-9]{15,22})>", text):
        return {"tool": "delete_channel", "arguments": {"channel_id": hit[1]}}
    if hit := re.fullmatch(r"(?:فك الحظر عن|فك الباند عن|الغ حظر|unban) +([0-9]{15,22})", text):
        return {"tool": "unban_member", "arguments": {"user_id": hit[1]}}
    if step := directory_action(text):
        return step
    if step := explicit_moderation(text):
        return step
    if match := _RENAME.fullmatch(text):
        channel_mention, standalone_mention, quoted, arabic_quoted, word = match.groups()
        target = channel_mention or standalone_mention
        name = quoted or arabic_quoted or word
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
_NAME = r'(?:«([\w -]{1,90})»|"([\w -]{1,90})"|([\w-]{1,90}))'
_TIMEOUT = re.compile(
    rf"(?:(?:عط|اعط|أعط|عطي) +{_MEMBER} +تايم [اأ]وت|(?:تايم [اأ]وت|timeout) +{_MEMBER})(?: +(.+))?",
    re.I,
)
_DURATION = re.compile(r"(?:لمدة |لمده )?([0-9٠-٩]{1,5}|عشر|عشرة|خمس|خمسة|ربع|نص) *(دقيقة|دقيقه|دقائق|دقايق|د|m|min|ساعة|ساعه|ساعات|h)", re.I)
_WORDS = {"عشر": 10, "عشرة": 10, "خمس": 5, "خمسة": 5}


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
    hit = _DURATION.fullmatch(duration)
    if not hit:
        return (uid, None) if pending else None
    amount, unit = hit.groups()
    hours = unit.startswith("س") or unit.lower() == "h"
    if amount in {"ربع", "نص"}:
        minutes = (15 if amount == "ربع" else 30) if unit in {"ساعة", "ساعه"} else None
    else:
        minutes = (int(amount) if amount.isdigit() else _WORDS[amount]) * (60 if hours else 1)
    return uid, minutes if minutes and 1 <= minutes <= 10080 else None


def directory_action(text):
    if hit := re.fullmatch(rf"(?:عط|اعط|أعط|امنح|عطي) +{_MEMBER} +(?:رتب[هة] +)?{_ROLE}", text):
        return {"tool": "assign_role", "arguments": {"user_id": hit[1], "role_id": hit[2]}}
    if hit := re.fullmatch(rf"(?:شيل|اسحب|ازل|أزل) +(?:رتب[هة] +)?{_ROLE} +من +{_MEMBER}", text):
        return {"tool": "remove_role", "arguments": {"user_id": hit[2], "role_id": hit[1]}}
    if hit := re.fullmatch(rf"(?:غير|غيّر|بدل) +(?:لقب|اسم) +{_MEMBER} +(?:الى|إلى) +{_NAME}", text):
        return {"tool": "set_member_nickname", "arguments": {"user_id": hit[1], "nickname": hit[2] or hit[3] or hit[4]}}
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
                prompt, "برايم " + prompt, "P1 " + prompt, "p1 " + prompt,
                f"<@{bot_id}> " + prompt, f"<@!{bot_id}> " + prompt})
