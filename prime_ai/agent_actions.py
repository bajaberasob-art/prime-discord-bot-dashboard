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
