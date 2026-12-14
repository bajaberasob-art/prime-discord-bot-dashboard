"""Confirmed single-use plans with a guild-scoped prize ledger."""

from datetime import datetime, timedelta
import re
import time
import logging
from .automation import ADEN, DEFAULT
from .store import clean, require, number, transaction
from command_policy_service import ensure_command_policy

log = logging.getLogger(__name__)


def parse_plan(text, now=None):
    match = re.fullmatch(
        r"افتح بطولة (.+?) (?:بكرة|بكره|غدا|غداً) الساعة (\d{1,2})(?::(\d\d))?(?: (صباحاً|مساءً|الصباح|المساء))?[،, ]+(?:وخلي |و)?(?:الجائزة|الجائزه|جائزة|بجائزة) (\d+) (?:نقطة|نقطه)(?:[،, ]+(?:وانشر إعلان في روم الفعاليات وجهز التسجيل|وافتح التسجيل))?[.؟]?",
        text,
    )
    if not match:
        return None
    title, hour, minute, period, amount = match.groups()
    hour = number(hour, 23, 0)
    if period:
        require(1 <= hour <= 12)
        hour = hour % 12 + (12 if period in ("مساءً", "المساء") else 0)
    start = ((now or datetime.now(ADEN)) + timedelta(days=1)).replace(
        hour=hour, minute=number(minute or 0, 59, 0), second=0, microsecond=0
    )
    return f"جدولة {int(start.timestamp())} {number(amount,10000)} {clean(title,60)}"


async def schedule(i, cfg, arg):
    require(
        i.user.guild_permissions.administrator and not cfg["dual"],
        "الجدولة الفردية متوقفة",
    )
    epoch, prize, title = arg.split(" ", 2)
    start = number(epoch, 2**32)
    require(time.time() < start < time.time() + 31 * 86400)
    channel = i.guild.get_channel(int(cfg["channel"] or 0))
    require(
        channel and channel.permissions_for(i.user).view_channel, "حدد قناة النشر أولاً"
    )
    await ensure_command_policy(i.guild.id, "tournament_open", i.user, channel.id)
    async with transaction(i.guild.id, True) as s:
        require(not await s.get("schedule", start), "يوجد موعد في هذه الثانية")
        await s.put(
            "schedule",
            start,
            dict(
                actor=str(i.user.id),
                channel=str(channel.id),
                prize=number(prize, 10000),
                title=clean(title, 60),
                revision=cfg["revision"],
            ),
        )
    return f"تمت الجدولة <t:{start}:F> في {channel.mention} · {prize} نقطة للبطل"


async def due(g):
    from .discord_ui import tournament

    async with transaction(g.id) as s:
        jobs = await s.items("schedule", 200)
    for epoch, job in jobs.items():
        if int(epoch) > time.time():
            continue
        async with transaction(g.id, True) as s:
            if await s.get("schedule", epoch) != job:
                continue
            cfg = await s.get("config", 0, DEFAULT)
            await s.drop("schedule", epoch)
            await s.put("delivery", "plan:" + epoch, "بانتظار تأكيد النشر")
        actor = g.get_member(int(job["actor"]))
        channel = g.get_channel(int(job["channel"]))
        try:
            require(
                cfg["enabled"]
                and not cfg["dual"]
                and cfg["revision"] == job["revision"]
            )
            require(
                time.time() - int(epoch) < 3600
                and actor
                and actor.guild_permissions.administrator
                and channel
            )
            await ensure_command_policy(g.id, "tournament_open", actor, channel.id)
            await tournament(channel, job["title"], 16, actor.id, job["prize"])
            status = "تم فتح البطولة"
        except Exception:
            log.exception("Scheduled tournament cancelled or delivery failed")
            status = "تغيّرت الصلاحيات أو الإعدادات أو تعذر تأكيد النشر"
        async with transaction(g.id, True) as s:
            await s.put("delivery", "plan:" + epoch, status)


async def pay_prizes(s):
    for tid, amount in (await s.items("prize", 500)).items():
        result = await s.rows(
            """SELECT m.winner_id FROM tournament_bracket_matches m
            JOIN tournaments t ON t.guild_id=m.guild_id AND t.id=m.tournament_id
            WHERE t.guild_id=? AND t.id=? AND t.status='completed' AND m.status='completed'
            AND m.winner_id IS NOT NULL ORDER BY m.round_number DESC LIMIT 1""",
            s.guild,
            int(tid),
        )
        if result:
            uid = result[0]["winner_id"]
            await s.money(uid, amount, uid, "tournament_champion", tid)
            await s.drop("prize", tid)
            await s.put("delivery", "prize:" + tid, f"استلم {uid} جائزة {amount}")
