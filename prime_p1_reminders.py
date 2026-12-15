"""Persistent, opt-in personal reminders. Never schedule moderation actions."""
from __future__ import annotations
import re
import time
import logging

import aiosqlite
import discord
import database
from prime_p1_local import is_question, normalize

log = logging.getLogger(__name__)


def parse_reminder(prompt):
    value = normalize(prompt)
    if value in {"تذكيراتي", "اعرض تذكيراتي"}:
        return ("list",)
    if is_question(prompt.split(":", 1)[0].split("：", 1)[0]):
        return None
    cancel = re.fullmatch(r"الغ تذكير ([0-9]{1,18})|الغي تذكير ([0-9]{1,18})", value)
    if cancel:
        return ("cancel", int(cancel[1] or cancel[2]))
    # Preserve the user's original reminder body. No scheduled command interpretation.
    prefix, separator, body = prompt.partition(":")
    if not separator:
        prefix, separator, body = prompt.partition("：")
    match = re.fullmatch(r"ذكرني بعد ([0-9]{1,4})\s*(دقيقة|دقائق|دقايق|ساعة|ساعات)", normalize(prefix))
    if not match:
        return ("invalid",) if value.startswith(("ذكرني", "الغ تذكير", "الغي تذكير")) else None
    minutes = int(match[1]) * (60 if match[2] in {"ساعة", "ساعات"} else 1)
    body = body.strip()
    if not 5 <= minutes <= 1440 or not separator or not 1 <= len(body) <= 240 or "\n" in body:
        return ("invalid",)
    return ("create", minutes, body)


async def _schema(db):
    await db.execute("""
        CREATE TABLE IF NOT EXISTS prime_p1_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
            due INTEGER NOT NULL, body TEXT NOT NULL
        )
    """)
    await db.execute("CREATE INDEX IF NOT EXISTS idx_p1_reminder_due ON prime_p1_reminders(guild_id,due)")


async def create_reminder(guild_id, user_id, channel_id, minutes, body, now=None):
    if not 5 <= int(minutes) <= 1440 or not isinstance(body, str) or not 1 <= len(body) <= 240:
        raise ValueError("invalid_reminder")
    now = int(time.time() if now is None else now)
    due = now + int(minutes)*60
    async with database.connect() as db:
        await _schema(db)
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("DELETE FROM prime_p1_reminders WHERE guild_id=? AND due<?", (int(guild_id), now-86400))
        async with db.execute("SELECT COUNT(*), SUM(CASE WHEN user_id=? THEN 1 ELSE 0 END) FROM prime_p1_reminders WHERE guild_id=?", (int(user_id), int(guild_id))) as cur:
            total, personal = await cur.fetchone()
        if total >= 200 or (personal or 0) >= 5:
            await db.rollback()
            raise ValueError("reminder_limit")
        cursor = await db.execute("INSERT INTO prime_p1_reminders(guild_id,user_id,channel_id,due,body) VALUES (?,?,?,?,?)",
                                  (int(guild_id), int(user_id), int(channel_id), due, body))
        rid = int(cursor.lastrowid)
        await cursor.close()
        await db.commit()
    return rid, due


async def list_reminders(guild_id, user_id):
    async with database.connect(aiosqlite.Row) as db:
        await _schema(db)
        async with db.execute("SELECT id,due,body,channel_id FROM prime_p1_reminders WHERE guild_id=? AND user_id=? ORDER BY due LIMIT 5", (int(guild_id), int(user_id))) as cur:
            return [dict(row) for row in await cur.fetchall()]


async def cancel_reminder(guild_id, user_id, rid):
    async with database.connect() as db:
        await _schema(db)
        cur = await db.execute("DELETE FROM prime_p1_reminders WHERE guild_id=? AND user_id=? AND id=?", (int(guild_id), int(user_id), int(rid)))
        changed = cur.rowcount == 1
        await cur.close()
        await db.commit()
    return changed


async def claim_due(guild_id, now):
    """Claim once before delivery. No duplicate DMs after restart or worker races."""
    async with database.connect(aiosqlite.Row) as db:
        await _schema(db)
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("DELETE FROM prime_p1_reminders WHERE guild_id=? AND due<?", (int(guild_id), int(now)-86400))
        async with db.execute("SELECT * FROM prime_p1_reminders WHERE guild_id=? AND due<=? ORDER BY due LIMIT 25", (int(guild_id), int(now))) as cur:
            rows = [dict(row) for row in await cur.fetchall()]
        await db.executemany("DELETE FROM prime_p1_reminders WHERE guild_id=? AND id=?", [(int(guild_id), row["id"]) for row in rows])
        await db.commit()
    return rows


async def deliver_due(guild, config):
    import prime_ai_runtime
    import prime_ai_service
    natural = config.get("natural_commands", {})
    if not natural.get("local_reminders", False):
        return
    settings = await prime_ai_service.get_settings(guild.id)
    for row in await claim_due(guild.id, int(time.time())):
        if not settings["enabled"] or not natural.get("local_enabled", True) or not natural.get("enabled", True):
            continue
        try:
            actor = await guild.fetch_member(row["user_id"])
            channel = await guild.fetch_channel(row["channel_id"])
            if not channel.permissions_for(actor).view_channel:
                continue
            if settings["allowed_channel_ids"] and str(channel.id) not in settings["allowed_channel_ids"]:
                continue
            if not prime_ai_runtime.talk_channel_allows(config, channel.id) or not prime_ai_runtime.access_allowed(config, actor, channel)[0]:
                continue
            await channel.send(f"<@{actor.id}> **تذكير من P1**\n" + discord.utils.escape_markdown(row["body"]),
                               allowed_mentions=discord.AllowedMentions(users=[actor], roles=False, everyone=False))
        except (discord.HTTPException, AttributeError, TypeError):
            log.info("P1 reminder not delivered; no retry")


async def handle_reminder(router, message, request, local_settings):
    kind = request[0]
    if kind == "invalid":
        await router.reply(message, "استخدم: P1 ذكرني بعد 10 دقائق: مراجعة الطلبات. المدة 5 دقائق إلى 24 ساعة.")
        return
    if kind == "cancel":
        removed = await cancel_reminder(message.guild.id, message.author.id, request[1])
        await router.reply(message, "ألغيت التذكير." if removed else "لم أجد تذكيراً بهذا الرقم باسمك.")
        return
    if not local_settings.get("local_reminders", False):
        await router.reply(message, "التذكيرات الشخصية متوقفة من إعدادات السيرفر.")
        return
    if kind == "list":
        rows = await list_reminders(message.guild.id, message.author.id)
        # Do not disclose reminders created in another channel.
        rows = [row for row in rows if int(row["channel_id"]) == int(message.channel.id)]
        answer = "\n".join(f"#{row['id']} — <t:{row['due']}:R>" for row in rows)
        await router.reply(message, answer or "لا توجد تذكيرات معلقة في هذا الشات.")
        return
    try:
        rid, due = await create_reminder(message.guild.id, message.author.id, message.channel.id, request[1], request[2])
    except ValueError:
        await router.reply(message, "وصلت إلى حد التذكيرات المسموح.")
        return
    await router.reply(message, f"حفظت التذكير #{rid} للموعد <t:{due}:R>. يصلك في هذا الشات خلال دورة الفحص التالية (نحو 5 دقائق)، إذا بقيت الصلاحيات متاحة.")
