"""Optional community extension. Uses no additional global slash command."""

import logging
import time
from collections import defaultdict, deque
from datetime import datetime
import discord
from discord.ext import commands, tasks
from .store import install, transaction
from .automation import ADEN, DEFAULT, match, reserve
from .insights import bulletin
from .discord_ui import NONE, Panel, config, tournament
from command_policy_service import ensure_command_policy, CommandPolicyDenied
from database import get_analytics_summary

log = logging.getLogger(__name__)


class CommunityOS(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.joins = defaultdict(lambda: deque(maxlen=100))
        self.cooldown = commands.CooldownMapping.from_cooldown(
            2, 10, commands.BucketType.member
        )

    async def cog_load(self):
        await install()
        self.scheduler.start()

    def cog_unload(self):
        self.scheduler.cancel()

    async def prompt(self, message, prompt):
        cfg = await config(message.guild.id)
        if not cfg["enabled"]:
            return ""
        initial = ""
        text = next((r["text"] for r in cfg["responses"] if r["name"] == prompt), None)
        if prompt in ("وش فاتني", "وش فاتني اليوم", "نشرة السيرفر"):
            async with transaction(message.guild.id) as s:
                text = await bulletin(s)
        elif prompt.startswith("ليش ما اقدر استخدم "):
            cmd = prompt.split()[-1].lstrip("/")
            try:
                await ensure_command_policy(
                    message.guild.id, cmd, message.author, message.channel.id
                )
                text = "سياسة القناة والرتب تسمح به. راجع صلاحيات الأمر وحالة الخدمة."
            except CommandPolicyDenied as e:
                text = {
                    "command_disabled": "الأمر متوقف",
                    "command_role_restricted": "رتبتك غير مشمولة",
                    "command_channel_restricted": "الأمر مخصص لقنوات أخرى",
                }.get(str(e), "الوصول مقيد")
        elif prompt.startswith(("جهز نموذج ", "افتح بطولة ")):
            if message.author.guild_permissions.administrator:
                initial = prompt.split(" ", 1)[1][:100]
                text = (
                    "سأجهز مسودة بخمسة أسئلة للمراجعة"
                    if initial.startswith("نموذج")
                    else "سأفتح بطولة من 16 مقعداً وأنشر التسجيل في القناة المحددة"
                ) + " بعد إرسال النموذج."
                if initial.startswith("بطولة") and any(
                    word in prompt
                    for word in ("الساعة", "جائزة", "جائزه", "بكرة", "غدا")
                ):
                    from .plans import parse_plan

                    try:
                        initial = parse_plan(prompt)
                    except ValueError:
                        initial = None
                    if initial and cfg["channel"] and not cfg["dual"]:
                        _, epoch, prize, title = initial.split(" ", 3)
                        text = f"تأكيد جدولة {title} • <t:{epoch}:F> • 16 مقعداً في <#{cfg['channel']}> • {prize} نقطة للفائز. افتح الخدمة وأرسل للتأكيد."
                    else:
                        initial = ""
                        text = "راجع قناة النشر والموافقة الثنائية واكتب مثلاً «افتح بطولة إكس أو بكرة الساعة 21 وخلي الجائزة 500 نقطة»."
        if text:
            import prime_ai_runtime, prime_ai_control, prime_ai_service

            policy = (await prime_ai_control.get_control_settings(message.guild.id))[
                "config"
            ]
            settings = await prime_ai_service.get_settings(message.guild.id)
            natural = policy.get("natural_commands", {})
            if (
                not settings["enabled"]
                or not natural.get("local_enabled", True)
                or not natural.get("enabled", True)
                or not prime_ai_runtime.talk_channel_allows(policy, message.channel.id)
                or not prime_ai_runtime.access_allowed(
                    policy, message.author, message.channel
                )[0]
                or (
                    settings["allowed_channel_ids"]
                    and str(message.channel.id) not in settings["allowed_channel_ids"]
                )
            ):
                return True
            await message.reply(
                f"{cfg['greeting']} · {text}"[:1900],
                mention_author=False,
                allowed_mentions=NONE,
                view=Panel(initial, message.author.id) if initial else None,
            )
            return True
        return cfg["aliases"]

    @commands.Cog.listener()
    async def on_message(self, message):
        if (
            not message.guild
            or message.author.bot
            or message.webhook_id
            or message.content.strip() not in {".إيجوس", ".ايجوس", ".برايم"}
        ):
            return
        if self.cooldown.update_rate_limit(message):
            return
        try:
            await ensure_command_policy(
                message.guild.id, "community", message.author, message.channel.id
            )
        except CommandPolicyDenied:
            return
        cfg = await config(message.guild.id)
        if cfg["enabled"]:
            await message.reply(
                embed=discord.Embed(
                    title="AIGES  /  المجتمع",
                    color=0x72DAC0,
                    description=f"{cfg['greeting']} • اكتشف هويتك وموسمك وخدماتك\nابدأ بالدليل واختر عمليتك.",
                ),
                view=Panel(),
                mention_author=False,
                allowed_mentions=NONE,
            )

    async def fire(self, g, cfg, event, scope, value=1, user=None):
        if not cfg["enabled"]:
            return
        roles = [str(r.id) for r in user.roles] if user else []
        for index, r in match(cfg, event, value, roles):
            action = r["action"]
            private = event in ("raid", "sla") or action == "advice"
            channel = g.get_channel(int(cfg["staff" if private else "channel"] or 0))
            if action != "points" and (
                not channel
                or (private and channel.permissions_for(g.default_role).view_channel)
            ):
                continue
            key = await reserve(g.id, cfg, index, event, scope, user.id if user else 0)
            if key is None:
                continue
            status = "تم"
            try:
                text = (
                    r["text"]
                    .replace("{member}", user.mention if user else "")
                    .replace("{value}", str(value))
                )
                if action == "tournament":
                    await tournament(channel, text[:70], r["amount"], g.me.id)
                elif action != "points":
                    if action == "digest":
                        async with transaction(g.id) as s:
                            text += "\n" + await bulletin(s)
                    if action == "advice":
                        summary = await get_analytics_summary(g.id)
                        trend = summary["activity_trend_pct"]
                        text += f"\nالتغير الأسبوعي {trend}% · العودة {summary['retention_pct']}%\n"
                        text += (
                            "جرّب بطولة وقارن النشاط بعد أسبوع"
                            if trend < 0
                            else "جرّب تحدي فرق للأعضاء الجدد"
                        )
                    await channel.send(
                        embed=discord.Embed(
                            title="AIGES  /  " + g.name,
                            description=text[:3800],
                            color=0x72DAC0,
                        ),
                        view=Panel() if event == "join" else None,
                        allowed_mentions=NONE,
                    )
            except Exception:
                log.exception("Community delivery failed %s", key)
                status = "تعذر التأكيد"
            async with transaction(g.id, True) as s:
                await s.put("delivery", key, status)

    @commands.Cog.listener()
    async def on_member_remove(self, user):
        from .member import member

        async with transaction(user.guild.id, True) as s:
            for kind in (
                "public",
                "queue",
                "pair",
                "shift",
                "bio",
                "interest",
                "title",
            ):
                await s.drop(kind, user.id)
            if await s.get("team", user.id):
                await member(s, user.id, "غادر", "", DEFAULT)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.bot:
            return
        g = member.guild
        cfg = await config(g.id)
        if not cfg["enabled"]:
            return
        now = int(time.time())
        joins = self.joins[g.id]
        joins.append(now)
        while joins and joins[0] < now - 60:
            joins.popleft()
        await self.fire(g, cfg, "raid", now // 600, len(joins))
        if len(joins) <= 5:
            await self.fire(g, cfg, "join", f"{member.id}:{now//86400}", user=member)

    @commands.Cog.listener()
    async def on_lona_text_level_up(self, event):
        await self.fire(
            event.guild,
            await config(event.guild.id),
            "text",
            f"{event.member.id}:{event.new_level}",
            event.new_level,
            event.member,
        )

    @commands.Cog.listener()
    async def on_lona_voice_level_up(self, event):
        await self.fire(
            event.guild,
            await config(event.guild.id),
            "voice",
            f"{event.member.id}:{event.new_level}",
            event.new_level,
            event.member,
        )

    async def tick(self, g):
        async with transaction(g.id) as s:
            cfg = await s.get("config", 0, DEFAULT)
            rooms = await s.items("room", 500)
            total = await s.get("fund", cfg["project"], 0)
        for cid, expires in rooms.items():
            if expires <= time.time():
                channel = g.get_channel(int(cid))
                if isinstance(channel, discord.VoiceChannel) and not channel.members:
                    await channel.delete(reason="انتهاء المقابلة")
                elif channel:
                    continue
                async with transaction(g.id, True) as s:
                    await s.drop("room", cid)
        if not cfg["enabled"]:
            return
        from .plans import due, pay_prizes

        await due(g)
        from .teams import award_week

        now = datetime.now(ADEN)
        async with transaction(g.id, True) as s:
            day = now.date().isoformat()
            if await s.get("supply", day) is None:
                row = await s.rows(
                    "SELECT coalesce(sum(balance+bank),0) total FROM users WHERE guild_id=?",
                    g.id,
                )
                await s.put("supply", day, row[0]["total"])
            await award_week(s)
            await pay_prizes(s)
            await s.db.execute(
                """DELETE FROM prime_community_state WHERE guild_id=? AND kind='booking'
                AND cast(payload AS INTEGER)<?""",
                (g.id, int(time.time())),
            )
            await s.db.execute(
                """DELETE FROM prime_community_state WHERE guild_id=?
                AND ((kind IN ('pair','queue','bulk') AND stamp<?) OR
                (kind IN ('vote','cheer','delivery') AND stamp<?))""",
                (
                    g.id,
                    time.time_ns() - 3600 * 10**9,
                    time.time_ns() - 30 * 86400 * 10**9,
                ),
            )
        for event in ("daily", "weekly"):
            await self.fire(g, cfg, event, now.date().isoformat())
        if cfg["project"] and total >= cfg["goal"]:
            await self.fire(g, cfg, "project", cfg["project"], total)
        if any(r["event"] == "sla" for r in cfg["rules"]):
            from prime_admin_center import _ticket_sla_watch

            overdue = await _ticket_sla_watch(g.id)
            await self.fire(
                g, cfg, "sla", int(time.time()) // 3600, overdue["overdue_count"]
            )

    @tasks.loop(minutes=5)
    async def scheduler(self):
        for guild in self.bot.guilds:
            try:
                await self.tick(guild)
            except Exception:
                log.exception("Community scheduler guild %s", guild.id)

    @scheduler.before_loop
    async def ready(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(CommunityOS(bot))
