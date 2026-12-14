"""Durable guild scoped operations. Never perform Discord I/O inside a transaction."""

import json
import time
from contextlib import asynccontextmanager
import aiosqlite
from database import connect


async def install():
    async with connect() as db:
        await db.execute("""CREATE TABLE IF NOT EXISTS prime_community_state(
            guild_id INTEGER NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL,
            payload TEXT NOT NULL, stamp INTEGER NOT NULL,
            PRIMARY KEY(guild_id,kind,ref))""")
        await db.execute("""CREATE INDEX IF NOT EXISTS community_recent
            ON prime_community_state(guild_id,kind,stamp DESC)""")
        await db.commit()


class Store:
    def __init__(self, db, guild):
        self.db, self.guild = db, int(guild)

    async def rows(self, sql, *params):
        async with self.db.execute(sql, params) as cur:
            return [dict(row) for row in await cur.fetchall()]

    async def get(self, kind, key=0, default=None):
        rows = await self.rows(
            "SELECT payload FROM prime_community_state WHERE guild_id=? AND kind=? AND ref=?",
            self.guild,
            kind,
            str(key),
        )
        return json.loads(rows[0]["payload"]) if rows else default

    async def items(self, kind, limit=100):
        rows = await self.rows(
            """SELECT ref,payload FROM prime_community_state
            WHERE guild_id=? AND kind=? ORDER BY stamp DESC,ref DESC LIMIT ?""",
            self.guild,
            kind,
            limit,
        )
        return {r["ref"]: json.loads(r["payload"]) for r in rows}

    async def put(self, kind, key, value):
        await self.db.execute(
            """INSERT INTO prime_community_state VALUES(?,?,?,?,?)
            ON CONFLICT(guild_id,kind,ref) DO UPDATE SET payload=excluded.payload,stamp=excluded.stamp""",
            (
                self.guild,
                kind,
                str(key),
                json.dumps(value, ensure_ascii=False),
                time.time_ns(),
            ),
        )

    async def drop(self, kind, key):
        await self.db.execute(
            "DELETE FROM prime_community_state WHERE guild_id=? AND kind=? AND ref=?",
            (self.guild, kind, str(key)),
        )

    async def money(self, user, delta, actor, action, detail):
        if not delta:
            return
        await self.db.execute(
            "INSERT OR IGNORE INTO users(user_id,guild_id) VALUES(?,?)",
            (user, self.guild),
        )
        result = await self.db.execute(
            """UPDATE users SET balance=balance+?
            WHERE guild_id=? AND user_id=? AND balance+?>=0""",
            (delta, self.guild, user, delta),
        )
        if result.rowcount != 1:
            raise ValueError("رصيد المحفظة غير كافٍ")
        await self.db.execute(
            """INSERT INTO economy_audit_logs
            (guild_id,user_id,actor_id,action,wallet_delta,details) VALUES(?,?,?,?,?,?)""",
            (self.guild, user, actor, action, delta, str(detail)),
        )


@asynccontextmanager
async def transaction(guild, write=False):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield Store(db, guild)
            await db.commit()
        except BaseException:
            await db.rollback()
            raise


def require(condition, reason="راجع البيانات المدخلة"):
    if not condition:
        raise ValueError(reason)


def number(s, maximum=1000000, minimum=1):
    require(str(s).isdigit() and minimum <= int(s) <= maximum)
    return int(s)


def clean(s, size=80):
    require(
        isinstance(s, str)
        and 0 < len(s.strip()) <= size
        and not any(ord(c) < 32 for c in s)
    )
    return s.strip()
