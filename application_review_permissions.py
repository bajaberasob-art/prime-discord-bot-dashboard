"""Current service-specific reviewer permissions; never trust role IDs from requests."""
from __future__ import annotations
import discord
from community_applications_store import get_application_form

def reviewer_allowed(member, guild, reviewer_roles):
    if member is None:
        return False
    if int(member.id)==int(guild.owner_id) or member.guild_permissions.administrator:
        return True
    if reviewer_roles:
        return bool({str(role.id) for role in member.roles}.intersection(reviewer_roles))
    return bool(member.guild_permissions.manage_guild)

async def may_review_application(guild, application, member, *, channel=None):
    if not application or member is None:
        return False
    form=await get_application_form(guild.id,application["form_id"])
    if not form:
        return False
    if not reviewer_allowed(member,guild,form["service"]["reviewer_roles"]):
        return False
    # Non-administrators must also have access to the private review channel.
    if member.guild_permissions.administrator or member.id==guild.owner_id:
        return True
    review=guild.get_channel(int(application.get("review_channel_id") or form["review_channel_id"]))
    return isinstance(review,discord.TextChannel) and not review.permissions_for(guild.default_role).view_channel and review.permissions_for(member).view_channel
