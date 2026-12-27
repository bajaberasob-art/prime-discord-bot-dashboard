"""Requester-bound ticket actions. All mutations belong to the Community cog."""
from __future__ import annotations

import re

import discord

from interaction_runtime import InteractionProxy
from .agent_security import guard_targets
from .errors import AccessDenied

ACTIONS = {
    "close_ticket": ("close", "إغلاق التذكرة وحفظ السجل وحذف القناة. نظام التذاكر يحاول إرسال التقييم لصاحبها بالخاص"),
    "ticket_digest": (None, "ملخص محلي لآخر 50 رسالة في التذكرة، يظهر لك وحدك"),
    "claim": ("claim", "استلام التذكرة حصريًا لك"),
    "unclaim": ("claim", "ترك التذكرة وإعادتها لفريق الدعم"),
    "escalate": ("priority", "رفع أولوية التذكرة وتنبيه المشرفين"),
    "transfer": ("transfer", "نقل قناة التذكرة إلى قسم"),
}
TICKET = r"(?:(?:هذي|هذه|هذا) )?(?:ال)?(?:تذكر[هة]|تكت|تيكت)(?: هذي| هذه| هذا)?"


def parse(text):
    from .agent_services import Request

    if re.fullmatch(r"(?:ممكن |لو سمحت )?(?:اغلق|اقفل|قفل|سكر) " + TICKET, text):
        return Request("close_ticket")
    if re.fullmatch(r"(?:لخص|لخص لي|ملخص|اعرض ملخص) " + TICKET, text):
        return Request("ticket_digest")
    match = re.fullmatch(r"(?:ممكن |لو سمحت )?(استلم|امسك|اترك|فك استلام|صعد|ارفع اولوي[هة]) " + TICKET, text)
    if match:
        return Request({"استلم": "claim", "امسك": "claim", "اترك": "unclaim",
                        "فك استلام": "unclaim"}.get(match[1], "escalate"))
    match = re.fullmatch(r"(?:انقل|حول) " + TICKET + r" (?:الي |ل)(?:قسم )?([\w -]{1,60})", text)
    if match:
        return Request("transfer", (match[1],))


async def context(service, guild, actor, channel, req):
    from .agent_services import Notice, norm

    community = service.cog.bot.get_cog("Community")
    row = await service.db.get_ticket_by_channel(channel.id)
    if (not community or not row or row["guild_id"] != guild.id or row["channel_id"] != channel.id
            or row["status"] == "closed"):
        raise Notice("اطلب هذا الإجراء من داخل التذكرة المفتوحة نفسها.")
    permission, _ = ACTIONS[req.kind]
    if not await community._ticket_action_allowed(actor, row, permission):
        raise AccessDenied("ticket_policy")
    perms = channel.permissions_for(guild.me)
    if req.kind in {"ticket_digest", "close_ticket"} and not (
            perms.read_message_history and channel.permissions_for(actor).read_message_history):
        raise AccessDenied("ticket_history")
    if req.kind == "ticket_digest":
        return community, (row["id"], row["status"], row.get("user_id")), {}
    if not (perms.manage_channels and perms.view_channel and perms.send_messages and perms.embed_links):
        raise AccessDenied("ticket_bot_permissions")
    _, snapshot = await service.cog._load_runtime_policies(guild.id)
    cfg = snapshot["config"]
    safety = cfg["safety"]
    guard_targets(guild, actor, guild.me, "ticket", {}, channel, safety)
    if not cfg.get("agent", {}).get("tickets", True) or safety.get("dry_run", True) or not safety["enabled"]:
        raise AccessDenied("ticket_disabled")
    if req.kind == "claim" and row.get("claimed_by"):
        raise Notice("التذكرة مستلمة بالفعل.")
    if req.kind == "unclaim" and row.get("claimed_by") != actor.id:
        raise Notice("تقدر تترك التذكرة اللي استلمتها أنت فقط.")
    if permission == "claim" and not perms.manage_roles:
        raise AccessDenied("ticket_permissions")
    roles = tuple(sorted(str(r) for r in row.get("support_role_ids", [])))
    seniors = tuple(sorted(str(r) for r in row.get("senior_role_ids", [])))
    affected = roles if permission == "claim" else seniors if req.kind == "escalate" else ()
    if set(affected).intersection(safety.get("protected_role_ids", [])):
        raise AccessDenied("protected_role")
    for rid in affected:
        role = guild.get_role(int(rid))
        if not role or role.is_default():
            raise AccessDenied("invalid_ticket_role")
        if permission == "claim":
            guard_targets(guild, actor, guild.me, "ticket", {"role": role}, channel, safety)
            if role.managed or role >= guild.me.top_role:
                raise AccessDenied("ticket_role_hierarchy")
    if req.kind == "escalate":
        from cogs.community import TICKET_PRIORITIES

        if row.get("priority", "normal") not in TICKET_PRIORITIES[:-1]:
            raise Notice("لا توجد أولوية أعلى متاحة لهذه التذكرة.")
    category = None
    if req.kind == "transfer":
        from cogs.community import normalize_ticket_categories

        options = await service.db.get_ticket_options(guild.id)
        matches = [c for c in normalize_ticket_categories(options) if norm(c["label"]) == req.args[0]]
        if len(matches) != 1 or not matches[0].get("category_id"):
            raise Notice("حدّد اسم قسم تذاكر واحد له وجهة موجودة.")
        category = matches[0]
        parent = guild.get_channel(int(category["category_id"]))
        if (not isinstance(parent, discord.CategoryChannel) or not parent.permissions_for(actor).view_channel
                or not parent.permissions_for(guild.me).manage_channels):
            raise AccessDenied("ticket_destination")
        guard_targets(guild, actor, guild.me, "ticket", {}, parent, safety)
    binding = (row["id"], row["status"], row.get("claimed_by"), row.get("priority"),
               channel.category_id, roles, seniors, category)
    return community, binding, cfg


async def execute(service, it, req, expected):
    from prime_ai_service import record_audit
    from .agent_services import Notice

    key = (it.guild.id, it.channel.id)
    if key in service.ticket_busy:
        raise Notice("يوجد إجراء قيد التنفيذ على التذكرة.")
    service.ticket_busy.add(key)
    try:
        actor = await service.authorize(it.guild, it.channel, it.user.id, req.kind)
        community, current, cfg = await context(service, it.guild, actor, it.channel, req)
        if expected != current:
            raise Notice("تغيّرت التذكرة بعد المراجعة. أعد الطلب.")
        if req.kind == "ticket_digest":
            messages = [m async for m in it.channel.history(limit=50) if not m.author.bot]
            if not messages:
                return "ما فيه رسائل أعضاء ضمن آخر 50 رسالة."
            def excerpt(message):
                content = " ".join(message.content.split())[:220] or "مرفق أو رسالة بلا نص"
                return discord.utils.escape_markdown(discord.utils.escape_mentions(content))
            owner = [m for m in messages if m.author.id == current[2]]
            lines = [f"تذكرة #{current[0]} · {len(messages)} رسالة بشرية ضمن آخر 50 رسالة"]
            if owner:
                lines.append("آخر كلام صاحب التذكرة · " + excerpt(owner[0]))
            lines.append("آخر المستجدات")
            lines.extend(f"<t:{int(m.created_at.timestamp())}:R> · {excerpt(m)}" for m in reversed(messages[:3]))
            return "\n".join(lines)[:1900]
        if await service.cog._take_action_rate_limits(it.guild, actor, "ticket", cfg):
            raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
        await record_audit(it.guild.id, actor.id, "A1 ticket", "طلب " + req.kind, str(current[0]))
        proxy = InteractionProxy(it, deferred=True)
        proxy.user = actor
        if req.kind == "close_ticket":
            await community.close_ticket_from_interaction(proxy, "إغلاق بطلب فريق الدعم عبر A1")
        elif req.kind == "transfer":
            await community.transfer_ticket_category_from_interaction(proxy, current[-1])
        elif req.kind == "claim":
            await community.claim_ticket_from_interaction(proxy)
        elif req.kind == "unclaim":
            await community.unclaim_ticket_from_interaction(proxy)
        elif req.kind == "escalate":
            await community.escalate_ticket_from_interaction(proxy)
    finally:
        service.ticket_busy.discard(key)
