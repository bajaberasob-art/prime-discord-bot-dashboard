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


def channel_allowed(config, channel_id):
    """In public-chat mode, deny all other channels, even explicit calls."""
    talk = config.get("talk_channel") or {}
    if not talk.get("public_chat_enabled"):
        return True
    return bool(agent_enabled(config) and str(channel_id) in {
        str(talk.get("channel_id", "")), str(talk.get("public_channel_id", ""))
    } and str(channel_id))


def is_public_chat(config, channel_id):
    talk = config.get("talk_channel") or {}
    return bool(agent_enabled(config) and talk.get("public_chat_enabled") is True
                and talk.get("public_channel_id")
                and str(channel_id) == str(talk["public_channel_id"])
                and str(channel_id) != str(talk["channel_id"]))


def action_channel_allowed(config, channel_id):
    """Existing pending reviews must also obey newly selected channel boundaries."""
    return channel_allowed(config, channel_id) and not is_public_chat(config, channel_id)


def should_listen(config, message, *, addressed):
    """Hands-free chat in the selected public room; staff policy remains intact."""
    if not message.guild or message.author.bot or getattr(message, "webhook_id", None):
        return False
    if not agent_enabled(config):
        return False
    if not channel_allowed(config, message.channel.id):
        return False
    if is_public_chat(config, message.channel.id):
        return True
    if str(message.channel.id) != str(config["talk_channel"]["channel_id"]):
        return addressed
    permissions = message.channel.permissions_for(message.author)
    return message.guild.owner_id == message.author.id or any(
        getattr(permissions, permission, False) for permission in STAFF_PERMISSIONS
    )
