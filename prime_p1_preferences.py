"""Consent-based, minimal P1 response preferences with a fixed retention period."""
import time
import database
from prime_p1_local import normalize

_FORMATS = {"نص": "text", "صورة": "image", "امبد": "embed"}
RETENTION = 30 * 86400


def parse_preference(prompt):
    value = normalize(prompt)
    if value == "انس تفضيلاتي":
        return ("delete", None)
    if value == "تفضيلاتي":
        return ("read", None)
    for phrase, style in _FORMATS.items():
        if value == "تذكر اني افضل " + phrase:
            return ("set", style)
    return None


async def _schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_p1_preferences (
        guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, style TEXT NOT NULL,
        expires INTEGER NOT NULL, PRIMARY KEY(guild_id,user_id))""")


async def save(guild_id, user_id, style, now=None):
    if style not in _FORMATS.values():
        raise ValueError("invalid_preference")
    now = int(time.time() if now is None else now)
    async with database.connect() as db:
        await _schema(db)
        await db.execute("""INSERT INTO prime_p1_preferences(guild_id,user_id,style,expires)
            VALUES(?,?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET style=excluded.style,expires=excluded.expires""",
            (int(guild_id), int(user_id), style, now + RETENTION))
        await db.commit()


async def get(guild_id, user_id, now=None):
    now = int(time.time() if now is None else now)
    async with database.connect() as db:
        await _schema(db)
        async with db.execute("SELECT style FROM prime_p1_preferences WHERE guild_id=? AND user_id=? AND expires>?",
            (int(guild_id), int(user_id), now)) as cur:
            row = await cur.fetchone()
        return row[0] if row else None


async def delete(guild_id, user_id):
    async with database.connect() as db:
        await _schema(db)
        await db.execute("DELETE FROM prime_p1_preferences WHERE guild_id=? AND user_id=?", (int(guild_id), int(user_id)))
        await db.commit()


async def prune(guild_id, *, enabled, now=None):
    now = int(time.time() if now is None else now)
    async with database.connect() as db:
        await _schema(db)
        if enabled:
            await db.execute("DELETE FROM prime_p1_preferences WHERE guild_id=? AND expires<=?", (int(guild_id), now))
        else:
            await db.execute("DELETE FROM prime_p1_preferences WHERE guild_id=?", (int(guild_id),))
        await db.commit()


async def handle(router, message, request, settings):
    kind, style = request
    guild_id, user_id = message.guild.id, message.author.id
    if kind == "delete":
        await delete(guild_id, user_id)
        await router.reply(message, "حذفت تفضيل عرض إجاباتك المحلية.")
        return
    if not settings.get("local_preferences", False):
        await router.reply(message, "حفظ التفضيلات الشخصية متوقف من إعدادات السيرفر.")
        return
    if kind == "set":
        await save(guild_id, user_id, style)
        await router.reply(message, "حفظت اختيارك لطريقة عرض الإجابة لمدة 30 يوماً. احذفه بقول: P1 انس تفضيلاتي.")
    elif kind == "read":
        current = await get(guild_id, user_id)
        text = next((key for key, val in _FORMATS.items() if val == current), "إعداد السيرفر الافتراضي")
        await router.reply(message, "تفضيل عرض إجاباتك: " + text)
