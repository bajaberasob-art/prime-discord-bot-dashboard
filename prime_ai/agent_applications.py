"""Local staff requests. Application answers never enter chat previews or model prompts."""
import re

import discord

from .agent_security import guard_targets
from .errors import AccessDenied

ACTIONS = {"application_approve": "قبول", "application_reject": "رفض",
           "application_claim": "استلام", "application_priority": "أولوية", "form_edit": "تعديل"}
PRIORITIES = ("عادية", "مرتفعة", "عاجلة")
FIELDS = {"name": "اسم", "description": "وصف", "cooldown_hours": "مدة الانتظار بالساعات"}


def parse(prompt):
    from .agent_services import Request, Notice, norm
    from .agent_commands import safe_text
    if len(prompt) > 600 or "\n" in prompt or "\r" in prompt:
        return
    text = norm(prompt)
    target = r"(?:طلب )?التقديم (?:رقم )?#?([1-9][0-9]{0,8})"
    if m := re.fullmatch(r"(?:لو سمحت |ممكن )?(اقبل|وافق علي|ارفض|استلم) " + target, text):
        kind = {"ارفض": "application_reject", "استلم": "application_claim"}.get(m[1], "application_approve")
        return Request(kind, (int(m[2]),))
    if m := re.fullmatch(r"(?:عدل|غير|حدد) اولوي[هة] " + target + r" (?:الي )?(عادي[هة]|مرتفع[هة]|عاجل[هة])", text):
        return Request("application_priority", (int(m[1]), PRIORITIES.index(m[2][:-1] + "ة")))
    form = r"(?:ال)?نموذج(?: التقديم)? (?:رقم )?#?([1-9][0-9]{0,8})(?: الي)?"
    if m := re.fullmatch(r"(?:عدل|غير|حدد) (?:انتظار|مدة انتظار) " + form + r" ([0-9]{1,3})(?: ساع[هة]| ساعات)?", text):
        if int(m[2]) > 720:
            raise Notice("مدة الانتظار من صفر إلى 720 ساعة.")
        return Request("form_edit", (int(m[1]), "cooldown_hours", int(m[2])))
    literal = re.fullmatch(r"([^«»]+) «([^«»]+)»", prompt.strip())
    if literal and (m := re.fullmatch(r"(?:عدل|غير) (اسم|وصف) " + form, norm(literal[1]))):
        key = "name" if m[1] == "اسم" else "description"
        value = safe_text(literal[2], 80 if key == "name" else 500)
        if len(value) < (2 if key == "name" else 1):
            raise Notice("اكتب نصًا صالحًا بين « ».")
        return Request("form_edit", (int(m[2]), key, value))


async def snapshot(service, guild, actor, channel, req, config):
    import community_applications_store as store
    from application_review_permissions import may_review_application
    from .agent_services import Notice

    safety = config["safety"]
    guard_targets(guild, actor, guild.me, req.kind, {}, channel, safety)
    if (not safety.get("enabled") or safety.get("dry_run", True)
            or not config.get("agent", {}).get("applications", True)):
        raise AccessDenied("applications_disabled")
    if not isinstance(channel, discord.TextChannel) or channel.permissions_for(guild.default_role).view_channel:
        raise Notice("استخدم قناة المراجعة الخاصة بهذا النموذج.")
    ident = req.args[0]
    if req.kind == "form_edit":
        if not channel.permissions_for(actor).manage_guild:
            raise AccessDenied("manage_guild")
        form = await store.get_application_form(guild.id, ident)
        if not form or form["review_channel_id"] != channel.id:
            raise AccessDenied("review_channel")
        if form[req.args[1]] == req.args[2]:
            raise Notice("النموذج مطابق للمطلوب بالفعل.")
        return form
    async with store.connect() as db:
        revision = await store.review_revision(db, guild.id, ident)
    app = await store.get_community_application(guild.id, ident)
    if (not revision or not app or app["form_review_channel_id"] != channel.id
            or not await may_review_application(guild, app, actor)):
        raise AccessDenied("application_review")
    if app["status"] != "pending" or app.get("cancelled_at"):
        raise Notice("التقديم لم يعد بانتظار المراجعة.")
    if req.kind == "application_claim" and app.get("assigned_reviewer_id"):
        raise Notice("التقديم مستلم بالفعل.")
    if req.kind == "application_priority" and app.get("priority") == req.args[1]:
        raise Notice("الأولوية مطابقة للمطلوب.")
    if req.kind in {"application_approve", "application_reject"}:
        if app["user_id"] == actor.id:
            raise AccessDenied("self_review")
        if not service.cog.bot.get_cog("Applications"):
            raise Notice("وحدة التقديمات غير متاحة.")
    if req.kind == "application_approve":
        if app.get("latest_message_kind") == "request":
            raise Notice("انتظر رد المتقدم على طلب المعلومات.")
        if app.get("payment_reference") and not app.get("payment_confirmed_by"):
            raise Notice("يلزم التحقق اليدوي من الدفع أولًا.")
        if app.get("accepted_role_id") or app.get("service_kind_snapshot") == "personal_role":
            import prime_ai_runtime as runtime
            from .linked_commands import ensure_command_policy_binding
            tools = ["assign_role"]
            if app.get("service_kind_snapshot") == "personal_role":
                tools.append("create_role")
            for tool in tools:
                _, policy, _ = await runtime.action_access(guild, actor, channel, tool, config)
                for scope in (config.get("access", {}), policy):
                    if scope.get("allowed_channels") and str(channel.id) not in scope["allowed_channels"]:
                        raise AccessDenied("action_channel_denied")
            await ensure_command_policy_binding(guild, actor, channel, "give_role")
            member = await guild.fetch_member(app["user_id"])
            if (member.guild.id != guild.id or member.id != app["user_id"] or member.bot
                    or not actor.guild_permissions.manage_roles or not guild.me.guild_permissions.manage_roles
                    or member.top_role >= guild.me.top_role
                    or (actor.id != guild.owner_id and member.top_role >= actor.top_role)):
                raise AccessDenied("application_member")
            targets = {"member": member}
            if app.get("accepted_role_id"):
                role = guild.get_role(app["accepted_role_id"])
                if (not role or role.managed or role.is_default() or role >= guild.me.top_role
                        or (actor.id != guild.owner_id and role >= actor.top_role)):
                    raise AccessDenied("application_role")
                targets["role"] = role
            guard_targets(guild, actor, guild.me, "assign_role", targets, channel, safety)
    return dict(revision=revision, name=app["form_name"], applicant=app["user_id"],
                role=app.get("accepted_role_id"), personal=app.get("service_kind_snapshot") == "personal_role",
                approvals=app["approvals_required"], message=app.get("review_message_id"))


def preview(req, state):
    from .agent_services import clean
    if req.kind == "form_edit":
        ident, key, value = req.args
        return f"تعديل {FIELDS[key]} النموذج #{ident} · {clean(state['name'])} إلى {discord.utils.escape_markdown(str(value))}. تبقى التقديمات السابقة محفوظة."
    text = f"{ACTIONS[req.kind]} التقديم #{req.args[0]} · {clean(state['name'])}"
    if req.kind == "application_priority":
        return text + " · " + PRIORITIES[req.args[1]]
    if req.kind == "application_claim":
        return text + " لحسابك."
    text += f" · المتقدم <@{state['applicant']}>"
    if req.kind == "application_approve":
        if state["role"]:
            text += f" · رتبة القبول <@&{state['role']}>"
        if state["personal"]:
            text += " · إنشاء رتبة شخصية"
        text += f" · الموافقات المطلوبة {state['approvals']} · قد تُنفّذ خطوات تسليم الخدمة."
    return text + "\nقد يرسل نظام التقديمات إشعار القرار للمتقدم."


async def execute(service, it, actor, req, expected, config):
    import community_applications_store as store
    from interaction_runtime import InteractionProxy
    from prime_ai_service import record_audit
    from .agent_services import Notice
    guild, channel = it.guild, it.channel
    if await service.cog._take_action_rate_limits(guild, actor, req.kind, config):
        raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
    current = await snapshot(service, guild, actor, channel, req, config)
    if expected != current:
        raise Notice("تغيّر التقديم أو النموذج. أعد المراجعة.")
    ident = req.args[0]
    await record_audit(guild.id, actor.id, "A1 " + req.kind, "طلب بعد التأكيد", str(ident))
    if req.kind == "form_edit":
        values = {**current, req.args[1]: req.args[2]}
        await store.update_application_form(
            guild.id, ident, values["name"], values["description"], values["review_channel_id"],
            values["accepted_role_id"], values["cooldown_hours"], values["questions"],
            actor_id=actor.id, expected_form=current)
        return f"تم تعديل النموذج #{ident}."
    revision = current["revision"]
    if req.kind == "application_claim":
        if not await store.claim_application_for_reviewer(guild.id, ident, actor.id, expected=revision):
            raise Notice("لم يعد التقديم متاحًا للاستلام.")
        return f"استلمت التقديم #{ident}."
    if req.kind == "application_priority":
        if not await store.set_application_priority(guild.id, ident, req.args[1], expected=revision):
            raise Notice("تغيّر التقديم قبل تعديل الأولوية.")
        return f"تم ضبط أولوية التقديم #{ident} على {PRIORITIES[req.args[1]]}."
    decision = {"application_approve": "approved", "application_reject": "rejected"}[req.kind]
    proxy = InteractionProxy(it, deferred=True)
    proxy.user = actor
    # The cog edits its original review card. Never replace the A1 confirmation.
    proxy.message = None
    if current["message"]:
        original = await channel.fetch_message(current["message"])
        if original.author.id != guild.me.id:
            raise AccessDenied("review_message")
        proxy.message = original
    cog = service.cog.bot.get_cog("Applications")
    await cog.review_application(proxy, ident, decision, expected_revision=revision)
