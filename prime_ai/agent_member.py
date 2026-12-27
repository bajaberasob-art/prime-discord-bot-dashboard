"""Guild-bound member summaries. No notes, reasons or audit data enter model context."""
import asyncio
import re

import discord

from .errors import AccessDenied
from .linked_commands import ensure_command_policy_binding

_PREFIX = (
    r"(?:(?:ممكن |لو سمحت )?(?:اعطيني|عطني|اعطني|هات|اعرض|ورني|وريني|جيب)(?: لي)? )?"
    r"(?:تفاصيل|معلومات|ملف|ملخص|بيانات|سجل|تحذيرات|انذارات)(?: كامل[هة]?)? ?"
)
_NAMED = re.compile(_PREFIX + r"(?:عن )?(?:العضو|الشخص) @?([\w. -]{1,32})")
_TARGET = re.compile(
    _PREFIX + r"(?:عن ?)?(?:(?:هذا )?(?:العضو|الشخص) )?"
    r"(?P<target>ي|نفسي|حسابي|هذا|هذا العضو|هذا الشخص|العضو هذا|الشخص هذا|<@!?[0-9]{15,22}>|[0-9]{15,22})"
)


def target(text):
    if text in {"وش وضعي", "ايش وضعي", "متي انضميت", "متي دخلت السيرفر"}:
        return "self"
    if text in {"وش وضعه", "ايش وضعه", "متي انضم", "متي دخل السيرفر"}:
        return "reply"
    if hit := re.fullmatch(r"كم (علي|عندي|عليه|عنده) (?:تحذير|تحذيرات|انذار|انذارات|مخالفات)", text):
        return "reply" if hit[1].endswith("ه") else "self"
    if hit := re.fullmatch(r"(?:وش وضع|ايش وضع|متي انضم|متي دخل) <@!?([0-9]{15,22})>(?: السيرفر)?", text):
        return hit[1]
    match = _TARGET.fullmatch(text)
    if not match:
        named = _NAMED.fullmatch(text)
        return "name:" + named[1] if named and not named[1].isdigit() else None
    raw = match["target"]
    if raw in {"ي", "نفسي", "حسابي"}:
        return "self"
    if "هذا" in raw:
        return "reply"
    return raw.strip("<@!>")


async def summary(db, guild, channel, actor, uid):
    user = await guild.fetch_member(int(uid))
    if user.id != int(uid):
        raise AccessDenied("member_changed")
    from guild_directory import member_fields
    name = discord.utils.escape_mentions(discord.utils.escape_markdown(user.display_name))
    lines = [f"**ملف {name}**"]
    for label, value, _ in member_fields(user):
        lines.append(f"{label} · {value}")
    if user.joined_at:
        lines.append(f"مدة العضوية · <t:{int(user.joined_at.timestamp())}:R>")
    perms = channel.permissions_for(actor)
    if not perms.kick_members:
        return "\n".join(lines)
    try:
        for command in ("dossier", "warnings"):
            await ensure_command_policy_binding(guild, actor, channel, command)
    except AccessDenied:
        return "\n".join(lines)
    count = await db.member_warning_count(guild.id, user.id)
    lines.append(f"التحذيرات المسجّلة في برايم · {count}")
    lines.append("التايم أوت الحالي · " + ("نشط" if user.is_timed_out() else "غير نشط"))
    if not (perms.view_audit_log and guild.me.guild_permissions.view_audit_log):
        lines.append("عدد مرات التايم أوت غير متاح دون صلاحية سجل التدقيق.")
        return "\n".join(lines)
    try:
        await ensure_command_policy_binding(guild, actor, channel, "timeout")
        total = 0
        async with asyncio.timeout(5):
            async for entry in guild.audit_logs(limit=100, action=discord.AuditLogAction.member_update):
                if getattr(entry.target, "id", None) != user.id:
                    continue
                end = getattr(entry.after, "timed_out_until", None)
                prior = getattr(entry.before, "timed_out_until", None)
                if end and end > entry.created_at and (not prior or prior <= entry.created_at):
                    total += 1
        lines.append(f"مرات بدء التايم أوت ضمن آخر 100 تحديث أعضاء متاح بالسيرفر · {total}")
    except (discord.HTTPException, AccessDenied, TimeoutError):
        lines.append("تعذّر قراءة سجل التايم أوت.")
    return "\n".join(lines)
