"""One pending undo per channel, scoped to the initiating P1 actor and source."""
import secrets
import time

import database
from channel_actions import normalize_discord_name
from .errors import AccessDenied

_SCHEMA = """CREATE TABLE IF NOT EXISTS p1_last_rename (
    guild INTEGER NOT NULL, channel INTEGER NOT NULL, source INTEGER NOT NULL,
    actor INTEGER NOT NULL, previous TEXT NOT NULL, current TEXT NOT NULL,
    revision TEXT NOT NULL, expires INTEGER NOT NULL,
    PRIMARY KEY (guild, channel))"""


async def record(guild_id, channel_id, source_id, actor_id, previous, current):
    now = int(time.time())
    async with database.connect() as db:
        await db.execute(_SCHEMA)
        await db.execute("DELETE FROM p1_last_rename WHERE expires<=? OR (guild=? AND channel=?)",
                         (now, guild_id, channel_id))
        if previous and previous != current:
            await db.execute("INSERT INTO p1_last_rename VALUES(?,?,?,?,?,?,?,?)",
                             (guild_id, channel_id, source_id, actor_id, previous, current,
                              secrets.token_hex(12), now + 3600))
        await db.commit()


async def review(bot, guild, source, actor, channel_id, config):
    import prime_ai_runtime as runtime
    from .agent_services import Notice
    async with database.connect() as db:
        await db.execute(_SCHEMA)
        cur = await db.execute("""SELECT previous,current,revision FROM p1_last_rename
            WHERE guild=? AND source=? AND actor=? AND channel=? AND expires>?""",
            (guild.id, source.id, actor.id, channel_id, int(time.time())))
        row = await cur.fetchone()
    if not row:
        raise Notice("ما فيه تغيير اسم قابل للتراجع من حسابك هنا خلال آخر ساعة.")
    previous, current, revision = row
    if normalize_discord_name(previous) != previous:
        raise Notice("الاسم السابق يحتاج استعادة يدوية للحفاظ على كتابته الأصلية.")
    step = {"tool":"rename_channel", "arguments":{"channel_id":str(channel_id), "name":previous}}
    await runtime.validate_action_policy(bot, guild, actor, source, step, config)
    target = await guild.fetch_channel(channel_id)
    if (target.guild.id != guild.id or target.id != channel_id or target.name != current
            or not target.permissions_for(actor).view_channel):
        raise AccessDenied("changed_channel")
    return dict(step=step, current=current, revision=revision)


async def restore(bot, guild, source, actor, state):
    import prime_ai_runtime as runtime
    from .agent_tools import matches_result
    step = state["step"]
    cid = int(step["arguments"]["channel_id"])
    # Claim before Discord I/O. An ambiguous result must not be retried automatically.
    async with database.connect() as db:
        cur = await db.execute("""DELETE FROM p1_last_rename WHERE guild=? AND source=? AND actor=?
            AND channel=? AND revision=? AND expires>?""",
            (guild.id, source.id, actor.id, cid, state["revision"], int(time.time())))
        await db.commit()
        if cur.rowcount != 1:
            raise AccessDenied("stale_undo")
    result = await runtime.execute_tool(bot, guild, actor, source, step, restore_name_from=state["current"])
    if not matches_result(step, result):
        raise RuntimeError("rename_not_confirmed")
    return "تم استرجاع اسم القناة السابق."
