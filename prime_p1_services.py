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
    "وش تقدر تسوي": "help", "اوامرك": "help", "ساعدني": "help", "مساعدة": "help",
    "كم عدد الاعضاء": "members", "عدد الاعضاء": "members", "كم عضو بالسيرفر": "members",
    "ما اسم السيرفر": "server", "اسم السيرفر": "server",
}
_ENTRY = {"افتح قائمة الالعاب": "arcade", "افتح الالعاب": "arcade",
          "افتح مركز الالعاب": "arcade", "اعرض بروفايلي": "profile",
          "افتح بروفايلي": "profile", "افتح مركز الخدمات": "apply",
          "افتح متجر الالعاب": "game shop", "افتح المتجر": "game shop",
          "افتح العاب الروم": "game party", "العب تخمين الدول": "game geo",
          "افتح التدريب": "game practice", "العب ضد الكمبيوتر": "game practice",
          "افتح غرفة ذكية": "game smart", "سجل مبارياتي": "game history",
          "ترتيب الموسم": "game season", "افتح المواجهات العالمية": "game world",
          "اعرض محفظتي": "wallet", "اعرض قائمة الالعاب": "game list",
          "اعرض بطاقة مستواي": "rank", "اعرض ترتيبي": "rank",
          "اعرض معلومات السيرفر": "serverinfo", "اعرض رتب السيرفر": "roles",
          "اعرض صورتي": "avatar", "اعرض بنري": "banner", "اعرض معلوماتي": "userinfo",
          "كم سرعة البوت": "ping"}


_TOPIC_CANONICAL = {
    "rules": "القوانين", "tickets": "الدعم", "applications": "التقديم",
    "application_status": "حالة طلبي", "events": "الفعاليات", "games": "الالعاب",
    "ranks": "الرتب", "levels": "المستويات", "store": "المتجر",
}


def canonical_query(prompt, topic):
    kind = service_intent(prompt)
    if kind:
        return next((phrase for phrase, value in _QUERIES.items() if value == kind), None)
    return _TOPIC_CANONICAL.get(topic)


def contextual_query(prompt, previous):
    """Repeat only a canonical read-only query. Never retain answers or chat text."""
    if previous and normalize(prompt) in {"وضح اكثر", "وضح لي اكثر", "كرر الاجابة", "عيد الاجابة", "حدث المعلومات", "وش وضعها الحين", "وش وضعه الحين", "وينه", "وينها"}:
        return previous
    return None


def game_request(prompt):
    import re
    if not isinstance(prompt, str) or len(prompt) > 100 or "\n" in prompt or prompt.rstrip().endswith(("?", "؟")):
        return None
    match = re.fullmatch(r"(?:شغل|ابدأ|ابدا|العب)\s+لعبة\s+(.{1,64})", normalize(prompt))
    return match[1] if match else None


async def game_shortcut(guild_id, name):
    """Resolve only an exact configured game name/alias, never a generic command."""
    from prime_games.game_catalog import catalog, resolve_guild_shortcut
    rows = await catalog(guild_id)
    candidates = [row for row in rows if name in {normalize(row["name"]), normalize(row["key"]),
                        *(normalize(alias) for alias in row.get("aliases", []))}]
    if len(candidates) != 1:
        return None
    row = candidates[0]
    if not row.get("enabled"):
        return None
    for alias in row.get("aliases", []):
        shortcut = "." + alias
        if await resolve_guild_shortcut(guild_id, shortcut) == (row["family"], row["key"]):
            return shortcut
    return None


def service_intent(prompt):
    return _QUERIES.get(normalize(prompt))


def entry_command(prompt):
    return _ENTRY.get(normalize(prompt))


async def service_answer(guild, actor, kind, visible_channel):
    if kind == "help":
        return ("**مساعد برايم المحلي**\nمعلوماتك: مستواي، رتبي، رصيدي، تذاكري.\n"
                "الخدمات: افتح مركز الخدمات، اعرض بروفايلي، افتح متجر الألعاب، افتح التدريب.\n"
                "الإدارة: نظف 20 رسالة، قفل الشات، تايم @عضو 10 دقائق.\n"
                "التذكير: ذكرني بعد 10 دقائق: نص التذكير.\n"
                "الإجراءات الحساسة تحتاج الصلاحيات والتأكيد؛ الميزات الاختيارية تعتمد على إعدادات السيرفر.")
    if kind == "members":
        count = getattr(guild, "member_count", None)
        return f"عدد أعضاء السيرفر: {count:,}." if isinstance(count, int) else "عدد الأعضاء غير متاح حالياً."
    if kind == "server":
        return "اسم السيرفر: " + discord.utils.escape_markdown(str(guild.name)[:100])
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
