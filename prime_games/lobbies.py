"""Persistent arcade rooms; match creation and roster transitions are atomic."""
from __future__ import annotations

import json
import hashlib
import hmac
import secrets

import aiosqlite
from database import connect
from prime_games.engine import get_session
from prime_games.registry import registry
from prime_games.arcade_settings import is_enabled

LOBBY_IDLE_HOURS = 24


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
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            message_id INTEGER NOT NULL DEFAULT 0,
            session_id INTEGER,
            invite_digest TEXT NOT NULL DEFAULT ''
        )""")
        async with db.execute("PRAGMA table_info(prime_arcade_lobbies)") as cur:
            columns = {row[1] for row in await cur.fetchall()}
        if "message_id" not in columns:
            await db.execute("ALTER TABLE prime_arcade_lobbies ADD COLUMN message_id INTEGER NOT NULL DEFAULT 0")
        if "session_id" not in columns:
            await db.execute("ALTER TABLE prime_arcade_lobbies ADD COLUMN session_id INTEGER")
        if "invite_digest" not in columns:
            await db.execute("ALTER TABLE prime_arcade_lobbies ADD COLUMN invite_digest TEXT NOT NULL DEFAULT ''")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_arcade_lobbies_guild ON prime_arcade_lobbies(guild_id,status)")
        await db.commit()


def decode(row):
    if row is None:
        return None
    result = dict(row)
    result["players"] = json.loads(result.pop("players_json"))
    result["locked"] = bool(result.pop("invite_digest", ""))
    return result


def invite_code():
    return secrets.token_urlsafe(18)


def _digest(lobby_id, code):
    return hashlib.sha256(f'{lobby_id}:{code}'.encode()).hexdigest()


async def create_lobby(guild_id, channel_id, host_id, game_key, capacity, *, code=None):
    game = registry.get(game_key)
    if not max(2, game.min_players) <= capacity <= min(25, game.max_players) or min(guild_id, channel_id, host_id) <= 0:
        raise ValueError("invalid_lobby")
    lobby_id = secrets.token_hex(12)
    if code is not None and (not isinstance(code,str) or not 20 <= len(code) <= 100):
        raise ValueError('invalid_invite')
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        if not await is_enabled(db,guild_id,game.key):
            raise ValueError("game_disabled")
        await db.execute(
            "INSERT INTO prime_arcade_lobbies(id,guild_id,channel_id,host_id,game_key,capacity,players_json,invite_digest) VALUES(?,?,?,?,?,?,?,?)",
            (lobby_id,guild_id,channel_id,host_id,game.key,capacity,json.dumps([host_id]),_digest(lobby_id,code) if code else ""))
        await db.commit()
    return await get_lobby(lobby_id)


async def get_lobby(lobby_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT * FROM prime_arcade_lobbies WHERE id=?", (lobby_id,)) as cur:
            return decode(await cur.fetchone())


async def bind_lobby_message(lobby_id, guild_id, message_id):
    if message_id <= 0:
        raise ValueError("invalid_message")
    async with connect() as db:
        cur = await db.execute(
            "UPDATE prime_arcade_lobbies SET message_id=? WHERE id=? AND guild_id=? AND status='waiting' AND message_id=0",
            (message_id, lobby_id, guild_id))
        await db.commit()
        return cur.rowcount == 1


async def list_lobbies(guild_id=None, *, include_started=False):
    """Return only published rooms; started rows are recoverable while matches live."""
    query = """
        SELECT l.* FROM prime_arcade_lobbies l
        WHERE l.message_id > 0 AND
          ((l.status='waiting' AND l.updated_at >= datetime('now', '-24 hours'))
    """
    if include_started:
        query += " OR (l.status='started' AND EXISTS (SELECT 1 FROM prime_game_sessions s WHERE s.id=l.session_id AND s.status='active'))"
    query += ")"
    params = []
    if guild_id is not None:
        query += " AND l.guild_id=?"
        params.append(guild_id)
    query += " ORDER BY l.created_at DESC"
    async with connect(aiosqlite.Row) as db:
        async with db.execute(query, params) as cur:
            return [decode(row) for row in await cur.fetchall()]


async def _room_in_transaction(db, lobby_id, guild_id):
    async with db.execute(
        "SELECT *, updated_at < datetime('now', '-24 hours') AS expired FROM prime_arcade_lobbies WHERE id=? AND guild_id=?",
        (lobby_id, guild_id)) as cur:
        return decode(await cur.fetchone())


async def change_membership(lobby_id, guild_id, actor_id, action, *, message_id=None, code=None):
    """Serialize membership changes and reject cross-guild or wrong-message actions."""
    if actor_id <= 0 or action not in {"join","leave","cancel"}:
        raise ValueError("invalid_action")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        lobby = await _room_in_transaction(db, lobby_id, guild_id)
        if not lobby or lobby["status"] != "waiting" or lobby["expired"]:
            raise ValueError("lobby_unavailable")
        if message_id is not None and lobby["message_id"] != message_id:
            raise ValueError("lobby_unavailable")
        players = lobby["players"]
        status = lobby["status"]
        if action == "join":
            if actor_id in players:
                return lobby
            if lobby["locked"]:
                async with db.execute("SELECT invite_digest FROM prime_arcade_lobbies WHERE id=?",(lobby_id,)) as cur:
                    stored=(await cur.fetchone())[0]
                if not isinstance(code,str) or len(code)>100 or not hmac.compare_digest(stored,_digest(lobby_id,code)):
                    raise ValueError("invite_required")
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


async def start_lobby(lobby_id, guild_id, actor_id, message_id):
    """Atomically bind one existing-engine match to the lobby's public message.

    Retrying after a failed Discord edit returns the same session, never a
    second match. The caller can republish the current board on that message.
    """
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        lobby = await _room_in_transaction(db, lobby_id, guild_id)
        if not lobby or lobby["message_id"] <= 0 or lobby["message_id"] != message_id:
            raise ValueError("lobby_unavailable")
        if actor_id != lobby["host_id"]:
            raise ValueError("host_only")
        if lobby["status"] == "started":
            session_id = lobby["session_id"]
        else:
            if lobby["status"] != "waiting" or lobby["expired"]:
                raise ValueError("lobby_unavailable")
            game = registry.get(lobby["game_key"])
            if not await is_enabled(db,guild_id,game.key):
                raise ValueError("game_disabled")
            players = lobby["players"]
            if not game.min_players <= len(players) <= game.max_players:
                raise ValueError("not_enough_players")
            if game.key == "xo":
                from prime_games.xo_tactical import initial_state
                state = initial_state("tactical")
            else:
                from prime_games.classic_v2 import local_state
                state = local_state(game, players)
            cur = await db.execute("""
                INSERT INTO prime_game_sessions
                    (guild_id,channel_id,message_id,game_key,players_json,state_json,current_player_id,status)
                VALUES (?,?,?,?,?,?,?,'active')
                """, (guild_id,lobby["channel_id"],message_id,game.key,
                      json.dumps(players),json.dumps(state),players[0]))
            session_id = int(cur.lastrowid)
            await db.execute("UPDATE prime_arcade_lobbies SET status='started',session_id=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?", (session_id,lobby_id))
        await db.commit()
    session = await get_session(session_id)
    if session is None:
        raise ValueError("session_unavailable")
    return session


async def close_lobby_as_manager(lobby_id, guild_id):
    """Guild-scoped admin closure; never cancels an already started match."""
    async with connect() as db:
        cur = await db.execute("UPDATE prime_arcade_lobbies SET status='cancelled',version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND guild_id=? AND status='waiting'", (lobby_id,guild_id))
        await db.commit()
        return cur.rowcount == 1


async def quick_join(guild_id,channel_id,actor_id,game_key):
    """Join the oldest eligible public room in the current channel atomically."""
    game=registry.get(game_key)
    if min(guild_id,channel_id,actor_id)<=0:
        raise ValueError("invalid_player")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        if not await is_enabled(db,guild_id,game.key):
            raise ValueError("game_disabled")
        async with db.execute("""
            SELECT * FROM prime_arcade_lobbies
            WHERE guild_id=? AND channel_id=? AND game_key=?
              AND status='waiting' AND message_id>0 AND invite_digest=''
              AND updated_at >= datetime('now','-24 hours')
            ORDER BY created_at,id
        """,(guild_id,channel_id,game.key)) as cur:
            rooms=[decode(row) for row in await cur.fetchall()]
        # Resume an existing room instead of silently adding duplicate seats.
        for room in rooms:
            if actor_id in room["players"]:
                return room
        for room in rooms:
            if len(room["players"])>=room["capacity"]:
                continue
            room["players"].append(actor_id)
            await db.execute("""
                UPDATE prime_arcade_lobbies
                SET players_json=?,version=version+1,updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND status='waiting'
            """,(json.dumps(room["players"]),room["id"]))
            await db.commit()
            return room
    return None
