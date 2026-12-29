"""Explicitly reviewed service creation. Never replace a guild's ticket defaults."""
import re
import hashlib
import discord
import aiosqlite

from . import agent_aigon, agent_recovery, catalog_items, catalog_prices, rename_history
from .agent_security import guard_targets
from .errors import AccessDenied

SERVICES = {**agent_aigon.SERVICES, **agent_recovery.SERVICES, "undo_rename": "undo_rename", **dict.fromkeys(catalog_prices.ACTIONS | catalog_items.ACTIONS.keys(), "store"), "undo_draft": "store", "ticket_panel": "tickets", "store_draft": "store", "undo_panel": "tickets"}
TYPES = {"خلفية": "background", "شارة": "badge", "لون": "card_color", "علم": "flag",
         "قالب": "card_template", "شكل": "shape", "شعار": "club_logo"}


def parse(prompt):
    from .agent_services import Request
    from .agent_commands import safe_text
    if len(prompt) > 600 or "\n" in prompt:
        return
    text = prompt.strip()
    if recovery := agent_recovery.parse(text):
        return recovery
    if rename := re.fullmatch(r"تراجع عن تغيير اسم (?:القناة |الروم )?<#([0-9]{15,22})>", text):
        return Request("undo_rename", (int(rename[1]),))
    if pricing := catalog_prices.parse(text) or catalog_items.parse(text):
        return pricing
    panel = re.fullmatch(
        r"(?:سوي|انشئ|أنشئ|انشر) لوحة تذاكر (?:هنا )?«([^«»]+)» (?:لرتبة|رتبة الدعم) <@&([0-9]{15,22})>"
        r"(?: تحت قسم (?:<#([0-9]{15,22})>|([0-9]{15,22})))?", text)
    if panel:
        labels = tuple(safe_text(x, 80) for x in re.split("[،,|]", panel[1]))
        if 1 <= len(labels) <= 10 and all(labels) and len(set(labels)) == len(labels):
            destination = panel[3] or panel[4]
            args = (int(panel[2]), labels)
            return Request("ticket_panel", args + (int(destination),) if destination else args)
        raise ValueError("categories")
    undo = re.fullmatch(r"تراجع عن لوحة التذاكر ([0-9]{15,22})", text)
    if undo:
        return Request("undo_panel", (int(undo[1]),))
    if undo := re.fullmatch(r"تراجع عن مسودة المنتج #?([1-9][0-9]{0,10})", text):
        return Request("undo_draft", (int(undo[1]),))
    draft = re.fullmatch(r"(?:سوي|انشئ|أنشئ) مسودة منتج (\w+) «([^«»]+)» ([a-z0-9_-]{1,80}) بسعر ([0-9٠-٩]{1,10})", text)
    if draft and draft[1] in TYPES:
        return Request("store_draft", (TYPES[draft[1]], safe_text(draft[2], 100), draft[3], int(draft[4])))


def preview(req, snapshot=None):
    if req.kind == "plan_list":
        return "عرض خططك المركبة في هذه القناة لك وحدك."
    if req.kind in agent_recovery.SERVICES:
        return f"راجع {len(snapshot)} خطوات من الخطة السابقة. ستُعرض موافقة جديدة قبل التنفيذ."
    if req.kind in agent_aigon.SERVICES:
        return agent_aigon.preview(req, snapshot)
    if req.kind == "undo_rename":
        return f"استرجاع اسم <#{req.args[0]}> السابق. راجع الاسم في نافذة التأكيد الخاصة."
    if req.kind in catalog_items.ACTIONS:
        return catalog_items.preview(req, snapshot)
    if req.kind in catalog_prices.ACTIONS:
        return catalog_prices.preview(snapshot)
    if req.kind == "ticket_panel":
        parent = f" · تحت القسم {req.args[2]}" if len(req.args) == 3 else ""
        return f"لوحة جديدة هنا · فريق الدعم <@&{req.args[0]}> يرى التذاكر الخاصة{parent}\n" + " · ".join(req.args[1])
    if req.kind == "undo_panel":
        return f"سحب لوحة A1 رقم {req.args[0]} هنا. تبقى التذاكر المفتوحة."
    if req.kind == "undo_draft":
        return f"سحب مسودة المنتج #{req.args[0]} غير المنشورة من المتجر المشترك."
    kind, name, slug, price = req.args
    return f"مسودة غير منشورة في المتجر المشترك · {kind} · {name} · {slug} · {price} moon"


async def snapshot(service, guild, channel, actor, req, config):
    from .agent_services import Notice
    if req.kind in agent_aigon.SERVICES:
        try:
            return await agent_aigon.snapshot(service, guild, channel, actor, req, config)
        except agent_aigon.store.ShopError as exc:
            raise Notice(str(exc)) from exc
    if not actor.guild_permissions.administrator:
        raise AccessDenied("admin_required")
    if req.kind == "plan_list":
        return ()
    if req.kind in agent_recovery.SERVICES:
        return await agent_recovery.snapshot(guild, channel, actor, req)
    if req.kind == "undo_rename":
        return await rename_history.review(service.cog.bot, guild, channel, actor, req.args[0], config)
    if SERVICES[req.kind] == "store":
        from profile_store_admin import can_manage_catalog, validate_catalog_item_payload, review_p1_draft
        if not can_manage_catalog(service.cog.bot, actor.id):
            raise AccessDenied("store_owner")
        if req.kind in catalog_items.ACTIONS:
            if channel.permissions_for(guild.default_role).view_channel:
                raise Notice("راجع تفاصيل المتجر المشترك من قناة خاصة.")
            return await catalog_items.review(guild.id, actor.id, req)
        if req.kind in catalog_prices.ACTIONS:
            if channel.permissions_for(guild.default_role).view_channel:
                raise Notice("راجع تسعير المتجر المشترك من قناة خاصة.")
            return await catalog_prices.review(guild.id, actor.id, req)
        if req.kind == "undo_draft":
            return await review_p1_draft(guild.id, actor.id, req.args[0])
        kind, name, slug, price = req.args
        body = dict(item_type=kind, name=name, slug=slug, price=price, is_active=False)
        validate_catalog_item_payload(body)
        return body
    if not isinstance(channel, discord.TextChannel) or not service.cog.bot.get_cog("Community"):
        raise AccessDenied("ticket_channel")
    me = channel.permissions_for(guild.me)
    if not (me.send_messages and me.embed_links and me.read_message_history and me.manage_channels and me.manage_roles):
        raise AccessDenied("ticket_permissions")
    if req.kind == "undo_panel":
        mid, = req.args
        async with service.db.connect() as db:
            cur = await db.execute("""SELECT categories,title,description FROM ticket_panels
                WHERE guild_id=? AND channel_id=? AND message_id=? AND version=1""", (guild.id, channel.id, mid))
            row = await cur.fetchone()
        if not row or (row[1], row[2]) not in {
                ("مركز التذاكر · A1", f"A1:{actor.id}"),
                ("مركز التذاكر · P1", f"P1:{actor.id}")}:
            raise Notice("تقدر تسحب لوحة أنشأتها هنا عبر A1 فقط، بشرط أنها ما تعدّلت.")
        msg = await channel.fetch_message(mid)
        if msg.author.id != guild.me.id or msg.edited_at or msg.content or not msg.embeds or msg.embeds[0].title != row[1]:
            raise AccessDenied("changed_panel")
        return tuple(row)
    rid, labels, *destination = req.args
    category_id = channel.category_id
    if destination:
        category_id, = destination
        parent = guild.get_channel(category_id)
        access = config.get("access", {})
        if (not isinstance(parent, discord.CategoryChannel) or parent.guild.id != guild.id
                or not parent.permissions_for(actor).view_channel
                or str(category_id) in access.get("blocked_channels", ())
                or (access.get("allowed_channels") and str(category_id) not in access["allowed_channels"])):
            raise AccessDenied("ticket_destination")
        permissions = parent.permissions_for(guild.me)
        if not (permissions.view_channel and permissions.manage_channels and permissions.manage_roles):
            raise AccessDenied("ticket_destination")
        guard_targets(guild, actor, guild.me, "ticket_panel", {}, parent, config["safety"])
    role = guild.get_role(rid)
    if not role or role.managed or role.is_default() or role >= guild.me.top_role or (
            actor.id != guild.owner_id and role >= actor.top_role):
        raise AccessDenied("support_role")
    guard_targets(guild, actor, guild.me, "ticket_panel", {"role": role}, channel, config["safety"])
    from cogs.community import normalize_ticket_categories
    return normalize_ticket_categories([
        dict(key="p1-"+hashlib.sha256(label.encode()).hexdigest()[:20], label=label,
             role_id=rid, ping_role_ids=[], category_id=category_id) for label in labels])


async def execute(service, it, actor, req, expected, config):
    from .agent_services import Notice
    from prime_ai_service import record_audit
    if req.kind in agent_aigon.SERVICES:
        try:
            return await agent_aigon.execute(service,it,actor,req,expected,config)
        except agent_aigon.store.ShopError as exc:
            raise Notice(str(exc)) from exc
    guild, channel = it.guild, it.channel
    if req.kind == "plan_list":
        await snapshot(service,guild,channel,actor,req,config)
        return await agent_recovery.report(guild,channel,actor)
    action = "rename_channel" if req.kind == "undo_rename" else req.kind
    if req.kind == "product_info":
        current = await snapshot(service, guild, channel, actor, req, config)
        return discord.utils.escape_markdown(catalog_items.preview(req, current))
    if await service.cog._take_action_rate_limits(guild, actor, action, config):
        raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
    current = await snapshot(service, guild, channel, actor, req, config)
    if current != expected:
        raise Notice("تغيّرت الإعدادات. أعد الطلب.")
    if req.kind in agent_recovery.SERVICES:
        import prime_ai_control as control
        kind = "undo" if req.kind == "plan_undo" else "resume"
        if len(current) > config["safety"].get("max_action_count", 3):
            raise Notice("الخطوات المتبقية تتجاوز حد السيرفر الحالي.")
        operation = await control.create_operation(guild_id=guild.id,user_id=actor.id,channel_id=channel.id,
            request=f"p1_agent:{kind}:{req.args[0]}", intent="SERVER_ACTION", skill="actions",
            steps=current, permissions={})
        return await service.cog._post_approval(guild,actor,channel,operation,"p1_agent")
    await record_audit(guild.id, actor.id, "A1 "+req.kind, "طلب بعد التأكيد", str(channel.id))
    if req.kind == "undo_rename":
        return await rename_history.restore(service.cog.bot, guild, channel, actor, current)
    if req.kind in catalog_items.ACTIONS:
        await catalog_items.review(guild.id, actor.id, req, expected=current)
        return f"تم تحديث المنتج #{req.args[0]} في المتجر المشترك."
    if req.kind in catalog_prices.ACTIONS:
        await catalog_prices.review(guild.id, actor.id, req, expected=current)
        return f"تم تحديث تسعير المنتج #{req.args[0]} في المتجر المشترك."
    if req.kind == "undo_draft":
        from profile_store_admin import review_p1_draft
        await review_p1_draft(guild.id, actor.id, req.args[0], expected=current)
        return "سُحبت المسودة من المتجر."
    if req.kind == "store_draft":
        from profile_store_admin import insert_catalog_item
        try:
            row = await insert_catalog_item(current, guild_id=guild.id, actor_id=actor.id, p1_draft=True)
        except aiosqlite.IntegrityError as exc:
            raise Notice("تعذّر الحفظ. تأكد أن رمز المنتج غير مستخدم.") from exc
        return f"حُفظت المسودة #{row['item_id']}، أكمل التصميم من إدارة المتجر ثم اكتب «انشر المنتج {row['item_id']}»."
    if req.kind == "undo_panel":
        mid, = req.args
        await channel.get_partial_message(mid).delete()
        await service.db.delete_ticket_panel(guild.id, channel.id, mid)
        return "سُحبت اللوحة وبقيت التذاكر."
    from cogs.community import TicketSelectView
    title = "مركز التذاكر · A1"
    view = TicketSelectView(current, guild.id)
    sent = await channel.send(embed=discord.Embed(title=title, description="اختر القسم لفتح تذكرة خاصة.", color=0x6366F1),
                              view=view, allowed_mentions=discord.AllowedMentions.none())
    try:
        await service.db.save_ticket_panel(guild.id, channel.id, sent.id, current,
                                           title=title, description=f"A1:{actor.id}")
    except Exception:
        await sent.delete()
        await service.db.delete_ticket_panel(guild.id, channel.id, sent.id)
        raise
    return f"نُشرت اللوحة. لسحبها اكتب «تراجع عن لوحة التذاكر {sent.id}»."
