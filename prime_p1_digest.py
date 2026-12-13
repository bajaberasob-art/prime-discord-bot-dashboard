"""Opt-in, owner-only P1 operational digest. No automated punishments."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import discord
import database
import aiosqlite


def old_waiting_count(tickets, now):
    count = 0
    for ticket in tickets:
        if ticket.get("status") != "waiting_staff":
            continue
        try:
            opened = datetime.fromisoformat(str(ticket["opened_at"]).replace("Z", "+00:00"))
            if opened.tzinfo is None:
                opened = opened.replace(tzinfo=timezone.utc)
            if now - opened >= timedelta(hours=24):
                count += 1
        except (ValueError, KeyError, TypeError):
            continue
    return count


async def claim_daily_digest(guild_id, day):
    """Atomic durable daily deduplication, including after process restarts."""
    async with database.connect() as db:
        await db.execute("CREATE TABLE IF NOT EXISTS prime_p1_digest (guild_id INTEGER PRIMARY KEY, day TEXT NOT NULL)")
        cur = await db.execute(
            "INSERT INTO prime_p1_digest(guild_id,day) VALUES (?,?) "
            "ON CONFLICT(guild_id) DO UPDATE SET day=excluded.day WHERE prime_p1_digest.day < excluded.day",
            (int(guild_id), day))
        changed = cur.rowcount == 1
        await cur.close()
        await db.commit()
        return changed


async def send_daily_digest(guild, config, now=None):
    if not config.get("natural_commands", {}).get("local_digest", False):
        return False
    now = now or datetime.now(timezone.utc)
    # One row per server; at most one digest per UTC day, no stored content.
    if not await claim_daily_digest(guild.id, now.date().isoformat()):
        return False
    from community_applications_store import list_community_applications
    tickets = await database.get_active_tickets(guild.id)
    applications = await list_community_applications(guild.id, "pending", limit=100)
    waiting = old_waiting_count(tickets, now)
    missing = []
    me = guild.me
    if me:
        for permission in ("moderate_members", "manage_messages", "manage_channels", "manage_roles"):
            if not getattr(me.guild_permissions, permission, False):
                missing.append(permission)
    if not waiting and not applications and not missing:
        return False
    owner = await guild.fetch_member(guild.owner_id)
    if owner.id != guild.owner_id:
        return False
    count = "100+" if len(applications) >= 100 else str(len(applications))
    lines = ["**تقرير P1 الإداري اليومي**", f"تذاكر بانتظار الفريق منذ 24 ساعة أو أكثر: {waiting}",
             f"طلبات تقديم معلقة: {count}"]
    if missing:
        lines.append("صلاحيات البوت العامة الناقصة: " + "، ".join(missing))
    lines.append("راجع لوحة التحكم. لم ينفذ P1 أي إجراء تلقائي.")
    await owner.send("\n".join(lines), allowed_mentions=discord.AllowedMentions.none())
    return True
