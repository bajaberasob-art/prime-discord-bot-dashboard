"""Guild-scoped member reputation ledger for PRIME.

Reputation is an explicit, staff-awarded signal. It is not inferred from message
volume, roles, or private moderation data. Every adjustment is reasoned, immutable,
idempotent, and committed with the current score in one SQLite transaction.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import aiosqlite
from database import connect

logger = logging.getLogger(__name__)
MIN_DELTA = -1000
MAX_DELTA = 1000
MIN_SCORE = -10000
MAX_SCORE = 10000


class ReputationError(ValueError):
    pass


async def ensure_schema() -> None:
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_member_reputation (
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                score INTEGER NOT NULL DEFAULT 0
                    CHECK(score BETWEEN -10000 AND 10000),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (guild_id, user_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_member_reputation_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                actor_id INTEGER NOT NULL,
                delta INTEGER NOT NULL CHECK(delta BETWEEN -1000 AND 1000 AND delta != 0),
                score_after INTEGER NOT NULL CHECK(score_after BETWEEN -10000 AND 10000),
                reason TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(guild_id, idempotency_key)
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_prime_reputation_leaderboard
            ON prime_member_reputation(guild_id, score DESC, updated_at DESC)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_prime_reputation_history
            ON prime_member_reputation_events(guild_id, user_id, id DESC)
        """)
        await db.commit()


def _validate(guild_id: int, user_id: int, actor_id: int, delta: int,
              reason: str, idempotency_key: str) -> tuple[int, int, int, int, str, str]:
    try:
        gid, uid, aid = int(guild_id), int(user_id), int(actor_id)
        raw_delta = str(delta).strip()
        if isinstance(delta, bool) or not re.fullmatch(r"[+-]?[0-9]+", raw_delta):
            raise ValueError
        change = int(raw_delta)
    except (TypeError, ValueError, OverflowError):
        raise ReputationError("بيانات تعديل السمعة غير صالحة.") from None
    if min(gid, uid, aid) <= 0:
        raise ReputationError("معرّفات السيرفر والأعضاء غير صالحة.")
    if change == 0 or not MIN_DELTA <= change <= MAX_DELTA:
        raise ReputationError("قيمة التعديل يجب أن تكون بين -1000 و1000 ولا تساوي صفراً.")
    clean_reason = str(reason or "").strip()
    if not 4 <= len(clean_reason) <= 300:
        raise ReputationError("اكتب سبباً واضحاً بين 4 و300 حرف.")
    key = str(idempotency_key or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._:-]{8,100}", key):
        raise ReputationError("مفتاح العملية غير صالح؛ أعد المحاولة.")
    return gid, uid, aid, change, clean_reason, key


async def adjust_reputation(guild_id: int, user_id: int, actor_id: int, delta: int,
                            reason: str, idempotency_key: str) -> dict[str, Any]:
    gid, uid, aid, change, clean_reason, key = _validate(
        guild_id, user_id, actor_id, delta, reason, idempotency_key
    )
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """SELECT id, user_id, actor_id, delta, score_after, reason, created_at
                   FROM prime_member_reputation_events
                   WHERE guild_id = ? AND idempotency_key = ?""",
                (gid, key),
            ) as cursor:
                previous = await cursor.fetchone()
            if previous:
                if (
                    int(previous["user_id"]) != uid
                    or int(previous["actor_id"]) != aid
                    or int(previous["delta"]) != change
                    or str(previous["reason"]) != clean_reason
                ):
                    raise ReputationError("مفتاح العملية مستخدم لعملية مختلفة.")
                await db.commit()
                return {**dict(previous), "duplicate": True}
            await db.execute(
                """INSERT INTO prime_member_reputation(guild_id, user_id, score)
                   VALUES (?, ?, 0) ON CONFLICT(guild_id, user_id) DO NOTHING""",
                (gid, uid),
            )
            async with db.execute(
                "SELECT score FROM prime_member_reputation WHERE guild_id = ? AND user_id = ?",
                (gid, uid),
            ) as cursor:
                current = int((await cursor.fetchone())["score"])
            updated = current + change
            if not MIN_SCORE <= updated <= MAX_SCORE:
                raise ReputationError("سيؤدي التعديل إلى تجاوز حدود السمعة المسموحة.")
            await db.execute(
                """UPDATE prime_member_reputation
                   SET score = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE guild_id = ? AND user_id = ?""",
                (updated, gid, uid),
            )
            cursor = await db.execute(
                """INSERT INTO prime_member_reputation_events
                   (guild_id, user_id, actor_id, delta, score_after, reason, idempotency_key)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (gid, uid, aid, change, updated, clean_reason, key),
            )
            event_id = int(cursor.lastrowid)
            await cursor.close()
            await db.commit()
            return {
                "id": event_id, "guild_id": gid, "user_id": uid, "actor_id": aid,
                "delta": change, "score_after": updated, "reason": clean_reason,
                "duplicate": False,
            }
        except Exception:
            await db.rollback()
            raise


async def get_reputation(guild_id: int, user_id: int) -> dict[str, Any]:
    gid, uid = int(guild_id), int(user_id)
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT score, updated_at FROM prime_member_reputation
               WHERE guild_id = ? AND user_id = ?""", (gid, uid)
        ) as cursor:
            row = await cursor.fetchone()
        async with db.execute(
            """SELECT id, actor_id, delta, score_after, reason, created_at
               FROM prime_member_reputation_events
               WHERE guild_id = ? AND user_id = ?
               ORDER BY id DESC LIMIT 20""", (gid, uid)
        ) as cursor:
            events = [dict(item) for item in await cursor.fetchall()]
    return {"user_id": uid, "score": int(row["score"]) if row else 0,
            "updated_at": row["updated_at"] if row else None, "history": events}


async def get_leaderboard(guild_id: int, limit: int = 20) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 50))
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT user_id, score, updated_at FROM prime_member_reputation
               WHERE guild_id = ? AND score != 0
               ORDER BY score DESC, updated_at ASC, user_id ASC LIMIT ?""",
            (int(guild_id), safe_limit),
        ) as cursor:
            return [dict(row) for row in await cursor.fetchall()]
