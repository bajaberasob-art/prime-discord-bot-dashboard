"""PRIME community events with persistent RSVP buttons and capacity-aware waitlists."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, NamedTuple

import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands

from database import connect

logger = logging.getLogger(__name__)


async def ensure_community_events_schema() -> None:
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_community_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                channel_id INTEGER,
                message_id INTEGER,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                starts_at TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                capacity INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK(status IN ('scheduled', 'cancelled', 'completed')),
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_prime_community_events_upcoming
            ON prime_community_events(guild_id, status, starts_at)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_community_event_rsvps (
                guild_id INTEGER NOT NULL,
                event_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'going'
                    CHECK(status IN ('going', 'waitlist', 'cancelled')),
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id, event_id, user_id),
                FOREIGN KEY(event_id) REFERENCES prime_community_events(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_event_reward_payouts (
                event_id INTEGER PRIMARY KEY,
                guild_id INTEGER NOT NULL,
                amount INTEGER NOT NULL CHECK(amount > 0),
                paid_by INTEGER NOT NULL,
                recipient_count INTEGER NOT NULL,
                paid_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(event_id) REFERENCES prime_community_events(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""CREATE TABLE IF NOT EXISTS prime_event_items (
            event_id INTEGER PRIMARY KEY REFERENCES prime_community_events(id) ON DELETE CASCADE,
            guild_id INTEGER NOT NULL, item_id INTEGER NOT NULL, item_name TEXT NOT NULL,
            winner INTEGER, paid_by INTEGER, paid_at TIMESTAMP)""")
        await db.commit()


async def prize_item(db, item_id):
    async with db.execute("""SELECT name,currency FROM profile_store_items
        WHERE item_id=? AND is_active=1 AND deleted_at IS NULL
        AND (stock_remaining IS NULL OR stock_remaining > 0)
        AND EXISTS(SELECT 1 FROM profile_store_settings WHERE settings_id=1 AND enabled=1)""",
        (item_id,)) as cursor:
        row = await cursor.fetchone()
    if not row:
        raise ValueError("المنتج غير متاح في المتجر.")
    return tuple(row)


async def event_prize(db, guild_id, event_id, winner):
    async with db.execute("""SELECT p.item_id,e.starts_at,p.item_name FROM prime_event_items p
        JOIN prime_community_events e ON e.id=p.event_id AND e.guild_id=p.guild_id
        JOIN prime_community_event_rsvps r ON r.guild_id=e.guild_id AND r.event_id=e.id
        WHERE e.guild_id=? AND e.id=? AND e.status='scheduled' AND e.message_id IS NOT NULL
        AND p.winner IS NULL AND r.user_id=? AND r.status='going'""",
        (guild_id, event_id, winner)) as cursor:
        row = await cursor.fetchone()
    if not row or datetime.fromisoformat(row[1]) > datetime.now(timezone.utc):
        raise ValueError("تأكد من موعد الفعالية وتسجيل الفائز وعدم صرف الجائزة سابقًا.")
    name, currency = await prize_item(db, row[0])
    if name != row[2]:
        raise ValueError("تغيّر اسم المنتج المرتبط بالفعالية.")
    return row[0], name, currency


async def award_item(guild_id, event_id, winner, actor_id, expected):
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            actual = await event_prize(db, guild_id, event_id, winner)
            if actual != expected:
                raise ValueError("تغيّرت الجائزة.")
            item_id, _, currency = actual
            from profile_store_db import consume_catalog_unit
            if not await consume_catalog_unit(db, item_id):
                raise ValueError("نفد مخزون الجائزة.")
            async with db.execute("""INSERT INTO user_profile_inventory
                (guild_id,user_id,item_id,currency,acquisition_source) VALUES(?,?,?,?,'event')
                ON CONFLICT(guild_id,user_id,item_id) DO NOTHING""",
                (guild_id, winner, item_id, currency)) as cursor:
                if cursor.rowcount != 1:
                    raise ValueError("الفائز يمتلك المنتج بالفعل.")
            await db.execute("UPDATE prime_event_items SET winner=?,paid_by=?,paid_at=CURRENT_TIMESTAMP WHERE event_id=? AND guild_id=?",
                             (winner, actor_id, event_id, guild_id))
            await db.execute("UPDATE prime_community_events SET status='completed' WHERE id=? AND guild_id=?",
                             (event_id, guild_id))
            await db.commit()
        except BaseException:
            await db.rollback()
            raise


async def create_event(guild_id: int, title: str, description: str, starts_at: str,
                       location: str, capacity: int, created_by: int, *, prize=None) -> dict[str, Any]:
    title = str(title or "").strip()
    description = str(description or "").strip()
    location = str(location or "").strip()
    if not 3 <= len(title) <= 100:
        raise ValueError("اسم الفعالية يجب أن يكون بين 3 و100 حرف.")
    if len(description) > 2000 or len(location) > 200:
        raise ValueError("تفاصيل الفعالية تتجاوز الحد المسموح.")
    if not 0 <= int(capacity) <= 10000:
        raise ValueError("السعة يجب أن تكون بين 0 و10000؛ استخدم 0 لغير محدود.")
    try:
        moment = datetime.fromisoformat(str(starts_at).strip().replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("اكتب الموعد بصيغة ISO مثل 2026-12-20T18:00:00+03:00.") from None
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("يجب أن يحتوي الموعد على المنطقة الزمنية أو فرق التوقيت.")
    async with connect() as db:
        cursor = await db.execute(
            """INSERT INTO prime_community_events
               (guild_id, title, description, starts_at, location, capacity, created_by)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (int(guild_id), title, description, moment.isoformat(), location,
             int(capacity), int(created_by)),
        )
        event_id = int(cursor.lastrowid)
        await cursor.close()
        if prize is not None:
            item_id, name = prize
            if moment <= datetime.now(timezone.utc) or (await prize_item(db, item_id))[0] != name:
                await db.rollback()
                raise ValueError("راجع الموعد والمنتج.")
            await db.execute("INSERT INTO prime_event_items(event_id,guild_id,item_id,item_name) VALUES(?,?,?,?)",
                             (event_id, guild_id, item_id, name))
        await db.commit()
    return await get_event(guild_id, event_id)


async def get_event(guild_id: int, event_id: int) -> dict[str, Any] | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT * FROM prime_community_events WHERE guild_id = ? AND id = ?",
            (int(guild_id), int(event_id)),
        ) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


async def list_events(guild_id: int, limit: int = 15) -> list[dict[str, Any]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT e.*,
                      SUM(CASE WHEN r.status = 'going' THEN 1 ELSE 0 END) AS attendees,
                      SUM(CASE WHEN r.status = 'waitlist' THEN 1 ELSE 0 END) AS waitlisted
               FROM prime_community_events e
               LEFT JOIN prime_community_event_rsvps r
                 ON r.guild_id = e.guild_id AND r.event_id = e.id
               WHERE e.guild_id = ? AND e.status = 'scheduled'
                 AND datetime(e.starts_at) >= datetime('now')
               GROUP BY e.id ORDER BY datetime(e.starts_at) ASC LIMIT ?""",
            (int(guild_id), max(1, min(int(limit), 50))),
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def attach_event_message(guild_id: int, event_id: int, channel_id: int, message_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE prime_community_events SET channel_id = ?, message_id = ?
               WHERE guild_id = ? AND id = ? AND status = 'scheduled'""",
            (int(channel_id), int(message_id), int(guild_id), int(event_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def toggle_event_rsvp(guild_id: int, event_id: int, user_id: int) -> tuple[str, int, int]:
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT capacity, status FROM prime_community_events WHERE guild_id = ? AND id = ?",
                (int(guild_id), int(event_id)),
            ) as cursor:
                event = await cursor.fetchone()
            if not event or event["status"] != "scheduled":
                raise ValueError("هذه الفعالية غير متاحة للتسجيل.")
            async with db.execute(
                """SELECT status FROM prime_community_event_rsvps
                   WHERE guild_id = ? AND event_id = ? AND user_id = ?""",
                (int(guild_id), int(event_id), int(user_id)),
            ) as cursor:
                existing = await cursor.fetchone()
            if existing and existing["status"] in {"going", "waitlist"}:
                await db.execute(
                    """UPDATE prime_community_event_rsvps
                       SET status = 'cancelled', updated_at = CURRENT_TIMESTAMP
                       WHERE guild_id = ? AND event_id = ? AND user_id = ?""",
                    (int(guild_id), int(event_id), int(user_id)),
                )
                if existing["status"] == "going":
                    async with db.execute(
                        """SELECT user_id FROM prime_community_event_rsvps
                           WHERE guild_id = ? AND event_id = ? AND status = 'waitlist'
                           ORDER BY created_at ASC, rowid ASC LIMIT 1""",
                        (int(guild_id), int(event_id)),
                    ) as cursor:
                        next_member = await cursor.fetchone()
                    if next_member:
                        await db.execute(
                            """UPDATE prime_community_event_rsvps
                               SET status = 'going', updated_at = CURRENT_TIMESTAMP
                               WHERE guild_id = ? AND event_id = ? AND user_id = ?""",
                            (int(guild_id), int(event_id), int(next_member["user_id"])),
                        )
            else:
                async with db.execute(
                    """SELECT COUNT(*) FROM prime_community_event_rsvps
                       WHERE guild_id = ? AND event_id = ? AND status = 'going'""",
                    (int(guild_id), int(event_id)),
                ) as cursor:
                    attendees = int((await cursor.fetchone())[0] or 0)
                capacity = int(event["capacity"] or 0)
                new_status = "waitlist" if capacity and attendees >= capacity else "going"
                await db.execute(
                    """INSERT INTO prime_community_event_rsvps
                       (guild_id, event_id, user_id, status)
                       VALUES (?, ?, ?, ?)
                       ON CONFLICT(guild_id, event_id, user_id) DO UPDATE SET
                         status = excluded.status, updated_at = CURRENT_TIMESTAMP""",
                    (int(guild_id), int(event_id), int(user_id), new_status),
                )
            async with db.execute(
                """SELECT
                     SUM(CASE WHEN status = 'going' THEN 1 ELSE 0 END) AS attendees,
                     SUM(CASE WHEN status = 'waitlist' THEN 1 ELSE 0 END) AS waitlisted
                   FROM prime_community_event_rsvps WHERE guild_id = ? AND event_id = ?""",
                (int(guild_id), int(event_id)),
            ) as cursor:
                counts = await cursor.fetchone()
            await db.commit()
            current = await db.execute(
                """SELECT status FROM prime_community_event_rsvps
                   WHERE guild_id = ? AND event_id = ? AND user_id = ?""",
                (int(guild_id), int(event_id), int(user_id)),
            )
            row = await current.fetchone()
            await current.close()
            return (str(row["status"]) if row else "cancelled",
                    int(counts["attendees"] or 0), int(counts["waitlisted"] or 0))
        except Exception:
            await db.rollback()
            raise


async def cancel_event(guild_id: int, event_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE prime_community_events SET status = 'cancelled'
               WHERE guild_id = ? AND id = ? AND status = 'scheduled'""",
            (int(guild_id), int(event_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


class RewardState(NamedTuple):
    channel_id: int | None
    message_id: int | None
    title: str
    recipients: tuple[int, ...]


async def _reward_state(db, guild_id: int, event_id: int) -> RewardState:
    async with db.execute(
        """SELECT status, starts_at, channel_id, message_id, title FROM prime_community_events WHERE guild_id = ? AND id = ?
           AND NOT EXISTS(SELECT 1 FROM prime_event_items WHERE event_id=prime_community_events.id)""",
        (int(guild_id), int(event_id)),
    ) as cursor:
        event = await cursor.fetchone()
    if not event or event["status"] != "scheduled":
        raise ValueError("الفعالية غير موجودة أو تم إنهاؤها مسبقاً.")
    event_time = datetime.fromisoformat(str(event["starts_at"]))
    if event_time > datetime.now(timezone.utc):
        raise ValueError("لا يمكن صرف المكافآت قبل موعد الفعالية.")
    async with db.execute(
        """SELECT user_id FROM prime_community_event_rsvps
           WHERE guild_id = ? AND event_id = ? AND status = 'going'
           ORDER BY user_id ASC""",
        (int(guild_id), int(event_id)),
    ) as cursor:
        recipients = tuple(int(row["user_id"]) for row in await cursor.fetchall())
    if not recipients:
        raise ValueError("لا يوجد حضور مسجل لصرف المكافآت.")
    return RewardState(event["channel_id"], event["message_id"], event["title"], recipients)


async def review_rewards(guild_id: int, event_id: int) -> RewardState:
    async with connect(aiosqlite.Row) as db:
        return await _reward_state(db, guild_id, event_id)


async def payout_event_rewards(guild_id: int, event_id: int, amount: int, actor_id: int, *,
                               expected: RewardState | None = None) -> int:
    reward = int(amount)
    if not 1 <= reward <= 1000000:
        raise ValueError("المكافأة يجب أن تكون بين 1 و1,000,000 عملة.")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            state = await _reward_state(db, guild_id, event_id)
            if expected is not None and expected != state:
                raise ValueError("تغيّر الإعلان أو الحضور. راجع المكافأة مجددًا.")
            recipients = state.recipients
            await db.execute(
                """INSERT INTO prime_event_reward_payouts
                   (event_id, guild_id, amount, paid_by, recipient_count)
                   VALUES (?, ?, ?, ?, ?)""",
                (int(event_id), int(guild_id), reward, int(actor_id), len(recipients)),
            )
            for user_id in recipients:
                await db.execute(
                    "INSERT OR IGNORE INTO users (user_id, guild_id) VALUES (?, ?)",
                    (user_id, int(guild_id)),
                )
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ? AND guild_id = ?",
                    (reward, user_id, int(guild_id)),
                )
                await db.execute(
                    """INSERT INTO economy_audit_logs
                       (guild_id, user_id, actor_id, action, wallet_delta, details)
                       VALUES (?, ?, ?, 'event_reward', ?, ?)""",
                    (int(guild_id), user_id, int(actor_id), reward, f"Event #{int(event_id)}"),
                )
            await db.execute(
                "UPDATE prime_community_events SET status = 'completed' WHERE guild_id = ? AND id = ?",
                (int(guild_id), int(event_id)),
            )
            await db.commit()
            return len(recipients)
        except Exception:
            await db.rollback()
            raise


async def get_persistent_event_messages() -> list[dict[str, int]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT guild_id, id FROM prime_community_events
               WHERE status = 'scheduled' AND channel_id IS NOT NULL AND message_id IS NOT NULL
               ORDER BY id DESC LIMIT 1000"""
        ) as cursor:
            rows = await cursor.fetchall()
    return [{"guild_id": int(row["guild_id"]), "id": int(row["id"])} for row in rows]


class EventRSVPView(discord.ui.View):
    def __init__(self, event_id: int):
        super().__init__(timeout=None)
        self.event_id = int(event_id)
        button = discord.ui.Button(
            label="سجّل حضورك / إلغاء التسجيل",
            style=discord.ButtonStyle.success,
            custom_id=f"prime:event:{self.event_id}:rsvp",
        )
        button.callback = self._rsvp
        self.add_item(button)

    async def _rsvp(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return await interaction.response.send_message("التسجيل متاح داخل السيرفر فقط.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            status, attendees, waitlisted = await toggle_event_rsvp(
                interaction.guild.id, self.event_id, interaction.user.id,
            )
        except ValueError as error:
            return await interaction.edit_original_response(content=str(error))
        message = {
            "going": "تم تسجيل حضورك في الفعالية.",
            "waitlist": "اكتملت السعة؛ أُضيف اسمك إلى قائمة الانتظار.",
            "cancelled": "تم إلغاء تسجيلك.",
        }.get(status, "تم تحديث تسجيلك.")
        await interaction.edit_original_response(
            content=f"{message}\nالحضور: {attendees} • قائمة الانتظار: {waitlisted}"
        )


def event_embed(event: dict[str, Any]) -> discord.Embed:
    embed = discord.Embed(
        title=str(event["title"])[:256],
        description=str(event.get("description") or "لا يوجد وصف.")[:4096],
        color=discord.Color.blurple(),
    )
    embed.add_field(name="الموعد", value=f"<t:{int(datetime.fromisoformat(event['starts_at']).timestamp())}:F>", inline=False)
    embed.add_field(name="الموقع", value=str(event.get("location") or "سيتم الإعلان عنه")[:1024], inline=True)
    embed.add_field(name="السعة", value="غير محدودة" if not event["capacity"] else str(event["capacity"]), inline=True)
    embed.set_footer(text=f"AIGES Events • Event #{event['id']}")
    return embed


class CommunityEvents(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="event_create", description="إنشاء فعالية وتسجيل حضور")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def event_create(self, interaction: discord.Interaction, title: str, starts_at: str,
                           description: str = "", location: str = "", capacity: app_commands.Range[int, 0, 10000] = 0):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            event = await create_event(
                interaction.guild.id, title, description, starts_at, location,
                capacity, interaction.user.id,
            )
            message = await interaction.channel.send(embed=event_embed(event), view=EventRSVPView(event["id"]))
            if not await attach_event_message(interaction.guild.id, event["id"], interaction.channel.id, message.id):
                await message.edit(view=None)
                raise RuntimeError("event message could not be attached")
            self.bot.add_view(EventRSVPView(event["id"]))
            await interaction.edit_original_response(content=f"تم إنشاء الفعالية #{event['id']} ونشرها.")
        except (ValueError, discord.Forbidden, discord.HTTPException, RuntimeError) as error:
            logger.exception("Could not create community event in guild %s", interaction.guild.id)
            await interaction.edit_original_response(content=f"تعذر إنشاء الفعالية: {error}")
        except Exception:
            logger.exception("Unexpected community event creation failure in guild %s", interaction.guild.id)
            await interaction.edit_original_response(content="حدث خطأ غير متوقع أثناء إنشاء الفعالية.")

    @app_commands.command(name="events", description="الفعاليات القادمة")
    @app_commands.guild_only()
    async def events(self, interaction: discord.Interaction):
        items = await list_events(interaction.guild.id)
        if not items:
            return await interaction.response.send_message("لا توجد فعاليات قادمة.", ephemeral=True)
        lines = [
            f"**#{item['id']} {discord.utils.escape_markdown(item['title'])}** — "
            f"<t:{int(datetime.fromisoformat(item['starts_at']).timestamp())}:R> — "
            f"الحضور {int(item['attendees'] or 0)}/{item['capacity'] or '∞'}"
            for item in items[:15]
        ]
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="event_reward", description="مكافأة المشاركين وإنهاء الفعالية")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def event_reward(
        self, interaction: discord.Interaction, event_id: int,
        amount: app_commands.Range[int, 1, 1000000],
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            event = await get_event(interaction.guild.id, event_id)
            count = await payout_event_rewards(
                interaction.guild.id, event_id, amount, interaction.user.id,
                expected=getattr(interaction, "p1_reward_snapshot", None),
            )
        except ValueError as error:
            return await interaction.edit_original_response(content=str(error))
        except Exception:
            logger.exception("Event reward payout failed for event %s", event_id)
            return await interaction.edit_original_response(content="تعذر التحقق من نتيجة الصرف. راجع سجل الاقتصاد.")

        # The payment is committed. A Discord edit failure cannot undo it.
        result = f"تم صرف {amount:,} عملة لكل مشارك من {count} مشاركًا في الفعالية #{event_id}. لا يمكن تكرار الصرف."
        if event and event.get("channel_id") and event.get("message_id"):
            try:
                channel = interaction.guild.get_channel(int(event["channel_id"]))
                if not isinstance(channel, discord.TextChannel):
                    raise ValueError("event channel unavailable")
                message = await channel.fetch_message(int(event["message_id"]))
                embed = event_embed(event)
                embed.description = "تم إنهاء الفعالية وصرف المكافآت للمشاركين."
                embed.color = discord.Color.green()
                await message.edit(embed=embed, view=None)
            except (discord.HTTPException, ValueError):
                logger.warning("Could not close completed event message %s", event_id)
                result += " تعذّر تحديث رسالة الفعالية."
        await interaction.edit_original_response(content=result)

    @app_commands.command(name="event_cancel", description="إلغاء فعالية")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def event_cancel(self, interaction: discord.Interaction, event_id: int):
        event = await get_event(interaction.guild.id, event_id)
        if not event:
            return await interaction.response.send_message("الفعالية غير موجودة.", ephemeral=True)
        changed = await cancel_event(interaction.guild.id, event_id)
        if not changed:
            return await interaction.response.send_message("الفعالية ملغاة أو منتهية.", ephemeral=True)
        channel = interaction.guild.get_channel(int(event["channel_id"])) if event.get("channel_id") else None
        if isinstance(channel, discord.TextChannel) and event.get("message_id"):
            try:
                message = await channel.fetch_message(int(event["message_id"]))
                await message.edit(embed=discord.Embed(
                    title=event["title"], description="تم إلغاء هذه الفعالية.",
                    color=discord.Color.red(),
                ), view=None)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                logger.warning("Could not update cancelled event message %s", event_id)
        await interaction.response.send_message(f"تم إلغاء الفعالية #{event_id}.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await ensure_community_events_schema()
    for item in await get_persistent_event_messages():
        try:
            bot.add_view(EventRSVPView(item["id"]))
        except (TypeError, ValueError):
            logger.warning("Skipped invalid persisted event view: %s", item)
    await bot.add_cog(CommunityEvents(bot))
