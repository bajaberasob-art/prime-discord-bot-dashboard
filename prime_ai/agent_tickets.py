"""Requester-bound ticket actions. All mutations belong to the Community cog."""
from __future__ import annotations

import re

import discord

from interaction_runtime import InteractionProxy
from .agent_security import guard_targets
from .errors import AccessDenied

MEMBER_ACTIONS = {"ticket_add": "add", "ticket_remove": "remove", "ticket_assign": "transfer"}
PRIORITY = {"عادية": "normal", "عاديه": "normal", "مرتفعة": "high", "مرتفعة جدا": "management",
            "عالية": "high", "عاجلة": "management", "عاجله": "management"}
STATUS = {"قيد المعالجة": "active", "قيد المعالجه": "active", "بانتظار العميل": "waiting_user",
          "بانتظار العضو": "waiting_user", "بانتظار الدعم": "waiting_staff", "بانتظار فريق الدعم": "waiting_staff"}
ACTIONS = {
    "ticket_add": ("add_member", "منح العضو حق الاطلاع على التذكرة وسجلها والمشاركة فيها"),
    "ticket_remove": ("remove_member", "إزالة صلاحيات العضو الخاصة بالتذكرة"),
    "ticket_assign": ("transfer", "تحويل استلام التذكرة لموظف دعم"),
    "ticket_priority": ("priority", "ضبط أولوية التذكرة"),
    "ticket_status": (None, "تحديث حالة التذكرة"),
    "ticket_note": ("note", "إضافة ملاحظة داخلية عبر نموذج خاص بفريق الدعم"),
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

    text = re.sub(r"^(?:ممكن |لو سمحت )", "", text)
    uid = r"<@!?([0-9]{15,22})>"
    if m := re.fullmatch(r"(?:اضف|ضيف|ادخل) " + uid + r" (?:الي |في |لل?)" + TICKET, text):
        return Request("ticket_add", (int(m[1]),))
    if m := re.fullmatch(r"(?:ازل|شيل|احذف|اخرج) " + uid + " من " + TICKET, text):
        return Request("ticket_remove", (int(m[1]),))
    if m := re.fullmatch(r"(?:حول|سلم|انقل) " + TICKET + r" (?:الي |ل)(?:الموظف )?" + uid, text):
        return Request("ticket_assign", (int(m[1]),))
    if re.fullmatch(r"(?:اضف|سجل|اكتب) ملاحظ[هة] داخلي[هة](?: علي | لل?| في )" + TICKET, text):
        return Request("ticket_note")
    if re.match(r"(?:اضف|سجل|اكتب) ملاحظ[هة] داخلي[هة] ", text):
        from .agent_services import Notice
        raise Notice("اكتب «أضف ملاحظة داخلية للتذكرة» وحدها ثم أدخل نص الملاحظة في النافذة الخاصة.")
    if m := re.fullmatch(r"(?:حدد|اضبط|خلي|غير) (اولوي[هة]|حال[هة]) " + TICKET + r" (?:الي )?(.{3,32})", text):
        priority = m[1].startswith("اول")
        if value := (PRIORITY if priority else STATUS).get(m[2]):
            return Request("ticket_priority" if priority else "ticket_status", (value,))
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


def preview(req, snapshot):
    text = f"{ACTIONS[req.kind][1]} · #{snapshot[0]}"
    if req.kind == "transfer":
        text += " · " + discord.utils.escape_mentions(discord.utils.escape_markdown(snapshot[-1]["label"]))
    elif req.kind in MEMBER_ACTIONS:
        text += f" · <@{req.args[0]}>"
    elif req.kind in {"ticket_priority", "ticket_status"}:
        choices = PRIORITY if req.kind == "ticket_priority" else STATUS
        text += " · " + next(label for label, value in choices.items() if value == req.args[0])
    return text


async def member_state(guild, channel, actor, row, req, safety, community):
    uid = req.args[0]
    member = await guild.fetch_member(uid)
    if (member.id != uid or member.guild.id != guild.id or member.bot or uid == row.get("user_id")
            or member.top_role >= guild.me.top_role
            or (actor.id != guild.owner_id and member.top_role >= actor.top_role)):
        raise AccessDenied("ticket_member")
    guard_targets(guild, actor, guild.me, "ticket_member", {"member": member}, channel, safety)
    if req.kind == "ticket_assign":
        if uid == row.get("claimed_by") or not community._is_ticket_staff(member, row):
            raise AccessDenied("ticket_staff")
        previous = row.get("claimed_by")
        if previous and previous != actor.id:
            old = await guild.fetch_member(int(previous))
            guard_targets(guild, actor, guild.me, "ticket_member", {"member": old}, channel, safety)
    elif uid == row.get("claimed_by"):
        raise AccessDenied("ticket_claimed")
    overwrite = channel.overwrites_for(member)
    if req.kind == "ticket_add" and (not overwrite.is_empty() or channel.permissions_for(member).view_channel):
        raise AccessDenied("ticket_existing_access")
    if req.kind == "ticket_remove" and overwrite.view_channel is not True:
        raise AccessDenied("ticket_no_explicit_access")
    if req.kind != "ticket_assign" and any(
            key not in {"view_channel", "read_messages", "send_messages", "read_message_history", "attach_files"}
            and flag is not None for key, flag in overwrite):
        raise AccessDenied("ticket_custom_overwrite")
    return uid, tuple(sorted(r.id for r in member.roles)), tuple(p.value for p in overwrite.pair())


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
    if req.kind in {"ticket_priority", "ticket_status"} and req.args[0] == row.get(
            "priority" if req.kind == "ticket_priority" else "status"):
        raise Notice("التذكرة في الحالة المطلوبة بالفعل.")
    if (permission == "claim" or req.kind in MEMBER_ACTIONS) and not perms.manage_roles:
        raise AccessDenied("ticket_permissions")
    roles = tuple(sorted(str(r) for r in row.get("support_role_ids", [])))
    seniors = tuple(sorted(str(r) for r in row.get("senior_role_ids", [])))
    affected = roles if permission == "claim" or req.kind == "ticket_assign" else seniors if req.kind == "escalate" else ()
    if set(affected).intersection(safety.get("protected_role_ids", [])):
        raise AccessDenied("protected_role")
    for rid in affected:
        role = guild.get_role(int(rid))
        if not role or role.is_default():
            raise AccessDenied("invalid_ticket_role")
        if permission == "claim" or req.kind == "ticket_assign":
            guard_targets(guild, actor, guild.me, "ticket", {"role": role}, channel, safety)
            if role.managed or role >= guild.me.top_role:
                raise AccessDenied("ticket_role_hierarchy")
    if req.kind == "escalate":
        from cogs.community import TICKET_PRIORITIES

        if row.get("priority", "normal") not in TICKET_PRIORITIES[:-1]:
            raise Notice("لا توجد أولوية أعلى متاحة لهذه التذكرة.")
    target = None
    if req.kind in MEMBER_ACTIONS:
        target = await member_state(guild, channel, actor, row, req, safety, community)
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
               channel.category_id, roles, seniors, row.get("user_id"), target, category)
    return community, binding, cfg


async def execute(service, it, req, expected, *, note=None):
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
        if req.kind in MEMBER_ACTIONS:
            await community.handle_ticket_member_action(proxy, MEMBER_ACTIONS[req.kind], str(req.args[0]))
        elif req.kind == "ticket_priority":
            await community.set_ticket_priority_from_interaction(proxy, req.args[0])
        elif req.kind == "ticket_status":
            await community.set_ticket_status_from_interaction(proxy, req.args[0], preserve_claim=True)
        elif req.kind == "ticket_note":
            from .agent_commands import safe_text
            content = safe_text(note, 1000)
            if not content:
                raise Notice("اكتب ملاحظة غير فارغة.")
            await community.add_internal_note_from_interaction(proxy, content)
        elif req.kind == "close_ticket":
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
