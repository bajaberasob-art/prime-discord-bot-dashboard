"""Durable arcade lobby domain. Independent of Discord rendering."""
from __future__ import annotations

import json
import secrets
import aiosqlite
from database import connect

async def ensure_lobby_schema():
    async with connect() as db:
        await db.execute("""
        CREATE TABLE IF NOT EXISTS prime_arcade_lobbies (
            id TEXT PRIMARY KEY, guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL, host_id INTEGER NOT NULL,
            game_key TEXT NOT NULL, capacity INTEGER NOT NULL,
            players_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
            version INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_arcade_lobbies_guild ON prime_arcade_lobbies(guild_id,status)")
        await db.commit()

def decode(row):
    if row is None:
        return None
    result = dict(row)
    result["players"] = json.loads(result.pop("players_json"))
    return result

async def create_lobby(guild_id, channel_id, host_id, game_key, capacity):
    if not 2 <= capacity <= 25 or min(guild_id, channel_id, host_id) <= 0 or not game_key:
        raise ValueError("invalid_lobby")
    lobby_id = secrets.token_hex(12)
    async with connect() as db:
        await db.execute(
            "INSERT INTO prime_arcade_lobbies(id,guild_id,channel_id,host_id,game_key,capacity,players_json) VALUES(?,?,?,?,?,?,?)",
            (lobby_id,guild_id,channel_id,host_id,game_key,capacity,json.dumps([host_id])))
        await db.commit()
    return await get_lobby(lobby_id)

async def get_lobby(lobby_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT * FROM prime_arcade_lobbies WHERE id=?", (lobby_id,)) as cur:
            return decode(await cur.fetchone())

async def change_membership(lobby_id, guild_id, actor_id, action):
    """Serialize membership changes; never allow cross-guild mutation."""
    if actor_id <= 0 or action not in {"join","leave","cancel"}:
        raise ValueError("invalid_action")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT * FROM prime_arcade_lobbies WHERE id=? AND guild_id=?", (lobby_id,guild_id)) as cur:
            lobby = decode(await cur.fetchone())
        if not lobby or lobby["status"] != "waiting":
            raise ValueError("lobby_unavailable")
        players = lobby["players"]
        status = lobby["status"]
        if action == "join":
            if actor_id in players:
                return lobby
            if len(players) >= lobby["capacity"]:
                raise ValueError("lobby_full")
            players.append(actor_id)
        elif action == "leave":
            if actor_id == lobby["host_id"]:
                raise ValueError("host_must_cancel")
            if actor_id not in players:
                return lobby
            players.remove(actor_id)
        elif action == "cancel":
            if actor_id != lobby["host_id"]:
                raise ValueError("host_only")
            status = "cancelled"
        await db.execute("UPDATE prime_arcade_lobbies SET players_json=?,status=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?", (json.dumps(players),status,lobby_id))
        await db.commit()
    return await get_lobby(lobby_id)
