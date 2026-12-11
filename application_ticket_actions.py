"""Execute approved-service ticket actions using PRIME's existing ticket workflow."""
from __future__ import annotations
import logging
import discord
from database import get_ticket_options
from community_applications_store import (list_pending_ticket_actions, claim_ticket_action,
    finish_ticket_action, get_community_application)

logger = logging.getLogger(__name__)

async def configured_ticket_categories(guild_id):
    from cogs.community import normalize_ticket_categories
    options = await get_ticket_options(guild_id)
    return normalize_ticket_categories(options) if options else []

async def process_ticket_actions(bot, guild_id=None, application_id=None):
    community = bot.get_cog("Community")
    if community is None:
        return
    for row in await list_pending_ticket_actions(guild_id, application_id):
        guild = bot.get_guild(row["guild_id"])
        if guild is None or not await claim_ticket_action(guild.id, row["id"]):
            continue
        status, ticket_id, error = "failed", None, "configuration_unavailable"
        try:
            app = await get_community_application(guild.id, row["id"])
            categories = await configured_ticket_categories(guild.id)
            category = next((item for item in categories if item["key"] == app["ticket_category_snapshot"]), None)
            if not category or not guild.me or not guild.me.guild_permissions.manage_channels:
                continue
            member = guild.get_member(int(app["user_id"]))
            if member is None:
                member = await guild.fetch_member(int(app["user_id"]))
            async def notify(*args, **kwargs):
                return None
            status, error = "uncertain", "ticket_outcome_unknown"
            ticket = await community.open_ticket_for_member(
                guild, member, None, category, f"PRIME service #{app['id']}",
                f"تم قبول طلب الخدمة {app['form_name']} (#{app['id']}).",
                notify=notify, reuse_existing=True, service_request=app["id"],
            )
            if ticket:
                status, ticket_id, error = "done", int(ticket["id"]), ""
            else:
                status, error = "failed", "ticket_blocked_or_unavailable"
        except (discord.NotFound, discord.Forbidden):
            if status != "uncertain":
                error = "member_or_permissions_unavailable"
        except Exception:
            logger.exception("Service ticket action failed for %s", row["id"])
        finally:
            await finish_ticket_action(guild.id, row["id"], status, ticket_id, error)
