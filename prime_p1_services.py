"""Local read-only adapters. No provider access, no other-member private data."""
from __future__ import annotations
import discord
import database
from prime_p1_local import is_question, normalize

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
    "وش صلاحياتك": "permissions", "ايش صلاحياتك": "permissions", "ما هي صلاحياتك": "permissions", "صلاحياتك": "permissions",
    "كيف اعطي تايم": "timeout_help", "كيف اعطي تايم اوت": "timeout_help",
    "كيف اعط تايم": "timeout_help", "كيف اسوي تايم اوت": "timeout_help", "كيف اكتم عضو": "timeout_help",
    "كيف انظف الشات": "clear_help", "كيف احذف الرسائل": "clear_help",
    "كيف اقفل الشات": "lock_help", "كيف اسكر الشات": "lock_help",
    "كم عدد الاعضاء": "members", "عدد الاعضاء": "members", "كم عضو بالسيرفر": "members",
    "ما اسم السيرفر": "server", "اسم السيرفر": "server",
    "قنوات السيرفر": "channels", "وش القنوات المتاحة": "channels",
    "القنوات الصوتية": "voice", "وش الرومات الصوتية": "voice",
    "خريطة صلاحياتي": "graph", "وش القنوات والرتب المتاحة لي": "graph",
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
    if not isinstance(prompt, str) or len(prompt) > 100 or "\n" in prompt or is_question(prompt):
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
    return None if is_question(prompt) else _ENTRY.get(normalize(prompt))


async def service_answer(guild, actor, kind, visible_channel):
    if kind == "help":
        return ("**مساعد برايم المحلي**\nمعلوماتك: مستواي، رتبي، رصيدي، تذاكري.\n"
                "الخدمات: افتح مركز الخدمات، اعرض بروفايلي، افتح متجر الألعاب، افتح التدريب.\n"
                "الإدارة: نظف 20 رسالة، قفل الشات، تايم @عضو 10 دقائق.\n"
                "التذكير: ذكرني بعد 10 دقائق: نص التذكير.\n"
                "الإجراءات الحساسة تحتاج الصلاحيات والتأكيد؛ الميزات الاختيارية تعتمد على إعدادات السيرفر.")
    if kind == "graph":
        from prime_p1_studio import knowledge_graph
        graph = await knowledge_graph(guild, actor)
        roles = "، ".join(discord.utils.escape_markdown(name) for name in graph["roles"]) or "لا توجد رتب إضافية"
        lines = [f"<#{row['id']}> — " + ("كتابة وقراءة" if row["send"] and row["read_history"] else "عرض فقط أو صلاحيات محدودة") for row in graph["channels"]]
        return ("**خريطة وصولك الحالية**\nالرتب: " + roles + "\nالقنوات:\n" + ("\n".join(lines) or "لا توجد قنوات متاحة.") + "\nالنتيجة حسب صلاحياتك الحالية؛ حد 15 قناة.")
    if kind == "channels":
        visible = []
        candidates = [channel for channel in getattr(guild, "text_channels", ())
                      if channel.permissions_for(actor).view_channel
                      and channel.permissions_for(actor).read_message_history][:15]
        for channel in candidates:
            fresh = await visible_channel(guild, actor, channel.id)
            if fresh:
                visible.append(fresh.mention)
        return "**القنوات النصية المتاحة لك**\n" + ("\n".join(visible) or "لا توجد قنوات متاحة.") + "\nالقائمة محدودة بـ15 قناة."
    if kind == "voice":
        channels = [channel for channel in getattr(guild, "voice_channels", ())
                    if channel.permissions_for(actor).view_channel][:15]
        visible = []
        for channel in channels:
            try:
                fresh = await guild.fetch_channel(channel.id)
            except discord.HTTPException:
                continue
            if isinstance(fresh, discord.VoiceChannel) and fresh.guild.id == guild.id and fresh.permissions_for(actor).view_channel:
                visible.append(fresh.mention)
        return "**القنوات الصوتية المتاحة لك**\n" + ("\n".join(visible) or "لا توجد قنوات متاحة.")
    if kind == "permissions":
        me = getattr(guild, "me", None)
        if me is None:
            return "لم أتمكن من التحقق من صلاحياتي الآن."
        me = await guild.fetch_member(me.id)
        perms = me.guild_permissions
        labels = (("moderate_members", "كتم الأعضاء"), ("manage_messages", "حذف الرسائل"),
                  ("manage_channels", "إدارة القنوات"), ("manage_roles", "إدارة الرتب"),
                  ("kick_members", "طرد الأعضاء"), ("ban_members", "حظر الأعضاء"))
        return ("**صلاحياتي العامة في السيرفر**\n" +
                "\n".join(f"{'✅' if getattr(perms, key, False) else '❌'} {label}" for key, label in labels) +
                "\nصلاحيات القناة وسياسة الإدارة وإعدادات P1 وترتيب الرتب تُفحص قبل كل إجراء؛ هذه القائمة ليست إذناً بالتنفيذ.")
    if kind == "timeout_help":
        return ("لإسكات عضو، اكتب: برايم اعطي @العضو تايم اوت 1m\n"
                "أو استخدم /timeout. حدّد عضواً واحداً والمدة، ثم أكّد الطلب عند ظهور الزر. "
                "يلزم أن تسمح الصلاحيات وسياسة السيرفر بذلك.")
    if kind == "clear_help":
        return "اكتب: P1 نظف الشات عشرين رسالة، ثم أكّد الطلب. الحذف يحتاج صلاحية إدارة الرسائل، والحد 100 رسالة."
    if kind == "lock_help":
        return "اكتب: برايم سكر الشات، أو برايم افتح الشات، ثم أكّد الطلب إذا سمحت الصلاحيات وسياسة السيرفر."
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
