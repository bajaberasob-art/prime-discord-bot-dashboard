"""Best-effort, privacy-minimized Discord service event announcements."""
from __future__ import annotations

import logging
import re

import discord

from community_applications_store import get_application_form

logger = logging.getLogger(__name__)


def build_service_event_embed(config, application, event, *, score=None):
    values = {
        "request_id": str(application["id"]),
        "service": discord.utils.escape_markdown(str(application.get("form_name", "")))[:80],
        "member": f"<@{int(application['user_id'])}>",
        "event": str(event)[:100],
        "score": str(score) if score is not None else "—",
    }

    def render(template, limit):
        return re.sub(r"\{(request_id|service|member|event|score)\}", lambda m: values[m.group(1)], template)[:limit]

    embed = discord.Embed(
        title=render(config["title"], 256),
        description=render(config["description"], 4096) or None,
        color=int(config["color"][1:], 16),
        timestamp=discord.utils.utcnow(),
    )
    if config.get("footer"):
        embed.set_footer(text=render(config["footer"], 2048))
    if config.get("thumbnail"):
        embed.set_thumbnail(url=config["thumbnail"])
    if config.get("image"):
        embed.set_image(url=config["image"])
    return embed


async def publish_service_event(guild, application, kind, event, *, score=None):
    """Never send answers, notes or payment references to event channels.

    Use current destinations so revoked channels are not reused for old requests.
    An announcement failure must not reverse a recorded application decision.
    """
    try:
        form = await get_application_form(guild.id, application["form_id"])
        if not form:
            return False
        config = form.get("service", {}).get("notifications", {}).get(kind, {})
        channel_id = config.get("channel_id")
        if not channel_id:
            return True
        channel = guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            return False
        if kind in {"score", "operations", "rejected"} and channel.permissions_for(guild.default_role).view_channel:
            return False
        bot_member = guild.me
        if bot_member is None:
            return False
        permissions = channel.permissions_for(bot_member)
        if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
            return False
        await channel.send(embed=build_service_event_embed(config, application, event, score=score),
                           allowed_mentions=discord.AllowedMentions.none())
        return True
    except Exception:
        logger.exception("Service event announcement failed: %s / %s", kind, application.get("id"))
        return False
