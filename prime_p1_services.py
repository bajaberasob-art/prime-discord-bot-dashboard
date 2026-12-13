"""Local read-only adapters. No provider access, no other-member private data."""
from __future__ import annotations
import discord
import database
from prime_p1_local import normalize

_QUERIES = {
    "مستواي": "level", "لفلي": "level", "كم لفلي": "level", "كم مستواي": "level",
    "ترتيبي": "level", "وش ترتيبي": "level", "كم ترتيبي": "level",
    "رتبي": "roles", "وش رتبي": "roles", "ما هي رتبي": "roles",
    "تذاكري": "tickets", "حالة تذكرتي": "tickets", "وش صار بتذكرتي": "tickets",
    "العاب المتاحة": "games", "الالعاب المتاحة": "games", "وش الالعاب المتاحة": "games",
    "ما هي الالعاب المتاحة": "games", "قائمة الالعاب المتاحة": "games",
    "رصيدي": "wallet", "كم رصيدي": "wallet", "محفظتي": "wallet",
    "كيف افتح المتجر": "store", "وين المتجر": "store",
    "كيف العب": "arcade", "كيف افتح الالعاب": "arcade",
}
_ENTRY = {"افتح قائمة الالعاب": "arcade", "افتح الالعاب": "arcade",
          "افتح مركز الالعاب": "arcade", "اعرض بروفايلي": "profile",
          "افتح بروفايلي": "profile", "افتح مركز الخدمات": "apply"}


def service_intent(prompt):
    return _QUERIES.get(normalize(prompt))


def entry_command(prompt):
    return _ENTRY.get(normalize(prompt))


async def service_answer(guild, actor, kind, visible_channel):
    if kind == "level":
        if getattr(guild, "chunked", False):
            humans = [member.id for member in guild.members if not member.bot]
            row = await database.get_command_rank_snapshot(guild.id, actor.id, humans)
            rank = str(row["rank"]) if row.get("rank") is not None else "غير مصنف"
        else:
            row = await database.get_user_level(guild.id, actor.id) or {}
            rank = "غير متاح حتى تكتمل قائمة الأعضاء"
        return (f"**مستواك في برايم**\nالمستوى النصي: {int(row.get('text_level') or 0)}"
                f"\nالخبرة النصية: {int(row.get('text_xp') or 0)}"
                f"\nالمستوى الصوتي: {int(row.get('voice_level') or 0)}\nترتيبك النصي: {rank}")
    if kind == "roles":
        roles = [discord.utils.escape_markdown(str(role.name)[:80])
                 for role in actor.roles if role.id != guild.id]
        return "**رتبك في هذا السيرفر**\n" + ("\n".join(roles[:20]) or "لا توجد رتب إضافية.")
    if kind == "tickets":
        import aiosqlite
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute("""SELECT id,channel_id,status FROM tickets
                WHERE guild_id=? AND user_id=? AND status!='closed' ORDER BY id DESC LIMIT 5""",
                (int(guild.id), int(actor.id))) as cur:
                rows = [dict(row) for row in await cur.fetchall()]
        labels = {"waiting_staff": "بانتظار الفريق", "waiting_user": "بانتظار ردك", "open": "مفتوحة", "claimed": "قيد المعالجة"}
        lines = []
        for row in rows:
            channel = await visible_channel(guild, actor, row["channel_id"])
            if channel is not None:
                lines.append(f"#{row['id']} — {labels.get(row['status'], 'نشطة')} — https://discord.com/channels/{guild.id}/{channel.id}")
        return "**تذاكرك النشطة والمتاحة لك**\n" + ("\n".join(lines) or "لا توجد تذاكر نشطة متاحة لك.")
    if kind == "games":
        from prime_games.game_catalog import catalog
        rows = await catalog(guild.id)
        enabled = [discord.utils.escape_markdown(str(row["name"])[:64]) for row in rows if row.get("enabled")]
        return "**الألعاب المفعّلة في السيرفر**\n" + ("\n".join(enabled[:20]) or "لا توجد ألعاب مفعلة.") + "\nافتح /arcade لعرض القائمة الكاملة واللعب."
    if kind == "wallet":
        # Do not create accounts just to answer a read-only question.
        import aiosqlite
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute("SELECT balance,bank FROM users WHERE guild_id=? AND user_id=?",
                                  (int(guild.id), int(actor.id))) as cur:
                row = await cur.fetchone()
        if row is None:
            return "لا توجد محفظة مسجلة باسمك في هذا السيرفر."
        return f"**رصيدك في برايم**\nالكاش: {row['balance']:,}\nالبنك: {row['bank']:,}"
    if kind == "store":
        return "افتح /arcade واختر المتجر من الواجهة لعرض العناصر المتاحة؛ الأسعار والشراء يخضعان لنظام المتجر الأصلي."
    if kind == "arcade":
        return "استخدم /arcade لفتح منصة الألعاب؛ اختر اللعبة من القائمة حسب إعدادات السيرفر."
    return None
