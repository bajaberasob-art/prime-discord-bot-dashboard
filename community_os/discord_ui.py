"""Member requests stay inside Discord interactions. No direct messages."""

import os
import time
import logging
import discord

from .automation import DEFAULT
from .store import transaction, require, number, clean
from .member import member
from .insights import bulletin, shift, world
from command_policy_service import ensure_command_policy, CommandPolicyDenied

log = logging.getLogger(__name__)
NONE = discord.AllowedMentions.none()
HELP = """اكتب العملية في النافذة، مع القيم مفصولة بمسافة.
**البداية** · رحلتي / اهتمام شطرنج / نبذة أحب المنافسة / هويتي / لقب المستكشف / انسني
**الخصوصية** · نشر أوافق / إخفاء / خصوصية نبذة فريق مستوى إحصاءات لقب (اكتب فقط ما تريد حجبه)
النشر يعرض رقمك ونبذتك ولقبك وفريقك ومستواك وإحصاءات الشهر للعامة.
**اللعب** · رفيق xo / نتيجة / منافس / إعادة رقم / شجع رقم لاعب / توقع رقم لاعب / جمهور رقم
**الفرق** · كلان اسم / انضم اسم / غادر / الحرب / العالم / فريقي / نائب معرف / شعار رمز / خزينة مبلغ (مساهمة نهائية)
**الموسم** · ملخص / استلام مستوى / لغز / لغز إجابة / النشرة
**المتجر** · مقتنياتي / السوق / بيع رقم سعر / شراء رقم سعر / هدية رقم معرف
ضع سعر البيع صفر لإلغاء العرض. الإصدار والمساهمة تخصمان من محفظتك.
**الخدمات** · طلباتي / مواعيدي / حضور / انصراف / إجازة أيام
**المقابلات** · عرض رقم_طلب موعد1 موعد2 / حجز رقم_طلب رقم_الخيار / تقييم رقم_طلب درجة_من_5 ملاحظة
**الإدارة** · مقابلة رقم_طلب 2026-12-30T21:00 / نموذج اسم / بطولة اسم"""


async def config(gid):
    async with transaction(gid) as s:
        return await s.get("config", 0, DEFAULT)


async def check(i):
    require(
        i.guild
        and isinstance(i.user, discord.Member)
        and i.channel.permissions_for(i.user).view_channel
    )
    await ensure_command_policy(i.guild.id, "community", i.user, i.channel_id)
    cfg = await config(i.guild.id)
    require(cfg["enabled"], "القسم متوقف")
    return cfg


async def service(i, op, arg, cfg):
    import community_applications_store as apps

    gid, uid = i.guild.id, i.user.id
    if op == "جدولة":
        from .plans import schedule

        return await schedule(i, cfg, arg)
    if op in ("طلباتي", "مواعيدي"):
        rows = await apps.list_community_applications(gid, "all", 10, user_id=uid)
        lines = []
        for r in rows:
            if op == "طلباتي":
                lines.append(
                    f"#{r['id']} · {r['form_name']} · {r['status']} · {r['appeal_status'] or '—'}"
                )
            else:
                async with transaction(gid) as s:
                    offer = await s.get("offer", r["id"])
                if offer:
                    for index, when in enumerate(offer["slots"], 1):
                        lines.append(f"{when} • حجز {r['id']} {index}")
                for slot in await apps.list_application_interviews(gid, r["id"]):
                    lines.append(
                        f"#{r['id']} · {slot['scheduled_at']} · {slot['location']}"
                    )
        return "\n".join(lines) or "لا توجد نتائج"
    if op in ("حضور", "انصراف", "إجازة"):
        require(
            i.user.guild_permissions.manage_messages
            or i.user.guild_permissions.manage_guild,
            "للفريق الإداري",
        )
        async with transaction(gid, True) as s:
            return await shift(s, uid, op, arg)
    if op in ("مقابلة", "عرض", "حجز", "تقييم"):
        from .interviews import interview

        return await interview(i, op, arg)
    if op in ("نموذج", "بطولة"):
        require(
            i.user.guild_permissions.administrator and not cfg["dual"],
            "استخدم لوحة الإدارة عند تفعيل الموافقة الثنائية",
        )
        title = clean(arg, 60)
        require(len(title) >= 3)
        channel = i.guild.get_channel(
            int(cfg["staff" if op == "نموذج" else "channel"] or 0)
        )
        require(
            channel and channel.permissions_for(i.user).view_channel,
            "حدد القناة من إعدادات المجتمع",
        )
        if op == "نموذج":
            require(not channel.permissions_for(i.guild.default_role).view_channel)
            questions = [
                "كيف تحب نناديك؟",
                "ما خبرتك؟",
                "ما أوقات تواجدك؟",
                "كيف تعالج خلافاً؟",
                "لماذا ترغب بالانضمام؟",
            ]
            row = await apps.create_application_form(
                gid,
                title,
                "تقديم الإدارة",
                channel.id,
                None,
                24,
                [{"label": x} for x in questions],
                uid,
                enabled=False,
            )
            return (
                f"جهزت مسودة #{row['id']} بخمسة أسئلة. راجعها وفعّلها من مركز الخدمات."
            )
        await ensure_command_policy(gid, "tournament_open", i.user, channel.id)
        await tournament(channel, title, 16, uid)
        return f"فُتح التسجيل في {channel.mention}"
    async with transaction(gid, True) as s:
        cfg = await s.get("config", 0, DEFAULT)
        require(cfg["enabled"])
        if op == "رحلتي":
            from .insights import journey

            return await journey(s, i.guild, i.user)
        if op == "النشرة":
            return await bulletin(s)
        if op == "العالم":
            require(cfg["world"], "السيرفر غير مشارك")
            return (
                "\n".join(f"{r['server']} · {r['wins']}" for r in await world(s))
                or "لم تبدأ المنافسة"
            )
        if op == "هدية":
            _, _, target = arg.partition(" ")
            recipient = i.guild.get_member(number(target, 2**63 - 1))
            require(recipient and not recipient.bot, "اختر عضواً من السيرفر")
        if op in ("شجع", "توقع", "جمهور"):
            game = await s.rows(
                "SELECT channel_id FROM prime_game_sessions WHERE guild_id=? AND id=?",
                gid,
                number(arg.partition(" ")[0]),
            )
            require(
                game and game[0]["channel_id"] == i.channel_id, "استخدم قناة المباراة"
            )
        if op == "إصدار":
            require(arg == str(cfg["price"]), "تأكد من سعر الإصدار")
        result = await member(s, uid, op, arg, cfg)
        if op == "نشر":
            return (
                os.getenv("DASHBOARD_URL", "https://prime-panel.discloud.app").rstrip(
                    "/"
                )
                + result
            )
        return result


async def tournament(channel, title, capacity, actor, prize=0):
    import database
    from cogs.tournaments import TournamentEntryView

    tid = await database.create_tournament(
        channel.guild.id, channel.id, title, capacity, actor
    )
    try:
        if prize:
            async with transaction(channel.guild.id, True) as store:
                await store.put("prize", tid, prize)
        msg = await channel.send(
            embed=discord.Embed(
                title=title,
                description=f"المقاعد المتاحة • {capacity}"
                + (f"\nالجائزة • {prize} نقطة" if prize else ""),
                color=0x71DCC4,
            ),
            view=TournamentEntryView(tid, title, capacity),
            allowed_mentions=NONE,
        )
    except Exception:
        await database.cancel_tournament(tid)
        if prize:
            async with transaction(channel.guild.id, True) as store:
                await store.drop("prize", tid)
        raise
    await database.set_tournament_message(tid, msg.id)


async def visual(i, op, text):
    if op not in ("ملخص", "هدية", "النشرة") or not i.app_permissions.attach_files:
        return {}
    from prime_p1_presentation import render_card
    import asyncio

    try:
        image = await asyncio.wait_for(
            asyncio.to_thread(
                render_card,
                text.replace("**", ""),
                "PRIME • " + op,
                "#71DCC4",
                theme="forest",
            ),
            timeout=3,
        )
        return {"file": discord.File(image, filename="prime.png")}
    except Exception:
        log.debug("Community image unavailable", exc_info=True)
        return {}


class Request(discord.ui.Modal, title="PRIME • مركز المجتمع"):
    command = discord.ui.TextInput(
        label="العملية والتفاصيل", max_length=160, placeholder="مثال • اهتمام شطرنج"
    )

    def __init__(self, initial=""):
        super().__init__(timeout=180)
        self.command.default = initial

    async def on_submit(self, i):
        await i.response.defer(ephemeral=True, thinking=True)
        media = {}
        try:
            cfg = await check(i)
            op, _, arg = self.command.value.strip().partition(" ")
            if op == "إعادة":
                from .replay import open_replay

                return await open_replay(i, arg.strip())
            text = await service(i, op, arg.strip(), cfg)
            media = await visual(i, op, text)
        except (ValueError, CommandPolicyDenied) as exc:
            text = str(exc)
        except Exception:
            log.exception("Community request failed")
            text = "تعذّر تأكيد النتيجة. راجع الحالة قبل التكرار."
        await i.followup.send(
            embed=discord.Embed(
                title="PRIME  /  المجتمع", description=text[:3900], color=0x72DAC0
            ),
            ephemeral=True,
            allowed_mentions=NONE,
            **media,
        )


class Panel(discord.ui.View):
    def __init__(self, initial="", owner=None):
        self.owner = owner
        super().__init__(timeout=300)
        self.initial = initial

    @discord.ui.select(
        placeholder="خيارات سريعة",
        options=[
            discord.SelectOption(label=label, value=value)
            for label, value in [
                ("رحلتي وهدية البداية", "رحلتي"),
                ("اختر اهتمامك", "اهتمام "),
                ("هويتي وموسمي", "هويتي"),
                ("ملخص الشهر", "ملخص"),
                ("البحث عن لاعب", "رفيق xo"),
                ("فريقي", "فريقي"),
                ("سوق المقتنيات", "السوق"),
                ("إدارة مقتنياتي وإهداؤها", "مقتنياتي"),
                ("متابعة الطلبات", "طلباتي"),
                ("المواعيد", "مواعيدي"),
                ("اللغز السري", "لغز"),
                ("نشرة برايم", "النشرة"),
            ]
        ],
    )
    async def quick(self, i, select):
        value = select.values[0]
        if value.startswith(("رفيق", "اهتمام")):
            return await i.response.send_modal(Request(value))
        await i.response.defer(ephemeral=True, thinking=True)
        try:
            cfg = await check(i)
            from .choices import browse, rewards

            if value in ("السوق", "مقتنياتي"):
                return await browse(i, value == "السوق")
            if value == "طلباتي":
                from request_navigation import RequestPicker
                from community_applications_store import list_community_applications

                rows = await list_community_applications(
                    i.guild.id, "all", 10, user_id=i.user.id
                )
                options = (
                    {"view": RequestPicker(i.user.id, i.guild.id, rows)} if rows else {}
                )
                return await i.followup.send(
                    "اختر طلبًا لمتابعته" if rows else "لا توجد طلبات",
                    ephemeral=True,
                    **options,
                )
            text = await service(i, value, "", cfg)
            media = await visual(i, value, text)
            if value == "هويتي":
                media.update(await rewards(i, cfg))
        except (CommandPolicyDenied, ValueError) as exc:
            media = {}
            text = str(exc)
        await i.followup.send(
            embed=discord.Embed(
                title="PRIME • " + value, description=text[:3900], color=0x72DAC0
            ),
            ephemeral=True,
            allowed_mentions=NONE,
            **media,
        )

    @discord.ui.button(label="فتح الخدمة", style=discord.ButtonStyle.success)
    async def open(self, i, button):
        if self.owner and i.user.id != self.owner:
            return await i.response.send_message(
                "التأكيد لصاحب الطلب فقط", ephemeral=True
            )
        await i.response.send_modal(Request(self.initial))

    @discord.ui.button(label="الدليل والأسعار", style=discord.ButtonStyle.secondary)
    async def guide(self, i, button):
        try:
            cfg = await check(i)
            text = (
                HELP
                + f"\n**{cfg['edition'] or 'لا يوجد إصدار'}** · إصدار {cfg['price']}"
                + f"\nهدف المشروع {cfg['goal']} · مثال للمساهمة «مشروع 10»"
                + "\nللتصفح اكتب السوق 2 أو مقتنياتي 2"
            )
        except (ValueError, CommandPolicyDenied):
            text = "القسم غير متاح"
        await i.response.send_message(text, ephemeral=True, allowed_mentions=NONE)
