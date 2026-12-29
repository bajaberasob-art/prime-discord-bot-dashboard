"""P1 v2 attention policy. Listening never grants permission to use a tool."""

import re

_P1_WAKE = re.compile(r"^\s*(?:(?:يا|hey|hi|hello|yo)\s+)?(?:p1|aiges|إيجوس|ايجوس|a1|prime|برايم)(?=$|[\s,،:;.!؟?…—-])", re.I)


def strip_p1_wake(text: str) -> tuple[bool, str]:
    value = str(text or "")
    match = _P1_WAKE.match(value)
    if not match:
        return False, value
    return True, value[match.end():].lstrip(" \t,،:;.!…—-").strip()


STAFF_PERMISSIONS = (
    "administrator", "manage_guild", "manage_channels", "manage_roles",
    "moderate_members", "ban_members", "kick_members", "manage_messages",
)


def agent_enabled(config):
    talk = config.get("talk_channel") or {}
    return bool(talk.get("enabled") and talk.get("channel_id")
                and talk.get("agent_routing") is True)


def should_listen(config, message, *, addressed):
    """Only staff get hands-free input. Public follow-ups need a fresh call."""
    if not message.guild or message.author.bot or getattr(message, "webhook_id", None):
        return False
    if not agent_enabled(config):
        return False
    if str(message.channel.id) != str(config["talk_channel"]["channel_id"]):
        return addressed
    permissions = message.channel.permissions_for(message.author)
    return message.guild.owner_id == message.author.id or any(
        getattr(permissions, permission, False) for permission in STAFF_PERMISSIONS
    )
