"""Opt-in cross-guild unranked games. No chat, guild names, or wallet writes."""
from __future__ import annotations
import json
import secrets
import aiosqlite
from database import connect
from prime_games.registry import registry
from prime_games.arcade_settings import is_enabled

WORLD_GAMES={"xo","connect4"}


async def ensure_world_schema(db):
    await db.execute("""
      CREATE TABLE IF NOT EXISTS prime_arcade_world_policy(
        guild_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL DEFAULT 0)
    """)
    await db.execute("""
      CREATE TABLE IF NOT EXISTS prime_arcade_world_queue(
        user_id INTEGER PRIMARY KEY,guild_id INTEGER NOT NULL,game_key TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)
    """)
    await db.execute("""
      CREATE TABLE IF NOT EXISTS prime_arcade_world_matches(
        id TEXT PRIMARY KEY,game_key TEXT NOT NULL,
        player_one INTEGER NOT NULL,player_two INTEGER NOT NULL,
        guild_one INTEGER NOT NULL,guild_two INTEGER NOT NULL,
        state_json TEXT NOT NULL,current_player_id INTEGER,
        status TEXT NOT NULL DEFAULT 'active',winner_id INTEGER,
        version INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)
    """)
    await db.execute("CREATE INDEX IF NOT EXISTS idx_world_matches_players ON prime_arcade_world_matches(player_one,player_two,status)")
    await db.execute("""
      CREATE TABLE IF NOT EXISTS prime_arcade_world_alias(
        user_id INTEGER PRIMARY KEY,alias TEXT UNIQUE NOT NULL,public_rank INTEGER NOT NULL DEFAULT 0)
    """)


async def _enabled(db,guild_id):
    async with db.execute("SELECT enabled FROM prime_arcade_world_policy WHERE guild_id=?",(guild_id,)) as cur:
        row=await cur.fetchone()
    return bool(row and row[0])


async def world_enabled(guild_id):
    async with connect() as db:
        return await _enabled(db,guild_id)


async def set_world_enabled(guild_id,enabled):
    if type(enabled) is not bool:
        raise ValueError("invalid_policy")
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("INSERT INTO prime_arcade_world_policy(guild_id,enabled) VALUES(?,?) ON CONFLICT(guild_id) DO UPDATE SET enabled=excluded.enabled",(guild_id,int(enabled)))
        if not enabled:
            await db.execute("DELETE FROM prime_arcade_world_queue WHERE guild_id=?",(guild_id,))
        await db.commit()


def _decode(row):
    if not row:
        return None
    match=dict(row)
    match["state"]=json.loads(match.pop("state_json"))
    return match


async def _expire(db):
    await db.execute("DELETE FROM prime_arcade_world_queue WHERE created_at<datetime('now','-15 minutes')")
    await db.execute("UPDATE prime_arcade_world_matches SET status='cancelled',version=version+1 WHERE status='active' AND updated_at<datetime('now','-24 hours')")


async def _active(db,user_id):
    async with db.execute("SELECT * FROM prime_arcade_world_matches WHERE status='active' AND (player_one=? OR player_two=?) ORDER BY updated_at DESC LIMIT 1",(user_id,user_id)) as cur:
        return _decode(await cur.fetchone())


def _belongs(match,guild_id,user_id):
    return (match["player_one"]==user_id and match["guild_one"]==guild_id) or (match["player_two"]==user_id and match["guild_two"]==guild_id)


async def find_world_match(guild_id,user_id,game_key):
    if game_key not in WORLD_GAMES or min(guild_id,user_id)<=0:
        raise ValueError("invalid_game")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _expire(db)
        active=await _active(db,user_id)
        if active:
            if not _belongs(active,guild_id,user_id):
                raise ValueError("other_guild_match")
            await db.commit()
            return {"status":"matched","match":active}
        if not await _enabled(db,guild_id) or not await is_enabled(db,guild_id,game_key):
            raise ValueError("world_disabled")
        async with db.execute("""
          SELECT q.* FROM prime_arcade_world_queue q
          JOIN prime_arcade_world_policy p ON p.guild_id=q.guild_id AND p.enabled=1
          LEFT JOIN prime_arcade_game_settings s ON s.guild_id=q.guild_id AND s.game_key=q.game_key
          WHERE q.game_key=? AND q.guild_id!=? AND q.user_id!=?
            AND COALESCE(s.enabled,1)=1
            AND NOT EXISTS(SELECT 1 FROM prime_arcade_world_matches m WHERE m.status='active' AND (m.player_one=q.user_id OR m.player_two=q.user_id))
          ORDER BY q.created_at,q.user_id LIMIT 1
        """,(game_key,guild_id,user_id)) as cur:
            opponent=await cur.fetchone()
        if opponent is None:
            await db.execute("INSERT INTO prime_arcade_world_queue(user_id,guild_id,game_key) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET guild_id=excluded.guild_id,game_key=excluded.game_key,created_at=CURRENT_TIMESTAMP",(user_id,guild_id,game_key))
            await db.commit()
            return {"status":"waiting"}
        players=[int(opponent["user_id"]),user_id]
        match_id=secrets.token_hex(12)
        game=registry.get(game_key)
        await db.execute("""
          INSERT INTO prime_arcade_world_matches(id,game_key,player_one,player_two,guild_one,guild_two,state_json,current_player_id)
          VALUES(?,?,?,?,?,?,?,?)
        """,(match_id,game_key,players[0],players[1],int(opponent["guild_id"]),guild_id,json.dumps(game.initial_state(players)),players[0]))
        await db.execute("DELETE FROM prime_arcade_world_queue WHERE user_id IN (?,?)",tuple(players))
        match=await _active(db,user_id)
        await db.commit()
        return {"status":"matched","match":match}


async def world_status(guild_id,user_id,match_id=None):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _expire(db)
        if match_id:
            async with db.execute("SELECT * FROM prime_arcade_world_matches WHERE id=?",(match_id,)) as cur:
                match=_decode(await cur.fetchone())
        else:
            match=await _active(db,user_id)
        if match:
            if not _belongs(match,guild_id,user_id):
                raise ValueError("not_a_player")
            await db.commit()
            return {"status":"matched","match":match}
        async with db.execute("SELECT 1 FROM prime_arcade_world_queue WHERE user_id=? AND guild_id=?",(user_id,guild_id)) as cur:
            waiting=bool(await cur.fetchone())
        await db.commit()
        return {"status":"waiting" if waiting else "idle"}


async def world_move(match_id,guild_id,user_id,expected_version,action):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _expire(db)
        async with db.execute("SELECT * FROM prime_arcade_world_matches WHERE id=?",(match_id,)) as cur:
            match=_decode(await cur.fetchone())
        if not match or not _belongs(match,guild_id,user_id):
            raise ValueError("not_a_player")
        if match["status"]!="active":
            raise ValueError("finished")
        if match["version"]!=expected_version:
            raise ValueError("stale")
        if match["current_player_id"]!=user_id:
            raise ValueError("not_your_turn")
        players=[match["player_one"],match["player_two"]]
        transition=registry.get(match["game_key"]).reduce_action(match["state"],players,user_id,action)
        status="finished" if transition.winner_id is not None or transition.is_draw else "active"
        await db.execute("UPDATE prime_arcade_world_matches SET state_json=?,current_player_id=?,status=?,winner_id=?,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=?",
            (json.dumps(transition.state),transition.next_player_id,status,transition.winner_id,match_id,expected_version))
        await db.commit()
    return await world_status(guild_id,user_id,match_id)


async def leave_world(guild_id,user_id):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("DELETE FROM prime_arcade_world_queue WHERE user_id=? AND guild_id=?",(user_id,guild_id))
        match=await _active(db,user_id)
        if match and _belongs(match,guild_id,user_id):
            await db.execute("UPDATE prime_arcade_world_matches SET status='cancelled',current_player_id=NULL,version=version+1,updated_at=CURRENT_TIMESTAMP WHERE id=?",(match["id"],))
        await db.commit()


async def set_rank_visibility(user_id,enabled):
    if type(enabled) is not bool:
        raise ValueError("invalid_policy")
    async with connect() as db:
        await db.execute("INSERT INTO prime_arcade_world_alias(user_id,alias,public_rank) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET public_rank=excluded.public_rank",(user_id,"ACE-"+secrets.token_hex(6).upper(),int(enabled)))
        await db.commit()


async def monthly_world_rank():
    """Only consenting users' generated aliases; no Discord IDs or guild IDs."""
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""
          SELECT a.alias,COUNT(*) AS wins FROM prime_arcade_world_matches m
          JOIN prime_arcade_world_alias a ON a.user_id=m.winner_id AND a.public_rank=1
          WHERE m.status='finished' AND m.updated_at>=datetime('now','start of month')
          GROUP BY a.alias ORDER BY wins DESC,a.alias LIMIT 10
        """) as cur:
            return [dict(row) for row in await cur.fetchall()]
