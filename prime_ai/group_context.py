"""Resolve only explicit, same-channel Discord reply anchors and public names."""
from __future__ import annotations

import re

from .member_preferences import preferred_name_request, valid_preferred_name

_NAME_QUERY = re.compile(
    r"^(?:وش|ايش|أيش|شو|شنو|ما|ما هو)\s+(?:هو\s+)?(?:اسم(?:ه|ها|هم)|الاسم المفضل له|الاسم المفضل لها)[؟?!. ]*$"
)
_MENTION_QUERY = re.compile(
    r"^(?:وش|ايش|أيش|شو|شنو|ما|ما هو)\s+(?:اسم|الاسم المفضل(?: ل)?|اسم العضو)\s*<@!?([0-9]{15,22})>[؟?!. ]*$"
)

def name_query_target(prompt):
    text = str(prompt or "").strip()
    hit = _MENTION_QUERY.fullmatch(text)
    if hit:
        return hit[1]
    if _NAME_QUERY.fullmatch(text):
        return "reply"
    return None

def _same_scope(message, candidate):
    channel, guild = getattr(message, "channel", None), getattr(message, "guild", None)
    if channel is None or guild is None or candidate is None:
        return False
    if (getattr(getattr(candidate, "channel", None), "id", None) != channel.id
            or getattr(getattr(candidate, "guild", None), "id", None) != guild.id):
        return False
    author = getattr(message, "author", None)
    try:
        return bool(channel.permissions_for(author).view_channel and channel.permissions_for(author).read_message_history)
    except (AttributeError, TypeError):
        return False

async def _resolve_reference(message, parent, supplied=None):
    ref = getattr(parent, "reference", None)
    if not ref or getattr(ref, "message_id", None) is None:
        return None
    if (getattr(ref, "channel_id", None) not in (None, message.channel.id)
            or getattr(ref, "guild_id", None) not in (None, message.guild.id)):
        return None
    target = supplied if supplied is not None else getattr(ref, "resolved", None)
    if getattr(target, "id", None) != ref.message_id:
        try:
            target = await message.channel.fetch_message(ref.message_id)
        except Exception:
            return None
    return target if getattr(target, "id", None) == ref.message_id and _same_scope(message, target) else None

async def reply_origin(message, referenced, bot_id):
    """One explicit reply to a human, or one hop through our bot's reply.
    
    Never use the bot's prior answer or private conversation memory for another user.
    """
    target = await _resolve_reference(message, message, referenced)
    if target is None:
        return None
    author = getattr(target, "author", None)
    if author is None:
        return None
    if getattr(author, "bot", False):
        if str(author.id) != str(bot_id):
            return None
        target = await _resolve_reference(message, target)
        author = getattr(target, "author", None)
    if author is None or getattr(author, "bot", False):
        return None
    return target

def declared_name(message, bot_id=None):
    """A self-declaration in the exact visible quoted message, not a memory lookup."""
    if message is None or getattr(getattr(message, "author", None), "bot", False):
        return ""
    content = str(getattr(message, "content", "")).strip()
    if bot_id and str(bot_id).isdigit():
        content = re.sub(r"^<@!?" + re.escape(str(bot_id)) + r">\s*", "", content)
    content = re.sub(r"^(?:يا\s+)?(?:برايم|PRIME|P1|A1|AIGES|ايجوس|إيجوس)\s+", "", content, flags=re.I)
    request = preferred_name_request(content)
    return request[1] if request and request[0] in ("set", "set_public") else ""

def public_name(profile):
    prefs = profile.get("preferences") or {}
    if not isinstance(prefs, dict) or prefs.get("preferred_name_public") is not True:
        return ""
    return valid_preferred_name(prefs.get("preferred_name"))
