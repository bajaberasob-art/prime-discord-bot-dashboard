"""Local, guild-scoped P1 diagnostics. The model never supplies a repair target."""
from __future__ import annotations

import asyncio
import logging
import re
from collections import defaultdict
from dataclasses import dataclass

import discord

from .agent_routing import agent_enabled
from .agent_security import guard_targets
from .agent_tools import matches_result
from .errors import AccessDenied, InvalidToolPlan
from .linked_commands import ensure_command_policy_binding

LOG = logging.getLogger(__name__)
RISK = ("administrator", "manage_guild", "manage_roles", "manage_channels",
        "manage_webhooks", "ban_members", "kick_members", "moderate_members")
LEVELS = ("🔴 عاجل", "🟠 يحتاج مراجعة", "🔵 ملاحظة")
READS = (("server_information", "fetch_server_data"), ("roles", "fetch_roles"),
         ("channels", "fetch_channels"))


@dataclass(frozen=True)
class Finding:
    level: int
    title: str
    detail: str
    fix: str = ""
    target: int = 0
    value: str = ""
    revision: int = -1


def ident(value):
    return int(value) if str(value).isascii() and str(value).isdigit() else 0


def dangers(role):
    return [k for k in RISK if getattr(role.permissions, k, False)]


def label(obj):
    name = discord.utils.escape_mentions(discord.utils.escape_markdown(obj.name[:55]))
    return f"{name} (`{obj.id}`)"


def missing(channel, me, names):
    permissions = channel.permissions_for(me)
    return [name for name in names if not getattr(permissions, name, False)]


def duplicates(items, roles=False):
    groups = defaultdict(list)
    used = {obj.name.casefold() for obj in items}
    for obj in items:
        if roles and (obj.managed or obj.is_default()):
            continue
        scope = () if roles else (obj.category_id, obj.type)
        groups[scope, obj.name.strip().casefold()].append(obj)
    for group in groups.values():
        first, *others = sorted(group, key=lambda obj: obj.id)
        for obj in others:
            slug = re.sub(r"[^a-z0-9_\-\u0600-\u06ff]", "", obj.name.lower().replace(" ", "-"))[:64]
            name = f"{slug}-{obj.id % 100000}" if slug else ""
            fix = ""
            if name and name.casefold() not in used:
                if roles and not dangers(obj):
                    fix = "edit_role"
                elif not roles and isinstance(obj, discord.TextChannel):
                    fix = "rename_channel"
            yield Finding(2, "اسم رتبة مكرر" if roles else "اسم قناة مكرر داخل القسم نفسه",
                          f"{label(obj)} يشابه `{first.id}`. راجع الغرض منهما قبل إعادة التسمية.",
                          fix, obj.id, name)


def inspect(guild, roles, channels, snapshot, tickets, panels, settings, categories, logs):
    issues = []
    add = issues.append
    me, everyone = guild.me, guild.default_role
    by_role = {r.id: r for r in roles}
    by_channel = {c.id: c for c in channels}
    config, revision = snapshot["settings"], snapshot["revision"]
    if me is None:
        raise AccessDenied("bot_member_unavailable")
    for role in roles:
        flags = dangers(role)
        if flags and not role.managed:
            add(Finding(0 if role.is_default() else 1, "صلاحيات حساسة للجميع" if role.is_default()
                        else "رتبة بصلاحيات حساسة", f"{label(role)} · {', '.join(flags)}. تحقّق من الحاجة لها."))
    issues.extend(duplicates(roles, True))
    issues.extend(duplicates(channels))
    if me.guild_permissions.administrator:
        add(Finding(2, "البوت يملك Administrator", "راجع إمكانية الاكتفاء بالصلاحيات اللازمة للميزات المفعّلة."))
    for c in channels:
        override = c.overwrites_for(everyone)
        elevated = [k for k in RISK if getattr(override, k, None) is True]
        if elevated:
            add(Finding(0, "سماح حساس للجميع داخل قناة", f"{label(c)} · {', '.join(elevated)}"))
        parent = by_channel.get(c.category_id)
        if parent and not parent.permissions_for(everyone).view_channel and c.permissions_for(everyone).view_channel:
            add(Finding(1, "قناة مرئية للجميع داخل قسم مخفي",
                        f"{label(c)} · راجع استثناء القناة قبل مزامنة الأذونات مع القسم."))

    def check_channel(raw, title, required=("view_channel", "send_messages"), *, category=False, welcome=False):
        cid = ident(raw)
        obj = by_channel.get(cid)
        expected = discord.CategoryChannel if category else discord.TextChannel
        if not isinstance(obj, expected):
            add(Finding(1, title, f"الوجهة `{cid}` مفقودة أو نوعها غير مناسب. اختر وجهة صحيحة.",
                        "welcome" if welcome else "", cid, revision=revision))
            return None
        absent = missing(obj, me, required)
        if absent:
            add(Finding(1, title, f"{label(obj)} · ينقص البوت {', '.join(absent)}.",
                        "welcome" if welcome else "", cid, revision=revision))
        return obj

    welcome = config.get("welcome_channel_id")
    if config.get("welcome_enabled", True):
        required = ["view_channel", "send_messages"]
        if config.get("welcome_embed_enabled"):
            required.append("embed_links")
        if config.get("welcome_generated_image_enabled"):
            required.append("attach_files")
        fallback = getattr(guild.system_channel, "id", 0)
        if welcome and ident(welcome) not in by_channel and fallback:
            add(Finding(2, "الترحيب يستخدم قناة النظام بدل المحذوفة", f"وجهة الاحتياط <#{fallback}>."))
        check_channel(welcome or fallback, "وجهة الترحيب", required, welcome=True)
    elif welcome:
        add(Finding(2, "الترحيب متوقف", "توجد قناة محفوظة. فعّله من الإعدادات إذا كان التوقف غير مقصود."))
    for key, title in (("leave_channel_id", "المغادرة"), ("log_channel_id", "السجل"),
                       ("rules_channel_id", "القوانين"), ("leaderboard_channel_id", "الترتيب")):
        if config.get(key) and ident(config[key]):
            check_channel(config[key], title)
    for cid in {ident(v) for v in logs.values()} - {0, ident(config.get("log_channel_id"))}:
        check_channel(cid, "توجيه السجلات")
    for key, title in (("member_auto_role_id", "الأعضاء"), ("bot_auto_role_id", "البوتات")):
        rid = ident(config.get(key) or (config.get("auto_role_id") if key == "member_auto_role_id" else 0))
        if not rid:
            continue
        role = by_role.get(rid)
        reason = ""
        if not role:
            reason = "الرتبة مفقودة"
        elif dangers(role) or str(rid) in {str(x) for x in (config.get("management_role_ids") or {}).values()}:
            reason = "قد تمنح صلاحيات إدارية تلقائيًا"
        elif role.managed or role.is_default() or not role < me.top_role:
            reason = "الرتبة مُدارة أو خارج نطاق البوت"
        elif not me.guild_permissions.manage_roles:
            add(Finding(1, "تعذّر توزيع الرتب", "راجع صلاحية Manage Roles للبوت."))
        if reason:
            add(Finding(0 if role and dangers(role) else 1, "رتبة انضمام " + title,
                        f"`{rid}` · {reason}. راجع التعيين التلقائي.", "auto", rid, key, revision))
    for field in ("verified_role_id", "unverified_role_id", "captcha_role_id", "quarantine_role_id"):
        if config.get(field) and ident(config[field]) not in by_role:
            add(Finding(1, "مرجع رتبة مفقود", f"{field} · راجع إعدادات التحقق والحماية."))
    if config.get("verified_role_id") and config["verified_role_id"] == config.get("unverified_role_id"):
        add(Finding(0, "تعارض رتب التحقق", "الموثق وغير الموثق يستخدمان الرتبة نفسها. اختر رتبتين مختلفتين."))

    for field, title in (("log_channel_id", "سجل التذاكر"), ("evaluation_channel_id", "تقييم التذاكر")):
        if settings.get(field):
            check_channel(settings[field], title)
    cats, staff = set(), set()
    for row in [settings, *categories]:
        for field in ("category_id", "open_category_id", "default_open_category_id", "closed_category_id"):
            if row.get(field):
                cats.add(ident(row[field]))
        for field in ("ping_role_ids", "staff_role_ids"):
            staff.update(ident(i) for i in row.get(field) or [])
        if row.get("role_id"):
            staff.add(ident(row["role_id"]))
    for cid in cats:
        check_channel(cid, "قسم التذاكر", ("view_channel", "manage_channels", "manage_roles"), category=True)
    for rid in staff:
        if rid == guild.id or rid not in by_role:
            add(Finding(0 if rid == guild.id else 1, "رتبة دعم غير مناسبة",
                        f"`{rid}` · راجع صلاحيات فريق التذاكر."))
    for cid, mid in panels:
        if check_channel(cid, "لوحة التذاكر", ("view_channel", "read_message_history", "send_messages")) and not mid:
            add(Finding(1, "لوحة بلا رسالة", f"<#{cid}> · راجع نشر اللوحة."))
    for ticket in tickets:
        cid = ident(ticket["channel_id"])
        c = check_channel(cid, "قناة تذكرة نشطة", ("view_channel", "send_messages", "manage_channels"))
        if not c:
            continue
        if c.permissions_for(everyone).view_channel:
            add(Finding(0, "تذكرة نشطة ظاهرة للجميع",
                        f"{label(c)} · امنع رؤية الجميع وراجع أي سماح مستقل للرتب.",
                        "ticket", cid, str(ticket["id"])))
        allowed = {ident(i) for field in ("support_role_ids", "senior_role_ids") for i in ticket.get(field) or []}
        unexpected = [r for r, override in c.overwrites.items()
                      if isinstance(r, discord.Role) and not r.is_default() and not r.managed
                      and not r.permissions.administrator and r.id not in allowed | staff
                      and override.view_channel is True]
        if unexpected:
            names = "، ".join(label(r) for r in unexpected[:3])
            add(Finding(1, "رتب لها استثناء رؤية تذكرة", f"{label(c)} · راجع السماح الإضافي لـ {names}."))
        if ticket.get("user_id") and c.overwrites_for(discord.Object(int(ticket["user_id"]), type=discord.Member)).view_channel is False:
            add(Finding(1, "صاحب التذكرة ممنوع من رؤيتها", f"{label(c)} · راجع استثناء العضو."))
    return issues


class Changed(Exception):
    pass


def inspect_agent(config, roles, channels, me, commands=(), jobs=(), skills=()):
    """Review references without discarding stale restrictions or widening access."""
    issues = []
    role_ids = {str(r.id) for r in roles}
    by_channel = {str(c.id): c for c in channels}
    channel_ids = set(by_channel)

    def check(title, values, known):
        unknown = sorted({str(v) for v in values if v} - known)
        if unknown:
            issues.append(Finding(1, title, f"{len(unknown)} مراجع مفقودة · " + "، ".join(unknown[:5])))

    def policy(title, row):
        check(title + " · رتب", [*row.get("allowed_roles", []), row.get("minimum_role_id")], role_ids)
        check(title + " · قنوات", row.get("allowed_channels", []), channel_ids)

    access, safety = config.get("access", {}), config["safety"]
    policy("وصول A1", access)
    for name, ids in (("roles", role_ids), ("channels", channel_ids)):
        blocked = set(access.get("blocked_" + name, []))
        check("حظر الوصول · " + name, blocked, ids)
        if blocked.intersection(access.get("allowed_" + name, [])):
            issues.append(Finding(1, "تعارض السماح والحظر", "الحظر يتقدّم على السماح · " + name))
    check("رتب محمية", safety.get("protected_role_ids", []), role_ids)
    check("قنوات محمية", safety.get("protected_channel_ids", []), channel_ids)
    check("شخصيات القنوات", config.get("channel_personas", {}), channel_ids)
    check("استثناءات الرتب", config.get("role_overrides", {}), role_ids)
    for key, row in config.get("actions", {}).items():
        policy(key, row)
    for skill in skills:
        policy(skill["name"], skill)
    talk = config.get("talk_channel", {})
    if talk.get("enabled"):
        cid = talk.get("channel_id")
        channel = by_channel.get(cid)
        if not isinstance(channel, discord.TextChannel):
            issues.append(Finding(0, "قناة الإدارة مفقودة أو غير نصية", "اختر قناة نصية من إعدادات A1."))
        else:
            needed = missing(channel, me, ("view_channel", "send_messages", "read_message_history"))
            if needed:
                issues.append(Finding(1, "صلاحيات ناقصة في قناة الإدارة", "، ".join(needed)))
            if (cid in access.get("blocked_channels", []) or access.get("legacy_allowlist_conflict")
                    or (access.get("allowed_channels") and cid not in access["allowed_channels"])):
                issues.append(Finding(1, "قناة الإدارة تتعارض مع سياسة الوصول", label(channel)))
    for item in commands:
        check(item["name"] + " · رتب الأمر", [item.get("role_id"), *item.get("allowed_roles", [])], role_ids)
        selected = item.get("allowed_channels", [])
        check(item["name"] + " · قنوات الأمر", selected, channel_ids)
        if not item.get("enabled", True):
            continue
        blocked, unavailable = [], []
        required = ("view_channel", "send_messages") + (("embed_links",) if item.get("title") else ())
        for cid in selected:
            if cid not in by_channel:
                continue
            if cid in access.get("blocked_channels", []) or (
                    access.get("allowed_channels") and cid not in access["allowed_channels"]):
                blocked.append(cid)
            elif needed := missing(by_channel[cid], me, required):
                unavailable.append(cid + " · " + "، ".join(needed))
        if blocked:
            issues.append(Finding(1, item["name"] + " · تعارض مع قنوات A1", "، ".join(blocked[:5])))
        if unavailable:
            issues.append(Finding(1, item["name"] + " · صلاحيات البوت الناقصة", " / ".join(unavailable[:5])))
    for job in jobs:
        if job["state"] in {"done", "missed"}:
            continue
        check("قنوات المهمة " + job["id"], [job["source"], job["channel"]], channel_ids)
        target = by_channel.get(str(job["channel"]))
        if target and job["state"] == "active":
            required = ("view_channel", "manage_roles") if job.get("kind") == "lock" else ("view_channel", "send_messages")
            if needed := missing(target, me, required):
                issues.append(Finding(1, "صلاحيات مهمة " + job["id"], "، ".join(needed)))
            for cid in {str(job["source"]), str(job["channel"])}:
                if cid in access.get("blocked_channels", []) or cid in safety.get("protected_channel_ids", []) or (
                        access.get("allowed_channels") and cid not in access["allowed_channels"]):
                    issues.append(Finding(1, "تعارض سياسة المهمة " + job["id"], cid))
        if job["state"] == "uncertain":
            issues.append(Finding(1, "مهمة تحتاج مراجعة", job["id"] + " · تحقّق من النتيجة قبل استئنافها."))
    return issues


def inspect_jail(guild, layout, channels):
    if not layout:
        return
    by_id = {ch.id: ch for ch in channels}
    if not isinstance(by_id.get(layout["category"]), discord.CategoryChannel):
        yield Finding(0, "قسم السجن المرتبط مفقود", str(layout["category"]))
    for cid in layout["rooms"]:
        room = by_id.get(int(cid))
        if not isinstance(room, discord.TextChannel) or room.category_id != layout["category"]:
            yield Finding(0, "قناة السجن مفقودة أو منقولة", cid)
        elif (room.overwrites_for(guild.default_role).view_channel is not False or
              any(target != guild.me and isinstance(target, discord.Role) and overwrite.view_channel is True
                  for target, overwrite in room.overwrites.items())):
            yield Finding(0, "راجع خصوصية قناة السجن", cid)
        elif needed := missing(room, guild.me, ("view_channel", "manage_roles")):
            yield Finding(1, "تعذر ضبط عزل السجن", cid + " · " + "، ".join(needed))


def inspect_forms(guild, forms, channels, roles):
    """Check configuration only. Never retrieve submitted answers."""
    by_id = {c.id: c for c in channels}
    by_role = {r.id: r for r in roles}
    for form in forms:
        ref = f"نموذج #{form['id']}"
        channel = by_id.get(ident(form.get("review_channel_id")))
        if not isinstance(channel, discord.TextChannel):
            yield Finding(1, "قناة مراجعة التقديم مفقودة", ref)
        else:
            if channel.permissions_for(guild.default_role).view_channel:
                yield Finding(0, "قناة التقديم مكشوفة للجميع", ref + " · " + label(channel))
            needed = missing(channel, guild.me, ("view_channel", "send_messages", "embed_links"))
            if needed:
                yield Finding(1, "صلاحيات مراجعة التقديم ناقصة", ref + " · " + "، ".join(needed))
        for rid in form.get("service", {}).get("reviewer_roles", []):
            if ident(rid) not in by_role:
                yield Finding(1, "رتبة مراجعة التقديم مفقودة", ref + f" · {ident(rid)}")
        if form.get("accepted_role_id"):
            role = by_role.get(ident(form["accepted_role_id"]))
            if not role:
                yield Finding(1, "رتبة قبول التقديم مفقودة", ref)
            elif role.is_default() or dangers(role):
                yield Finding(0, "رتبة قبول تحتاج مراجعة أمنية", ref + " · " + label(role))
            elif role.managed or role >= guild.me.top_role or not guild.me.guild_permissions.manage_roles:
                yield Finding(1, "لا يستطيع البوت منح رتبة القبول", ref + " · " + label(role))


async def scan_authorized(service, guild, cfg):
    """Load the same persisted P1 records for the dashboard and p1check."""
    from prime_ai_control import get_skills, list_operations, timestamp

    commands, jobs, skills = [], [], []
    if hasattr(service.cog, "custom") and hasattr(service.cog, "scheduler"):
        commands, jobs, skills = await asyncio.gather(
            service.cog.custom.store.listing(guild.id),
            service.cog.scheduler.store.listing(guild.id), get_skills(guild.id))
    findings, totals = await scan(guild, service.db, agent=(cfg, commands, jobs, skills))
    if getattr(service.cog, "bot", None) is not None:
        operations = await list_operations(guild.id, 50)
        for operation in operations:
            if operation["request"].startswith("p1_agent:") and operation["status"] == "RUNNING":
                if operation["expires_at"] <= timestamp():
                    findings.append(Finding(1, "تنفيذ A1 معلق",
                        f"راجع الخطة `{operation['operation_id']}` وحالة السيرفر قبل إعادة أي خطوة."))
        economy = service.cog.bot.get_cog("Economy")
        if economy:
            from aigon import store
            market = await store.shop(guild.id)
            if market["message"]:
                channel = guild.get_channel(int(market["channel"]))
                if channel is None:
                    findings.append(Finding(1, "قناة متجر آيغون مفقودة", "انشر اللوحة من جديد في قناة موجودة."))
                for key, rule in market["items"].items():
                    required = rule.get("requires_role")
                    if rule["enabled"] and required and not guild.get_role(int(required)):
                        findings.append(Finding(1, "رتبة الوصول إلى لون آيغون مفقودة",
                            f"اللون {key} · راجع رتبة الوصول من الداشبورد."))
    return sorted(findings, key=lambda item: item.level), totals



async def scan(guild, db, *, messages=True, agent=None):
    gid = guild.id
    snapshot = await db.get_guild_settings(gid)
    settings = await db.get_ticket_settings(gid)
    panels = set()
    for cfg in (await db.get_ticket_config(gid), await db.get_ticket_dropdown_config(gid)):
        if cfg and (cfg.get("channel_id") or cfg.get("message_id")):
            panels.add((ident(cfg.get("channel_id")), ident(cfg.get("message_id"))))
    async with db.connect() as conn:
        cur = await conn.execute("SELECT channel_id,message_id FROM ticket_panels WHERE guild_id=?", (gid,))
        panels.update((ident(c), ident(m)) for c, m in await cur.fetchall())
    categories = await db.get_ticket_categories(gid)
    dropdown = await db.get_ticket_dropdown_categories(gid)
    tickets = await db.get_active_tickets(gid)
    logs = await db.get_logging_channels(gid)
    roles, channels = await asyncio.gather(guild.fetch_roles(), guild.fetch_channels())
    issues = inspect(guild, roles, channels, snapshot, tickets, panels, settings, categories+dropdown, logs)
    if agent is not None:
        cfg, commands, jobs, skills = agent
        issues.extend(inspect_agent(cfg, roles, channels, guild.me, commands, jobs, skills))
        if hasattr(db, "get_jail_layout"):
            issues.extend(inspect_jail(guild, await db.get_jail_layout(gid), channels))
        if cfg.get("agent", {}).get("applications", False):
            from community_applications_store import get_application_forms
            try:
                forms = await get_application_forms(gid)
                issues.extend(inspect_forms(guild, forms, channels, roles))
                if len(forms) == 100:
                    issues.append(Finding(2, "حد فحص التقديمات", "اقتصر الفحص على أول 100 نموذج."))
            except Exception:
                LOG.warning("Could not audit application settings for guild %s", gid, exc_info=True)
                issues.append(Finding(2, "فحص التقديمات غير مكتمل", "تعذّر تحميل إعدادات النماذج."))
    if messages:
        by_id = {ch.id: ch for ch in channels}
        # Sequential reads respect Discord rate limits. Bound wall time and
        # report partial coverage instead of silently dropping later panels.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 18
        for index, (cid, mid) in enumerate(sorted(panels)):
            ch = by_id.get(cid)
            if not mid or not isinstance(ch, discord.TextChannel):
                continue
            try:
                async with asyncio.timeout_at(deadline):
                    message = await ch.fetch_message(mid)
                controls = [child for row in message.components for child in getattr(row, "children", ())
                            if getattr(child, "custom_id", None)]
                if message.author.id != guild.me.id or not controls:
                    issues.append(Finding(1, "لوحة تحتاج مراجعة", f"<#{cid}> · تحقق من الرسالة `{mid}` وأزرارها."))
                elif any(getattr(control, "disabled", False) for control in controls):
                    issues.append(Finding(1, "عناصر معطّلة في لوحة التذاكر",
                                          f"<#{cid}> · راجع أزرار الرسالة `{mid}` وقوائمها."))
            except TimeoutError:
                issues.append(Finding(2, "فحص جزئي للرسائل",
                                      f"انتهت مهلة فحص اللوحات. تبقّى {len(panels)-index} من {len(panels)}."))
                break
            except discord.NotFound:
                issues.append(Finding(1, "رسالة لوحة التذاكر مفقودة", f"<#{cid}> · أعد نشر اللوحة بدل الرسالة `{mid}`."))
            except discord.HTTPException:
                issues.append(Finding(2, "تعذّر فحص رسالة اللوحة", f"<#{cid}> · راجع صلاحية قراءة السجل."))
    return sorted(issues, key=lambda i: i.level), (len(channels), len(roles), len(tickets))


def change_text(issue, choice=0):
    if issue.fix == "welcome":
        return f"توجيه الترحيب إلى <#{choice}> بدل الوجهة الحالية. ستظهر رسائل الترحيب هناك."
    if issue.fix == "auto":
        if issue.value == "member_auto_role_id":
            return "إيقاف رتبة انضمام الأعضاء وإزالة الإعداد الاحتياطي القديم. تبقى الرتب الممنوحة سابقًا."
        return "إيقاف رتبة انضمام البوتات. تبقى الرتب الممنوحة سابقًا."
    if issue.fix == "ticket":
        return (f"منع رؤية @everyone في <#{issue.target}> فقط. قد ينفصل التزامن مع القسم. "
                "تبقى استثناءات الرتب والأعضاء الأخرى، وقد يظل وصول بعض الرتب ممكنًا.")
    return f"تغيير اسم `{issue.target}` إلى `{issue.value}` مع الاحتفاظ بالمعرّف."


class Audit:
    def __init__(self, cog, db, service, runtime):
        self.cog, self.db, self.ai, self.runtime = cog, db, service, runtime
        self.busy = set()

    async def authorize(self, guild, uid, source, write=False):
        actor = await guild.fetch_member(uid)
        if uid != guild.owner_id and not actor.guild_permissions.administrator:
            raise AccessDenied("administrator_required")
        settings, snapshot = await self.cog._load_runtime_policies(guild.id)
        cfg = snapshot["config"]
        if (not settings["enabled"] or not agent_enabled(cfg)
                or (settings["allowed_channel_ids"] and str(source.id) not in settings["allowed_channel_ids"])
                or not self.runtime.access_allowed(cfg, actor, source)[0]):
            raise AccessDenied("audit_disabled")
        for skill, action in READS:
            await self.runtime.skill_policy(guild.id, skill, actor, source, action)
        if write:
            safety = cfg["safety"]
            if (not safety["enabled"] or safety.get("dry_run", True)
                    or not safety.get("prompt_injection_protection", True)
                    or not safety.get("mass_action_protection", True)):
                raise AccessDenied("repairs_disabled")
            guard_targets(guild, actor, guild.me, "audit", {}, source, safety)
        return actor, cfg

    async def invite(self, guild, actor, channel):
        if actor.id != guild.owner_id and not actor.guild_permissions.administrator:
            return await channel.send("فحص السيرفر متاح للمالك والأدمن فقط.")
        await channel.send("🔎 فحص إيجوس · افتح التقرير داخل القناة. تفاصيله تظهر لك وحدك.",
                           view=Launch(self, actor.id, guild.id, channel.id))

    async def repair(self, guild, uid, source, issue, choice=0):
        if guild.id in self.busy:
            raise Changed("فيه إصلاح قيد التنفيذ. أعد الفحص بعد انتهائه.")
        self.busy.add(guild.id)
        try:
            actor, cfg = await self.authorize(guild, uid, source, True)
            current, _ = await scan(guild, self.db, messages=False)
            if not issue.fix or issue not in current:
                raise Changed("تغيّرت الحالة بعد الفحص. أعد الفحص قبل الإصلاح.")
            tool = {"ticket": "set_channel_mode", "auto": "assign_role", "welcome": "send_message"}.get(
                issue.fix, issue.fix)
            if await self.cog._take_action_rate_limits(guild, actor, tool, cfg):
                raise Changed("حد الإجراءات نشط. انتظر قليلًا.")
            detail = f"{issue.fix} target={issue.target} value={issue.value} choice={choice}"
            await self.ai.record_audit(guild.id, uid, "A1 audit repair", "طلب إصلاح", detail)
            await self.apply(guild, actor, source, cfg, issue, choice)
            try:
                await self.ai.record_audit(guild.id, uid, "A1 audit repair", "تم الإصلاح", detail)
            except Exception:
                LOG.exception("P1 repair completed, audit update failed")
                return "تم التغيير لكن تعذّر تسجيل النتيجة. أعد الفحص."
            return "✅ تم التغيير المحدد. أعد الفحص لتحديث التقرير."
        finally:
            self.busy.discard(guild.id)

    async def apply(self, guild, actor, source, cfg, issue, choice):
        safety = cfg["safety"]
        if issue.fix in ("rename_channel", "edit_role"):
            key = "role_id" if issue.fix == "edit_role" else "channel_id"
            step = {"tool": issue.fix, "arguments": {key: str(issue.target), "name": issue.value}}
            receipt = await self.runtime.execute_tool(self.cog.bot, guild, actor, source, step)
            if not matches_result(step, receipt):
                raise Changed("لم يتأكد تغيير الاسم. أعد الفحص قبل المحاولة.")
            return
        if issue.fix == "ticket":
            step = {"tool": "set_channel_mode", "arguments": {"channel_id": str(issue.target), "mode": "read_only"}}
            await self.runtime.validate_action_policy(self.cog.bot, guild, actor, source, step, cfg)
            await ensure_command_policy_binding(guild, actor, source, "lock")
            ticket = await self.db.get_ticket_by_channel(issue.target)
            ch = await guild.fetch_channel(issue.target)
            if (not ticket or ticket["guild_id"] != guild.id or str(ticket["id"]) != issue.value
                    or ticket["status"] == "closed" or not isinstance(ch, discord.TextChannel)
                    or ch.guild.id != guild.id or not ch.permissions_for(guild.default_role).view_channel
                    or guild.default_role.permissions.administrator):
                raise Changed("تغيّرت التذكرة أو لا يمكن حمايتها بتعديل القناة وحده.")
            if ch.id != source.id:
                await ensure_command_policy_binding(guild, actor, ch, "lock")
            guard_targets(guild, actor, guild.me, "ticket", {}, ch, safety)
            owner = discord.Object(int(ticket["user_id"]), type=discord.Member)
            if (ch.overwrites_for(owner).view_channel is not True or
                    (not guild.me.guild_permissions.administrator and ch.overwrites_for(guild.me).view_channel is not True)):
                raise Changed("امنح صاحب التذكرة والبوت إذن رؤية صريحًا قبل إخفائها عن الجميع.")
            override = ch.overwrites_for(guild.default_role)
            override.view_channel = False
            await ch.set_permissions(guild.default_role, overwrite=override, reason=f"A1 ticket privacy by {actor.id}")
            fresh = await guild.fetch_channel(issue.target)
            if fresh.permissions_for(guild.default_role).view_channel:
                raise Changed("تعذر تأكيد إخفاء التذكرة عن الجميع. راجع صلاحياتها.")
            return
        if issue.fix == "welcome":
            channel = guild.get_channel(choice)
            if not isinstance(channel, discord.TextChannel) or choice == issue.target:
                raise Changed("اختر قناة نصية بديلة.")
            old = guild.get_channel(issue.target)
            if old:
                guard_targets(guild, actor, guild.me, "welcome", {}, old, safety)
            if str(issue.target) in safety.get("protected_channel_ids", []):
                raise AccessDenied("protected_channel")
            await self.runtime.validate_action_policy(self.cog.bot, guild, actor, source,
                {"tool": "send_message", "arguments": {"channel_id": str(choice), "content": "A1"}}, cfg)
            snapshot = await self.db.get_guild_settings(guild.id)
            required = ["view_channel", "send_messages"]
            if snapshot["settings"].get("welcome_embed_enabled"):
                required.append("embed_links")
            if snapshot["settings"].get("welcome_generated_image_enabled"):
                required.append("attach_files")
            if missing(channel, guild.me, required):
                raise Changed("البوت يفتقد الصلاحيات اللازمة في القناة البديلة.")
            changes = {"welcome_channel_id": choice}
        elif issue.fix == "auto" and issue.value in ("member_auto_role_id", "bot_auto_role_id"):
            if guild.owner_id != actor.id:
                raise Changed("إيقاف رتبة الانضمام من التقرير مخصص لمالك السيرفر.")
            settings = (await self.db.get_guild_settings(guild.id))["settings"]
            keys = [issue.value]
            if issue.value == "member_auto_role_id":
                keys.append("auto_role_id")
            if any(str(settings.get(k)) in safety.get("protected_role_ids", []) for k in keys):
                raise AccessDenied("protected_role")
            changes = dict.fromkeys(keys)
        else:
            raise AccessDenied("unsupported_repair")
        try:
            await self.db.update_guild_settings(guild.id, expected_revision=issue.revision,
                                                audit_actor=actor.id, **changes)
        except self.db.SettingsConflict as exc:
            raise Changed("تغيّرت إعدادات السيرفر. أعد الفحص.") from exc


class Private(discord.ui.View):
    def __init__(self, audit, uid, gid, cid):
        super().__init__(timeout=180)
        self.audit, self.uid, self.gid, self.cid = audit, uid, gid, cid

    def context(self):
        return self.audit, self.uid, self.gid, self.cid

    async def interaction_check(self, it):
        if (it.user.id == self.uid and it.guild_id == self.gid and it.channel_id == self.cid
                and (it.user.id == it.guild.owner_id or it.user.guild_permissions.administrator)):
            return True
        await it.response.send_message("هذا الفحص مخصص للإداري الذي طلبه.", ephemeral=True)
        return False

    async def on_error(self, it, error, item):
        LOG.error("P1 audit failed", exc_info=(type(error), error, error.__traceback__))
        await it.followup.send("تعذّر إكمال العملية. راجع حالة السيرفر قبل إعادة الطلب.", ephemeral=True)


class Launch(Private):
    @discord.ui.button(label="افتح تقرير الفحص", style=discord.ButtonStyle.primary)
    async def show(self, it, button):
        await it.response.defer(ephemeral=True, thinking=True)
        try:
            _, cfg = await self.audit.authorize(it.guild, self.uid, it.channel)
            if self.audit.ai.allow_request(self.gid, self.uid, action="p1-audit", limit=3, window_seconds=60):
                return await it.followup.send("انتظر قليلًا قبل الفحص التالي.", ephemeral=True)
            issues, counts = await scan_authorized(self.audit, it.guild, cfg)
        except (AccessDenied, discord.Forbidden, discord.NotFound):
            return await it.followup.send("تعذّر الفحص. راجع صلاحيات البوت وسياسات قراءة السيرفر.", ephemeral=True)
        report = Report(*self.context(), issues=issues, counts=counts)
        await it.followup.send(embed=report.embed(), view=report, ephemeral=True,
                               allowed_mentions=discord.AllowedMentions.none())


class Report(Private):
    def __init__(self, *args, issues, counts, page=0):
        super().__init__(*args)
        self.issues, self.counts, self.page = issues, counts, page
        self.pages = max(1, (len(issues)+4)//5)
        self.prev.disabled = page == 0
        self.forward.disabled = page+1 >= self.pages
        self.visible = list(enumerate(issues[page*5:page*5+5], page*5+1))
        options = [discord.SelectOption(label=f"{i} · {issue.title}", value=str(i))
                   for i, issue in self.visible if issue.fix]
        if options:
            self.menu = discord.ui.Select(placeholder="معاينة إصلاح واحد", row=1, options=options)
            self.menu.callback = self.pick
            self.add_item(self.menu)

    def embed(self):
        channels, roles, tickets = self.counts
        totals = "  ·  ".join(f"{name} {sum(i.level == n for i in self.issues)}"
                              for n, name in enumerate(LEVELS))
        embed = discord.Embed(title="تقرير فحص إيجوس",
            description=f"{channels} قناة وقسم · {roles} رتبة · {tickets} تذكرة نشطة\n{totals}",
            color=0xED4245 if any(i.level == 0 for i in self.issues) else 0x5865F2)
        for n, issue in self.visible:
            embed.add_field(name=f"{n}. {LEVELS[issue.level]} · {issue.title}", value=issue.detail, inline=False)
        if not self.issues:
            embed.description += "\nلم تظهر ملاحظات في الفحوص المتاحة."
        embed.set_footer(text=f"صفحة {self.page+1} من {self.pages} · لم يتغيّر شيء أثناء الفحص")
        return embed

    async def move(self, it, direction):
        new = Report(*self.context(), issues=self.issues, counts=self.counts, page=self.page+direction)
        await it.response.edit_message(embed=new.embed(), view=new)
        self.stop()

    @discord.ui.button(label="السابق", row=0)
    async def prev(self, it, button):
        await self.move(it, -1)

    @discord.ui.button(label="التالي", row=0)
    async def forward(self, it, button):
        await self.move(it, 1)

    async def pick(self, it):
        issue = dict(self.visible)[int(it.data["values"][0])]
        if not issue.fix:
            return
        if issue.fix == "welcome":
            await it.response.send_message("اختر قناة ترحيب بديلة للمعاينة.",
                                           view=Destination(*self.context(), issue=issue), ephemeral=True)
        else:
            await preview(it, self.context(), issue)


class Destination(Private):
    def __init__(self, *args, issue):
        super().__init__(*args)
        self.issue = issue

    @discord.ui.select(cls=discord.ui.ChannelSelect, channel_types=[discord.ChannelType.text],
                       placeholder="قناة الترحيب الجديدة")
    async def choose(self, it, select):
        await preview(it, self.context(), self.issue, int(it.data["values"][0]))


async def preview(it, context, issue, choice=0):
    await it.response.send_message(f"**{issue.title}**\n{issue.detail}\n\n{change_text(issue, choice)}",
                                   view=Confirm(*context, issue=issue, choice=choice),
                                   ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


class Confirm(Private):
    def __init__(self, *args, issue, choice):
        super().__init__(*args)
        self.issue, self.choice, self.used = issue, choice, False

    @discord.ui.button(label="تأكيد هذا الإصلاح", style=discord.ButtonStyle.danger)
    async def approve(self, it, button):
        if self.used:
            return await it.response.send_message("تم التعامل مع هذه المعاينة.", ephemeral=True)
        self.used = True
        self.stop()
        await it.response.defer(ephemeral=True, thinking=True)
        try:
            result = await self.audit.repair(it.guild, self.uid, it.channel, self.issue, self.choice)
        except Changed as exc:
            result = str(exc)
        except (AccessDenied, InvalidToolPlan, discord.Forbidden, discord.NotFound):
            result = "تعذر الإصلاح. راجع الحماية والصلاحيات ووضع المعاينة ثم أعد الفحص."
        await it.followup.send(result, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @discord.ui.button(label="تراجع")
    async def cancel(self, it, button):
        if self.used:
            return await it.response.send_message("تم التعامل مع هذه المعاينة.", ephemeral=True)
        self.used = True
        self.stop()
        await it.response.edit_message(content="ألغيت المعاينة.", view=None)
