"""Resolve only explicit, same-channel Discord reply anchors and public names."""
from __future__ import annotations

import asyncio
import re
from datetime import timedelta

from .member_preferences import preferred_name_request, valid_preferred_name
from .agent_routing import strip_quoted_wake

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
    if getattr(candidate, "webhook_id", None) is not None:
        return False
    if (getattr(getattr(candidate, "channel", None), "id", None) != channel.id
            or getattr(getattr(candidate, "guild", None), "id", None) != guild.id):
        return False
    return can_read_group(message)

async def _resolve_reference(message, parent, supplied=None):
    if not can_read_group(message):
        return None
    ref = getattr(parent, "reference", None)
    if not ref or getattr(ref, "message_id", None) is None:
        return None
    if (getattr(ref, "channel_id", None) not in (None, message.channel.id)
            or getattr(ref, "guild_id", None) not in (None, message.guild.id)):
        return None
    target = supplied if supplied is not None else getattr(ref, "resolved", None)
    if getattr(target, "id", None) != ref.message_id:
        try:
            target = await asyncio.wait_for(message.channel.fetch_message(ref.message_id), timeout=1.5)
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
    content = strip_quoted_wake(content)
    request = preferred_name_request(content)
    return request[1] if request and request[0] in ("set", "set_public") else ""

def public_name(profile):
    prefs = profile.get("preferences") or {}
    if not isinstance(prefs, dict) or prefs.get("preferred_name_public") is not True:
        return ""
    return valid_preferred_name(prefs.get("preferred_name"))


_GROUP_RECAP = re.compile(
    r"(?:وش السالفة هنا|وش السالفه هنا|وش صاير هنا|وش قاعدين يقولون هنا|"
    r"لخص (?:آخر |اخر )?(?:كلام|رسائل|محادثة|محادثه) (?:القناة|القناه|الشات|الروم)|"
    r"summarize (?:this channel|recent messages))[؟?!. ]*", re.I
)


def recap_request(prompt):
    return bool(_GROUP_RECAP.fullmatch(str(prompt or "").strip()))


def can_read_group(message):
    channel, guild = getattr(message, "channel", None), getattr(message, "guild", None)
    author = getattr(message, "author", None)
    if channel is None or guild is None or author is None:
        return False
    try:
        perms = channel.permissions_for(author)
        return bool(perms.view_channel and perms.read_message_history)
    except (AttributeError, TypeError):
        return False


def _entries(message, items, sanitize, *, bot_id=None):
    # Per-request aliases keep people distinct even if their display names match.
    # No persistent relationship graph, raw IDs or other member profiles.
    aliases = {}
    entries = []
    items = list(items)
    by_message = {}
    for item in items:
        if not _same_scope(message, item):
            continue
        author = getattr(item, "author", None)
        if author is None or (getattr(author, "bot", False) and str(author.id) != str(bot_id)):
            continue
        text = sanitize(getattr(item, "content", ""), 350)
        if not text:
            continue
        uid = str(author.id)
        if uid == str(bot_id):
            speaker = "A1"
        elif uid == str(message.author.id):
            speaker = "أنت"
        else:
            if uid not in aliases:
                aliases[uid] = "عضو " + str(len(aliases) + 1)
            speaker = aliases[uid]
        entry = {"speaker": speaker, "display_name": sanitize(
            getattr(author, "display_name", None) or getattr(author, "name", ""), 80),
            "content": text}
        # Identify a concrete reply using only already visible messages.
        anchor = getattr(getattr(item, "reference", None), "message_id", None)
        if anchor is not None and anchor in by_message:
            entry["reply_to"] = by_message[anchor]
        by_message[getattr(item, "id", None)] = speaker
        entries.append(entry)
    return entries


async def reply_chain(message, origin, bot_id, sanitize, *, limit=3):
    """Follow only concrete same-channel human replies, never bot answers."""
    if not can_read_group(message) or origin is None or limit < 1:
        return []
    items = []
    seen = {getattr(message, "id", None)}
    current = origin
    for _ in range(min(limit, 3)):
        if current is None or not _same_scope(message, current) or current.id in seen:
            break
        seen.add(current.id)
        author = getattr(current, "author", None)
        if author is None or getattr(author, "bot", False):
            break
        items.append(current)
        if len(items) >= limit:
            break
        current = await _resolve_reference(message, current)
    return _entries(message, reversed(items), sanitize)


async def recent_group(message, sanitize, *, limit=8, bot_id=None):
    """Read only when explicitly requested, with a narrow time and message window."""
    if not can_read_group(message) or limit < 1 or not hasattr(message.channel, "history"):
        return []
    created = getattr(message, "created_at", None)
    if created is None:
        return []
    cutoff = created - timedelta(minutes=20)
    async def collect():
        items = []
        async for item in message.channel.history(limit=min(limit, 24 if bot_id else 8), before=message):
            stamp = getattr(item, "created_at", None)
            if stamp is None or stamp < cutoff:
                break
            if stamp >= created or item.id == message.id:
                continue
            items.append(item)
        return _entries(message, reversed(items), sanitize, bot_id=bot_id)
    try:
        return await asyncio.wait_for(collect(), timeout=2.5)
    except Exception:
        return []

