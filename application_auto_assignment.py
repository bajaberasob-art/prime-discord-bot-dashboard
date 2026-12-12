"""Least-loaded assignment using current, service-scoped eligible reviewers."""
from __future__ import annotations
import logging
import discord
from application_review_permissions import may_review_application
from community_applications_store import (get_application_form,get_community_application,
    auto_assign_service_request,list_unassigned_service_requests)
logger=logging.getLogger(__name__)

async def assign_service_request(guild,application):
    form=await get_application_form(guild.id,application["form_id"])
    if not form or not form["service"]["auto_assign"]:
        return None
    members={}
    for role_id in form["service"]["reviewer_roles"]:
        role=guild.get_role(int(role_id))
        if role:
            for member in role.members:
                if not member.bot and member.id!=int(application["user_id"]):
                    members[member.id]=member
    candidates=[]
    for member in members.values():
        if await may_review_application(guild,application,member):
            candidates.append(member.id)
    reviewer=await auto_assign_service_request(guild.id,application["id"],candidates)
    if reviewer:
        from application_event_embeds import publish_service_event
        await publish_service_event(guild,application,"operations","توزيع الطلب تلقائياً")
    return reviewer

async def process_auto_assignments(bot):
    for row in await list_unassigned_service_requests():
        guild=bot.get_guild(row["guild_id"])
        if guild:
            try:
                application=await get_community_application(guild.id,row["id"])
                if application:
                    await assign_service_request(guild,application)
            except Exception:
                logger.exception("Service auto assignment failed for %s",row["id"])
