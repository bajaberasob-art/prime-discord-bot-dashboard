"""Local application and event requests. No provider sees form answers."""
import re

import discord

from .agent_security import guard_targets
from .errors import AccessDenied

WRITES = {"form_toggle", "cancel_event"}


def parse(text):
    from .agent_services import Request

    match = re.fullmatch(r"(?:لو سمحت |ممكن )?(فعل|افتح|وقف|اوقف|عطل|اقفل) (?:ال)?نموذج(?: التقديم)? (?:رقم )?#?([1-9]\d{0,8})", text)
    if match:
        return Request("form_toggle", (int(match[2]), match[1] in {"فعل", "افتح"}))
    match = re.fullmatch(r"(?:الغ|الغي|الغي لي) (?:ال)?فعالي[هة] (?:رقم )?#?([1-9]\d{0,8})", text)
    if match:
        return Request("cancel_event", (int(match[1]),))
    match = re.fullmatch(r"(?:اعرض|وريني|ورني|راجع|افتح)(?: لي)? (?:طلب التقديم|التقديم) (?:رقم )?#?([1-9]\d{0,8})", text)
    if match:
        return Request("review_application", (int(match[1]),))


async def review_application(it, actor, app_id):
    from application_review_permissions import may_review_application
    from community_applications_store import get_community_application
    from cogs.applications import Applications

    application = await get_community_application(it.guild.id, app_id)
    if not await may_review_application(it.guild, application, actor):
        raise AccessDenied("application_review_denied")
    if application["status"] != "pending" or application.get("cancelled_at"):
        return "هذا التقديم لم يعد بانتظار المراجعة."
    form = {"name": application["form_name"], "questions": application["questions"]}
    embed = Applications.build_application_embed(form, application)
    # Decisions and fulfilment can notify an applicant privately. Only expose
    # the native read-only embed here, never a decision or payment callback.
    await it.followup.send(embed=embed, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


async def snapshot(service, guild, actor, channel, req):
    from .agent_services import Notice

    if req.kind == "cancel_event":
        from cogs.community_events import get_event

        event = await get_event(guild.id, req.args[0])
        if not event or event["status"] != "scheduled" or event["channel_id"] != channel.id:
            raise Notice("اطلب إلغاء فعالية مجدولة من قناة إعلانها نفسها.")
        if not service.cog.bot.get_cog("CommunityEvents"):
            raise Notice("وحدة الفعاليات غير متاحة.")
        return event

    from community_applications_store import get_application_form

    form_id, enable = req.args
    form = await get_application_form(guild.id, form_id)
    if not form or form["enabled"] == enable:
        raise Notice("النموذج غير موجود أو في الحالة المطلوبة بالفعل.")
    _, stored = await service.cog._load_runtime_policies(guild.id)
    safety = stored["config"]["safety"]
    review = guild.get_channel(int(form["review_channel_id"]))
    if not isinstance(review, discord.TextChannel) or not review.permissions_for(actor).view_channel:
        raise AccessDenied("review_channel_unavailable")
    guard_targets(guild, actor, guild.me, req.kind, {}, review, safety)
    if enable:
        bot = review.permissions_for(guild.me)
        if (review.permissions_for(guild.default_role).view_channel or
                not (bot.view_channel and bot.send_messages and bot.embed_links)):
            raise Notice("تحتاج قناة المراجعة إلى خصوصية وصلاحيات إرسال للبوت قبل فتح النموذج.")
        if form.get("accepted_role_id"):
            role = guild.get_role(int(form["accepted_role_id"]))
            if (not role or role.is_default() or role.managed or role >= guild.me.top_role
                    or (guild.owner_id != actor.id and role >= actor.top_role)):
                raise AccessDenied("application_role")
            guard_targets(guild, actor, guild.me, "assign_role", {"role": role}, review, safety)
    return form


async def execute(service, it, actor, req, expected):
    from interaction_runtime import InteractionProxy
    from prime_ai_service import record_audit
    from .agent_services import Notice

    guild = it.guild
    _, stored = await service.cog._load_runtime_policies(guild.id)
    cfg = stored["config"]
    safety = cfg["safety"]
    guard_targets(guild, actor, guild.me, req.kind, {}, it.channel, safety)
    integration = "events" if req.kind == "cancel_event" else "applications"
    if (safety.get("dry_run", True) or not safety["enabled"]
            or not cfg.get("agent", {}).get(integration, True)
            or not safety.get("prompt_injection_protection", True)
            or not safety.get("mass_action_protection", True)):
        raise AccessDenied("writes_unavailable")
    if await service.cog._take_action_rate_limits(guild, actor, req.kind, cfg):
        raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
    current = await snapshot(service, guild, actor, it.channel, req)
    if current != expected:
        raise Notice("تغيّرت التفاصيل منذ المراجعة. أعد الطلب.")
    await record_audit(guild.id, actor.id, "P1 " + req.kind, "طلب بعد التأكيد", str(req.args[0]))
    if req.kind == "cancel_event":
        cog = service.cog.bot.get_cog("CommunityEvents")
        if not cog:
            raise AccessDenied("events_unavailable")
        proxy = InteractionProxy(it, deferred=True)
        proxy.user = actor
        await cog.event_cancel.callback(cog, proxy, req.args[0])
        return

    from community_applications_store import set_application_form_enabled

    form_id, enable = req.args
    if not await set_application_form_enabled(guild.id, form_id, enable, actor_id=actor.id, expected_form=current):
        raise Notice("تغيّر النموذج. أعد الطلب للمراجعة.")
    return f"تم {'تفعيل' if enable else 'إيقاف'} النموذج #{form_id}."
