"""Opt-in operational reports with durable delivery throttling."""
import logging
import time
import discord
from discord.ext import commands, tasks
import aiosqlite
from database import connect, get_ticket_overview_metrics

logger = logging.getLogger(__name__)

async def ensure_schema():
    async with connect(aiosqlite.Row) as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS prime_operations_config (
            guild_id INTEGER PRIMARY KEY, channel_id INTEGER NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0, sla_minutes INTEGER NOT NULL DEFAULT 60,
            alert_minutes INTEGER NOT NULL DEFAULT 60, report_hours INTEGER NOT NULL DEFAULT 24,
            last_alert INTEGER NOT NULL DEFAULT 0, last_report INTEGER NOT NULL DEFAULT 0
        )""")
        await db.commit()

async def get_config(guild_id):
    await ensure_schema()
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT * FROM prime_operations_config WHERE guild_id=?", (guild_id,)) as cur:
            row = await cur.fetchone()
    return dict(row) if row else dict(guild_id=guild_id, channel_id=0, enabled=0, sla_minutes=60, alert_minutes=60, report_hours=24, last_alert=0, last_report=0)

async def save_config(guild_id, channel_id, enabled, sla_minutes, alert_minutes, report_hours):
    await ensure_schema()
    async with connect(aiosqlite.Row) as db:
        await db.execute("""INSERT INTO prime_operations_config
            (guild_id,channel_id,enabled,sla_minutes,alert_minutes,report_hours)
            VALUES (?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET
            channel_id=excluded.channel_id, enabled=excluded.enabled,
            sla_minutes=excluded.sla_minutes, alert_minutes=excluded.alert_minutes,
            report_hours=excluded.report_hours""",
            (guild_id,channel_id,int(enabled),sla_minutes,alert_minutes,report_hours))
        await db.commit()

async def claim(config, kind, interval):
    column = {"alert": "last_alert", "report": "last_report"}[kind]
    now = int(time.time())
    async with connect(aiosqlite.Row) as db:
        cur = await db.execute(f"""UPDATE prime_operations_config SET {column}=?
            WHERE guild_id=? AND enabled=1 AND channel_id=? AND {column}<=?
            AND sla_minutes=? AND alert_minutes=? AND report_hours=?""",
            (now,config["guild_id"],config["channel_id"],now-interval,
             config["sla_minutes"],config["alert_minutes"],config["report_hours"]))
        await db.commit()
        return cur.rowcount == 1

class OperationsAutomation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await ensure_schema()
        self.deliver.start()

    def cog_unload(self):
        self.deliver.cancel()

    @tasks.loop(minutes=5)
    async def deliver(self):
        from prime_admin_center import _ticket_sla_watch
        from community_applications_store import get_application_statistics
        for guild in self.bot.guilds:
            try:
                config = await get_config(guild.id)
                if not config["enabled"]:
                    continue
                channel = guild.get_channel(config["channel_id"])
                if not isinstance(channel, discord.TextChannel) or guild.me is None:
                    continue
                perms = channel.permissions_for(guild.me)
                if not (perms.view_channel and perms.send_messages) or channel.permissions_for(guild.default_role).view_channel:
                    continue
                now = int(time.time())
                alert_interval = config["alert_minutes"] * 60
                report_interval = config["report_hours"] * 3600
                alert_due = now-config["last_alert"] >= alert_interval
                report_due = now-config["last_report"] >= report_interval
                if not (alert_due or report_due):
                    continue
                sla = await _ticket_sla_watch(guild.id, config["sla_minutes"])
                if alert_due and sla["overdue_count"] and await claim(config,"alert",alert_interval):
                    await channel.send(f'PRIME | تنبيه: {sla["overdue_count"]} تذكرة تجاوزت مهلة أول رد ({config["sla_minutes"]} دقيقة).', allowed_mentions=discord.AllowedMentions.none())
                if report_due:
                    tickets = await get_ticket_overview_metrics(guild.id)
                    apps = await get_application_statistics(guild.id)
                    if await claim(config,"report",report_interval):
                        await channel.send(f'**PRIME | التقرير التشغيلي**\nالتذاكر المفتوحة: {tickets.get("active_tickets",0)}\nالتذاكر المتأخرة: {sla["overdue_count"]}\nطلبات تنتظر المراجعة: {int(apps.get("pending",0) or 0)+int(apps.get("reviewing",0) or 0)}', allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                logger.exception("Operations delivery failed for guild %s", guild.id)

    @deliver.before_loop
    async def before_deliver(self):
        await self.bot.wait_until_ready()

async def setup(bot):
    await bot.add_cog(OperationsAutomation(bot))
