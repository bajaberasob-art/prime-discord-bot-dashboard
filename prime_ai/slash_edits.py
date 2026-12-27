"""Named write variants of read-only commands. Never infer these from plain reads."""
import re
from .slash_phrases import TOKEN, _value, arguments, ROUTES

FIELDS = {
    "admin event_points": {"delta"},
    "subscription settings": {"xp_enabled", "notifications_enabled", "new_xp_base", "renewal_xp_base"},
    "subscription template": {"template"},
    "announce": {"mention", "channel"},
    "admin massrole": {"source_role"},
}
WRITES = {"edit:" + name: name for name in FIELDS}
SETTINGS = {"الخبرة": "xp_enabled", "الاشعارات": "notifications_enabled",
            "الجديد": "new_xp_base", "التجديد": "renewal_xp_base"}


def parse(prompt, norm):
    if len(prompt) > 1200 or "\n" in prompt or "\r" in prompt:
        return
    tokens = TOKEN.findall(prompt.strip())
    if " ".join(tokens) != prompt.strip():
        return
    verb = norm(" ".join(tokens[:3]))
    rest = tokens[3:]
    if verb == "عدل نقاط الفعاليات" and len(rest) == 2:
        return "admin event_points", (("member", _value("member", rest[0])), ("delta", _value("delta", rest[1])))
    if verb == "عدل قالب الاشتراك" and len(rest) == 2:
        return "subscription template", (("event", _value("event", rest[0])), ("template", _value("text", rest[1])))
    if verb == "عدل اعدادات الاشتراك" and rest and len(rest) % 2 == 0:
        values = {}
        for key, value in zip(rest[::2], rest[1::2]):
            field = SETTINGS.get(norm(key))
            if not field or field in values:
                raise ValueError("setting")
            if field.endswith("_enabled") and norm(value) in {"تفعيل", "تعطيل"}:
                values[field] = norm(value) == "تفعيل"
            elif field.endswith("_base") and re.fullmatch(r"[0-9٠-٩]{1,6}", value) and int(value) <= 100000:
                values[field] = int(value)
            else:
                raise ValueError("setting")
        return "subscription settings", tuple(sorted(values.items()))
    if verb == "انشر اعلان للجميع" and len(rest) == 2:
        return "announce", arguments(ROUTES["announce"], rest, norm) + (("mention", True),)
    if norm(" ".join(tokens[:2])) == "وزع رتبة" and len(tokens) == 6 and norm(" ".join(tokens[3:5])) == "لحاملي رتبة":
        return "admin massrole", (("role", _value("role", tokens[2])), ("action", "add"),
                                  ("scope", "role"), ("source_role", _value("role", tokens[5])))


ATTACHMENTS = {"admin role_icon": "image", "imagine": "reference_image", "ask_ai": "attachment"}


def attached(prompt, norm, index):
    """Match an explicit caption only. Never use a reply or attachment text as an instruction."""
    from .slash_phrases import parse
    if not prompt.endswith(" بالمرفق"):
        return
    caption = prompt.removesuffix(" بالمرفق")
    match = re.fullmatch(r"(?:غير ايقونة رتبة|غير أيقونة رتبة) (<@&[0-9]{15,22}>)", caption)
    if match:
        return "admin role_icon", (("role", _value("role", match[1])), ("emoji", ""))
    parsed = parse(caption, norm, index)
    if parsed and parsed[0] in {"imagine", "ask_ai"}:
        return parsed


async def attachment(channel, actor, path, snapshot, config):
    from .errors import AccessDenied
    mid, aid = snapshot
    if not channel.permissions_for(actor).read_message_history:
        raise AccessDenied("history")
    source = await channel.fetch_message(mid)
    if source.author.id != actor.id or source.edited_at or len(source.attachments) != 1:
        raise AccessDenied("changed_attachment")
    file = source.attachments[0]
    if file.id != aid or file.size > (256 * 1024 if path == "admin role_icon" else 8 * 1024 * 1024):
        raise AccessDenied("attachment_size")
    if path != "ask_ai" and (not config.get("agent", {}).get("images", True)
                             or file.content_type not in {"image/png", "image/jpeg", "image/webp"}):
        raise AccessDenied("invalid_image")
    return file
