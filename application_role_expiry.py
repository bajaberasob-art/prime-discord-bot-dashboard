"""Expire only dedicated subscription roles actually added by PRIME."""
from __future__ import annotations
import logging
import discord
from community_applications_store import list_due_role_expiries, claim_role_expiry, finish_role_expiry, get_community_application

logger = logging.getLogger(__name__)

def safe_subscription_role(role, bot_member):
    return (role is not None and bot_member is not None and not role.is_default() and not role.managed
            and bot_member.guild_permissions.manage_roles and role < bot_member.top_role
            and not any(getattr(role.permissions, permission, False) for permission in
                        ("administrator","manage_guild","manage_roles","manage_channels","ban_members","kick_members","moderate_members")))

async def process_role_expiries(bot):
    from application_event_embeds import publish_service_event
    for item in await list_due_role_expiries():
        guild = bot.get_guild(item["guild_id"])
        if not guild:
            continue
        row = await claim_role_expiry(guild.id, item["id"])
        if not row:
            continue
        status = "failed"
        try:
            role = guild.get_role(int(row["accepted_role_id_snapshot"] or 0))
            if role is None:
                status = "expired"
            elif not safe_subscription_role(role, guild.me):
                status = "protected"
            else:
                try:
                    member = await guild.fetch_member(int(row["user_id"]))
                except discord.NotFound:
                    member = None
                if member is None or role not in member.roles:
                    status = "expired"
                else:
                    status = "uncertain"
                    await member.remove_roles(role, reason=f"PRIME subscription expired #{row['id']}")
                    status = "expired"
        except discord.Forbidden:
            status = "failed"
        except Exception:
            logger.exception("Subscription expiry failed %s", row["id"])
        finally:
            await finish_role_expiry(guild.id, row["id"], status)
        if status == "expired":
            application = await get_community_application(guild.id,row["id"])
            if application:
                await publish_service_event(guild,application,"operations","انتهاء اشتراك الخدمة")
