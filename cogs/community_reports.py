"""Private member reports routed through PRIME's existing moderation log channel."""
from __future__ import annotations

import logging
from typing import Any

import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from database import connect, get_guild_settings

logger = logging.getLogger(__name__)


async def ensure_community_reports_schema() -> None:
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_community_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                reporter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                evidence_url TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open', 'resolved', 'dismissed')),
                review_channel_id INTEGER,
                review_message_id INTEGER,
                reviewed_by INTEGER,
                reviewed_at TIMESTAMP,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_prime_community_reports_queue
            ON prime_community_reports(guild_id, status, created_at DESC)
        """)
        await db.commit()


async def create_report(guild_id: int, reporter_id: int, target_id: int,
                        reason: str, evidence_url: str = "") -> dict[str, Any]:
    clean_reason = str(reason or "").strip()
    clean_url = str(evidence_url or "").strip()
    if int(reporter_id) == int(target_id):
        raise ValueError("لا يمكنك الإبلاغ عن نفسك.")
    if not 8 <= len(clean_reason) <= 1500:
        raise ValueError("اكتب سبباً واضحاً بين 8 و1500 حرف.")
    if len(clean_url) > 500 or (clean_url and not clean_url.startswith(("https://", "http://"))):
        raise ValueError("رابط الدليل يجب أن يبدأ بـ https:// أو http://.")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """SELECT COUNT(*) FROM prime_community_reports
                   WHERE guild_id = ? AND reporter_id = ? AND status = 'open'
                     AND created_at >= datetime('now', '-24 hours')""",
                (int(guild_id), int(reporter_id)),
            ) as cursor:
                open_count = int((await cursor.fetchone())[0] or 0)
            if open_count >= 3:
                raise ValueError("وصلت إلى الحد اليومي للبلاغات المفتوحة. انتظر مراجعة الإدارة.")
            cursor = await db.execute(
                """INSERT INTO prime_community_reports
                   (guild_id, reporter_id, target_id, reason, evidence_url)
                   VALUES (?, ?, ?, ?, ?)""",
                (int(guild_id), int(reporter_id), int(target_id), clean_reason, clean_url),
            )
            report_id = int(cursor.lastrowid)
            await cursor.close()
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return await get_report(guild_id, report_id)


async def get_report(guild_id: int, report_id: int) -> dict[str, Any] | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT * FROM prime_community_reports WHERE guild_id = ? AND id = ?",
            (int(guild_id), int(report_id)),
        ) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


async def attach_report_message(guild_id: int, report_id: int, channel_id: int, message_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE prime_community_reports SET review_channel_id = ?, review_message_id = ?
               WHERE guild_id = ? AND id = ? AND status = 'open'""",
            (int(channel_id), int(message_id), int(guild_id), int(report_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def resolve_report(guild_id: int, report_id: int, reviewer_id: int, status: str) -> bool:
    normalized = str(status or "").lower()
    if normalized not in {"resolved", "dismissed"}:
        raise ValueError("حالة البلاغ غير صالحة.")
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE prime_community_reports
               SET status = ?, reviewed_by = ?, reviewed_at = CURRENT_TIMESTAMP
               WHERE guild_id = ? AND id = ? AND status = 'open'""",
            (normalized, int(reviewer_id), int(guild_id), int(report_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def list_open_reports(guild_id: int, limit: int = 20) -> list[dict[str, Any]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT id, reporter_id, target_id, reason, created_at
               FROM prime_community_reports
               WHERE guild_id = ? AND status = 'open'
               ORDER BY created_at DESC, id DESC LIMIT ?""",
            (int(guild_id), max(1, min(int(limit), 50))),
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def get_open_report_views() -> list[dict[str, int]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT guild_id, id FROM prime_community_reports
               WHERE status = 'open' AND review_message_id IS NOT NULL
               ORDER BY id DESC LIMIT 1000"""
        ) as cursor:
            rows = await cursor.fetchall()
    return [{"guild_id": int(row["guild_id"]), "id": int(row["id"])} for row in rows]


class ReportReviewView(discord.ui.View):
    def __init__(self, report_id: int):
        super().__init__(timeout=None)
        self.report_id = int(report_id)
        for status, label, style in (
            ("resolved", "تمت المعالجة", discord.ButtonStyle.success),
            ("dismissed", "إغلاق البلاغ", discord.ButtonStyle.secondary),
        ):
            button = discord.ui.Button(
                label=label, style=style,
                custom_id=f"prime:report:{self.report_id}:{status}",
            )
            async def callback(interaction: discord.Interaction, decision: str = status):
                await self._review(interaction, decision)
            button.callback = callback
            self.add_item(button)

    async def _review(self, interaction: discord.Interaction, decision: str) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("هذا الإجراء متاح داخل السيرفر فقط.", ephemeral=True)
        perms = interaction.user.guild_permissions
        if not (perms.administrator or perms.manage_messages or perms.manage_guild):
            return await interaction.response.send_message("تحتاج صلاحية إدارة الرسائل لمراجعة البلاغ.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        changed = await resolve_report(interaction.guild.id, self.report_id, interaction.user.id, decision)
        if not changed:
            return await interaction.edit_original_response(content="تمت مراجعة البلاغ مسبقاً أو أنه غير موجود.")
        if interaction.message:
            embed = interaction.message.embeds[0] if interaction.message.embeds else discord.Embed()
            embed.color = discord.Color.green() if decision == "resolved" else discord.Color.dark_grey()
            embed.set_footer(text=f"PRIME Reports • {decision} • بواسطة {interaction.user}")
            try:
                await interaction.message.edit(embed=embed, view=None)
            except (discord.Forbidden, discord.HTTPException):
                logger.warning("Could not update report review message %s", self.report_id)
        await interaction.edit_original_response(content="تم تحديث حالة البلاغ.")


class CommunityReports(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="reports_pending", description="عرض البلاغات المفتوحة التي تحتاج مراجعة")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    async def reports_pending(self, interaction: discord.Interaction):
        reports = await list_open_reports(interaction.guild.id, 20)
        if not reports:
            return await interaction.response.send_message("لا توجد بلاغات مفتوحة.", ephemeral=True)
        lines = [
            f"**#{item['id']}** — <@{item['target_id']}> — المبلّغ <@{item['reporter_id']}> — {item['created_at']}"
            for item in reports
        ]
        await interaction.response.send_message(
            "البلاغات المفتوحة\n" + "\n".join(lines) +
            "\nاستخدم /report_view لعرض بلاغ محفوظ وإعادة إظهار أزرار المراجعة.",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="report_view", description="استعادة عرض بلاغ محفوظ ومراجعته")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    async def report_view(self, interaction: discord.Interaction, report_id: int):
        report = await get_report(interaction.guild.id, report_id)
        if not report:
            return await interaction.response.send_message("لم يتم العثور على البلاغ.", ephemeral=True)
        embed = discord.Embed(
            title=f"بلاغ عضو • #{report['id']}",
            description=str(report["reason"])[:4096],
            color=discord.Color.orange() if report["status"] == "open" else discord.Color.dark_grey(),
        )
        embed.add_field(name="المبلّغ", value=f"<@{report['reporter_id']}>", inline=True)
        embed.add_field(name="العضو المبلّغ عنه", value=f"<@{report['target_id']}>", inline=True)
        if report.get("evidence_url"):
            embed.add_field(name="الدليل", value=report["evidence_url"][:1024], inline=False)
        view = ReportReviewView(report_id) if report["status"] == "open" else None
        await interaction.response.send_message(
            embed=embed, view=view, ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="report_member", description="إرسال بلاغ خاص إلى فريق الإدارة")
    @app_commands.guild_only()
    async def report_member(self, interaction: discord.Interaction, member: discord.Member,
                            reason: str, evidence_url: str = ""):
        if member.bot:
            return await interaction.response.send_message("لا يمكن الإبلاغ عن حساب بوت.", ephemeral=True)
        settings = await get_guild_settings(interaction.guild.id)
        channel_id = int(settings["settings"].get("log_channel_id") or 0)
        channel = interaction.guild.get_channel(channel_id) if channel_id else None
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message(
                "قناة سجل الإدارة غير مضبوطة. أبلغ الإدارة لتهيئة قناة البلاغات أولاً.",
                ephemeral=True,
            )
        if (
            channel.permissions_for(interaction.guild.default_role).view_channel
            or channel.permissions_for(member).view_channel
        ):
            return await interaction.response.send_message(
                "قناة سجل الإدارة ظاهرة للأعضاء أو للعضو المبلّغ عنه؛ تم إيقاف إرسال البلاغ لحماية الخصوصية.",
                ephemeral=True,
            )
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            report = await create_report(
                interaction.guild.id, interaction.user.id, member.id, reason, evidence_url,
            )
            embed = discord.Embed(
                title=f"بلاغ عضو جديد • #{report['id']}",
                description=str(report["reason"])[:4096],
                color=discord.Color.orange(),
                timestamp=discord.utils.utcnow(),
            )
            embed.add_field(name="المبلّغ", value=interaction.user.mention, inline=True)
            embed.add_field(name="العضو المبلّغ عنه", value=member.mention, inline=True)
            if report["evidence_url"]:
                embed.add_field(name="الدليل", value=report["evidence_url"][:1024], inline=False)
            embed.set_footer(text=f"PRIME Reports • Open • ID {report['id']}")
            message = await channel.send(
                embed=embed, view=ReportReviewView(report["id"]),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            if not await attach_report_message(interaction.guild.id, report["id"], channel.id, message.id):
                await message.edit(view=None)
                raise RuntimeError("report message could not be attached")
            await interaction.edit_original_response(
                content=f"تم استلام بلاغك برقم #{report['id']}. لا يمكن للأعضاء الآخرين رؤية البلاغ."
            )
        except ValueError as error:
            await interaction.edit_original_response(content=str(error))
        except Exception:
            logger.exception("Member report delivery failed in guild %s", interaction.guild.id)
            await interaction.edit_original_response(
                content="تعذر تسليم البلاغ إلى الإدارة. إذا استمر الخطأ تواصل مع المشرفين عبر التذاكر."
            )


async def setup(bot: commands.Bot) -> None:
    await ensure_community_reports_schema()
    for item in await get_open_report_views():
        try:
            bot.add_view(ReportReviewView(item["id"]))
        except (TypeError, ValueError):
            logger.warning("Skipped invalid persisted report view: %s", item)
    await bot.add_cog(CommunityReports(bot))
