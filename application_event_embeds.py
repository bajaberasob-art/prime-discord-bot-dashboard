"""Best-effort, privacy-minimized Discord service event announcements."""
from __future__ import annotations

import logging
import re

import discord
from application_service_media import attach_service_images

from community_applications_store import (get_application_form, get_community_application, enqueue_service_delivery,
    claim_service_delivery, finish_service_delivery, list_service_deliveries)

logger = logging.getLogger(__name__)


def build_service_event_embed(config, application, event, *, score=None, guild=None):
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
    for field in config.get("fields", []):
        embed.add_field(name=render(field["name"], 100), value=render(field["value"], 250), inline=field["inline"])
    if config.get("footer"):
        embed.set_footer(text=render(config["footer"], 2048))
    if config.get("thumbnail") and not config["thumbnail"].startswith("prime-asset:"):
        embed.set_thumbnail(url=config["thumbnail"])
    if config.get("image") and not config["image"].startswith("prime-asset:"):
        embed.set_image(url=config["image"])
    if guild is not None:
        icon = getattr(guild, "icon", None)
        icon_url = str(icon.url) if icon else None
        author = {"name": str(getattr(guild, "name", "PRIME"))[:256]}
        if icon_url:
            author["icon_url"] = icon_url
            if not config.get("thumbnail"):
                embed.set_thumbnail(url=icon_url)
        embed.set_author(**author)
        if not config.get("footer"):
            embed.set_footer(text="PRIME • مركز الخدمات")
    return embed


async def deliver_service_event(guild, delivery_id):
    row = await claim_service_delivery(delivery_id)
    if not row:
        return False
    status, error = "retry", ""
    try:
        if guild.id != row["guild_id"]:
            error = "guild_mismatch"
            return False
        application = await get_community_application(guild.id, row["application_id"])
        form = await get_application_form(guild.id, application["form_id"]) if application else None
        if not form:
            status = "skipped"
            return False
        kind = row["kind"]
        config = form.get("service", {}).get("notifications", {}).get(kind, {})
        if kind in {"dm_approved", "dm_rejected", "dm_rating"}:
            if not form["service"].get("notify_member",True):
                status="skipped"
                return True
            recipient = guild.get_member(int(application["user_id"]))
            channel = None
            if application.get("ticket_action_status") == "done" and application.get("ticket_action_id"):
                from database import get_ticket
                ticket = await get_ticket(guild.id, int(application["ticket_action_id"]))
                if ticket and ticket.get("channel_id"):
                    channel = guild.get_channel(int(ticket["channel_id"]))
            if channel is None and config.get("channel_id"):
                channel = guild.get_channel(int(config["channel_id"]))
            if (not isinstance(channel, discord.TextChannel) or recipient is None
                    or not channel.permissions_for(recipient).view_channel
                    or channel.permissions_for(guild.default_role).view_channel):
                status,error="skipped","no_private_server_channel"
                return False
            embed=build_service_event_embed(config,application,row["event"],score=row["score"],guild=guild)
            files=await attach_service_images(guild.id,config,embed)
            status="uncertain"
            try:
                options = {}
                if kind == "dm_rating":
                    from application_service_rating import service_rating_view
                    options["view"] = service_rating_view(guild.id, application["id"])
                    if application.get("ticket_action_status") == "done" and application.get("ticket_action_id"):
                        from database import get_ticket
                        ticket = await get_ticket(guild.id, int(application["ticket_action_id"]))
                        if ticket and ticket.get("channel_id"):
                            embed.add_field(name="تذكرة متابعة الخدمة", value=f"[فتح التذكرة](https://discord.com/channels/{guild.id}/{int(ticket['channel_id'])})", inline=False)
                await channel.send(embed=embed,files=files,allowed_mentions=discord.AllowedMentions.none(),**options)
            except (discord.Forbidden,discord.NotFound):
                status,error="skipped","channel_unavailable"
                return False
            status="sent"
            return True
        channel_id = config.get("channel_id")
        if not channel_id:
            status = "skipped"
            return True
        channel = guild.get_channel(int(channel_id))
        if not isinstance(channel, discord.TextChannel):
            error = "channel_missing"
            return False
        if kind in {"score", "operations", "rejected", "customer_rating"} and channel.permissions_for(guild.default_role).view_channel:
            error = "channel_not_private"
            return False
        bot_member = guild.me
        if bot_member is None:
            error = "bot_unavailable"
            return False
        permissions = channel.permissions_for(bot_member)
        if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
            error = "missing_permissions"
            return False
        embed = build_service_event_embed(config, application, row["event"], score=row["score"], guild=guild)
        files=await attach_service_images(guild.id, config, embed)
        if files and not permissions.attach_files:
            error="missing_attach_files"
            return False
        # Unknown transport outcomes are not retried: a message may already exist.
        status = "uncertain"
        try:
            await channel.send(embed=embed, files=files, allowed_mentions=discord.AllowedMentions.none())
        except (discord.Forbidden, discord.NotFound):
            status, error = "retry", "discord_permission_or_channel"
            return False
        status = "sent"
        return True
    except Exception:
        error = "delivery_error"
        logger.exception("Service delivery failed: %s", delivery_id)
        return False
    finally:
        await finish_service_delivery(delivery_id, status, error)


async def publish_service_event(guild, application, kind, event, *, score=None):
    """Record intent before attempting delivery, without reversing a recorded decision."""
    try:
        delivery_id = await enqueue_service_delivery(guild.id, application["id"], kind, event, score)
        return bool(delivery_id and await deliver_service_event(guild, delivery_id))
    except Exception:
        logger.exception("Service event enqueue failed: %s", application.get("id"))
        return False


async def retry_due_service_events(bot, guild_id=None, application_id=None):
    for row in await list_service_deliveries(guild_id, due=True, application_id=application_id):
        guild = bot.get_guild(row["guild_id"])
        if guild:
            try:
                await deliver_service_event(guild, row["id"])
            except Exception:
                logger.exception("Service retry failed: %s", row["id"])


async def send_service_decision_dm(guild, application, member, decision):
    # Compatibility name: delivery is now routed through the server-only policy.
    kind = "dm_approved" if decision == "approved" else "dm_rejected"
    return await publish_service_event(guild, application, kind, decision)
