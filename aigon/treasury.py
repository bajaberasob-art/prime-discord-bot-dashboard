"""Guild treasury operations and one-time level missions using the existing wallet."""
import aiosqlite

import database
from .store import ShopError, one

SCHEMA = """
CREATE TABLE IF NOT EXISTS aigon_treasuries(
    guild INTEGER PRIMARY KEY, balance INTEGER NOT NULL CHECK(balance>=0));
CREATE TABLE IF NOT EXISTS aigon_treasury_moves(
    id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, actor INTEGER NOT NULL,
    member INTEGER NOT NULL, amount INTEGER NOT NULL, kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aigon_missions(
    id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, track TEXT NOT NULL,
    level INTEGER NOT NULL, reward INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS aigon_mission_claims(
    guild INTEGER NOT NULL, mission INTEGER NOT NULL, member INTEGER NOT NULL,
    PRIMARY KEY(guild,mission,member));
"""


async def balance(guild):
    async with database.connect() as db:
        row = await one(db, "SELECT balance FROM aigon_treasuries WHERE guild=?", (guild,))
        return row[0] if row else 0


async def _move(db, tx, guild, actor, member, amount, kind):
    if type(amount) is not int or not 1 <= amount <= 1_000_000_000:
        raise ShopError("المبلغ بين 1 ومليار آيغون.")
    row = await db.execute("INSERT OR IGNORE INTO aigon_treasury_moves VALUES(?,?,?,?,?,?)",
                           (tx, guild, actor, member, amount, kind))
    if not row.rowcount:
        raise ShopError("سبق تنفيذ هذا الطلب.")
    if kind == "aigon_fund":
        row = await db.execute("UPDATE users SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",
                               (amount, guild, member, amount))
        if not row.rowcount:
            raise ShopError("محفظتك لا تكفي.")
        await db.execute("""INSERT INTO aigon_treasuries(guild,balance) VALUES(?,?)
                            ON CONFLICT(guild) DO UPDATE SET balance=balance+excluded.balance""", (guild,amount))
    else:
        row = await db.execute("UPDATE aigon_treasuries SET balance=balance-? WHERE guild=? AND balance>=?",
                               (amount,guild,amount))
        if not row.rowcount:
            raise ShopError("رصيد الخزينة ما يكفي. تقدر تعيد المحاولة بعد تمويلها.")
        await db.execute("""INSERT INTO users(guild_id,user_id,balance) VALUES(?,?,?)
                           ON CONFLICT(guild_id,user_id) DO UPDATE SET balance=balance+excluded.balance""",
                         (guild,member,amount))
    await db.execute("INSERT INTO economy_transactions(guild_id,from_user_id,to_user_id,amount,kind) VALUES(?,?,?,?,?)",
                     (guild, member if kind=="aigon_fund" else None, None if kind=="aigon_fund" else member, amount, kind))


async def move(tx, guild, actor, member, amount, deposit):
    if deposit and actor != member:
        raise ShopError("تمويل الخزينة يكون من محفظتك.")
    async with database.connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        await _move(db, tx, guild, actor, member, amount, "aigon_fund" if deposit else "aigon_reward")
        await db.commit()


async def create(guild, mission_id, track, level, reward):
    if track not in ("text", "voice") or not 1 <= level <= 10000 or not 1 <= reward <= 1_000_000_000:
        raise ShopError("راجع نوع المستوى والهدف والمكافأة.")
    async with database.connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        count, = await one(db, "SELECT COUNT(*) FROM aigon_missions WHERE guild=? AND active=1", (guild,))
        if count >= 20:
            raise ShopError("الحد 20 مهمة نشطة.")
        await db.execute("INSERT INTO aigon_missions(id,guild,track,level,reward) VALUES(?,?,?,?,?)",
                         (mission_id,guild,track,level,reward))
        await db.commit()


async def missions(guild):
    async with database.connect(aiosqlite.Row) as db:
        return await db.execute_fetchall("SELECT * FROM aigon_missions WHERE guild=? AND active=1 ORDER BY id DESC", (guild,))


async def stop(guild, mission):
    async with database.connect() as db:
        row = await db.execute("UPDATE aigon_missions SET active=0 WHERE guild=? AND id=? AND active=1", (guild,mission))
        if not row.rowcount:
            raise ShopError("المهمة غير نشطة في هذا السيرفر.")
        await db.commit()


async def claim(tx, guild, member, mission):
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        row = await one(db, "SELECT * FROM aigon_missions WHERE guild=? AND id=? AND active=1", (guild,mission))
        if not row:
            raise ShopError("المهمة غير نشطة في هذا السيرفر.")
        levels = await one(db,"SELECT text_level,voice_level FROM user_levels WHERE guild_id=? AND user_id=?", (guild,member))
        if not levels or (levels[row["track"]+"_level"] or 0) < row["level"]:
            raise ShopError("ما وصلت للمستوى المطلوب.")
        claimed = await db.execute("INSERT OR IGNORE INTO aigon_mission_claims VALUES(?,?,?)", (guild,mission,member))
        if not claimed.rowcount:
            raise ShopError("استلمت مكافأة هذه المهمة سابقًا.")
        await _move(db, tx, guild, member, member, row["reward"], "aigon_mission")
        await db.commit()
        return row["reward"]
