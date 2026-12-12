"""Link Arcade duels to PRIME's existing persisted knockout brackets."""
import json
import aiosqlite
from database import connect,_create_next_tournament_round
from prime_games.registry import registry
from prime_games.arcade_settings import is_enabled


async def ensure_tournament_link_schema(db):
    await db.execute("""
      CREATE TABLE IF NOT EXISTS prime_arcade_tournament_links(
        session_id INTEGER PRIMARY KEY,bracket_match_id INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)
    """)
    await db.execute("CREATE INDEX IF NOT EXISTS idx_arcade_bracket_link ON prime_arcade_tournament_links(bracket_match_id)")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_tournament_auto(
      tournament_id INTEGER PRIMARY KEY,guild_id INTEGER NOT NULL,
      game_key TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 0)""")


async def scheduled_brackets(guild_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""
          SELECT m.id,m.tournament_id,m.round_number,m.match_number,m.player_one_id,m.player_two_id,
            t.title,t.channel_id,
            COALESCE(a.enabled,0) AS auto_enabled,a.game_key AS auto_game_key,
            (SELECT s.id FROM prime_arcade_tournament_links l
             JOIN prime_game_sessions s ON s.id=l.session_id
             WHERE l.bracket_match_id=m.id AND s.status='active' LIMIT 1) AS active_session_id
          FROM tournament_bracket_matches m JOIN tournaments t ON t.id=m.tournament_id
          LEFT JOIN prime_arcade_tournament_auto a ON a.tournament_id=t.id AND a.guild_id=t.guild_id
          WHERE m.guild_id=? AND t.guild_id=? AND t.status='started' AND m.status='scheduled'
          ORDER BY m.tournament_id,m.round_number,m.match_number LIMIT 100
        """,(guild_id,guild_id)) as cur:
            return [dict(row) for row in await cur.fetchall()]


async def create_bracket_session(guild_id,bracket_match_id,game_key,*,automatic=False):
    game=registry.get(game_key)
    if not game.min_players<=2<=game.max_players:
        raise ValueError("invalid_game")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""
          SELECT m.*,t.channel_id,t.status AS tournament_status
          FROM tournament_bracket_matches m JOIN tournaments t ON t.id=m.tournament_id
          WHERE m.id=? AND m.guild_id=? AND t.guild_id=?
        """,(bracket_match_id,guild_id,guild_id)) as cur:
            match=await cur.fetchone()
        if not match or match["status"]!="scheduled" or match["tournament_status"]!="started" or match["player_two_id"] is None:
            raise ValueError("bracket_unavailable")
        if not await is_enabled(db,guild_id,game.key):
            raise ValueError("game_disabled")
        if automatic:
            async with db.execute("SELECT 1 FROM prime_arcade_tournament_auto WHERE tournament_id=? AND guild_id=? AND game_key=? AND enabled=1",(match["tournament_id"],guild_id,game.key)) as cur:
                if not await cur.fetchone():
                    raise ValueError("auto_disabled")
            async with db.execute("SELECT 1 FROM prime_arcade_tournament_links WHERE bracket_match_id=? LIMIT 1",(bracket_match_id,)) as cur:
                if await cur.fetchone():
                    raise ValueError("already_attempted")
        async with db.execute("""
          SELECT s.id FROM prime_arcade_tournament_links l
          JOIN prime_game_sessions s ON s.id=l.session_id
          WHERE l.bracket_match_id=? AND s.status='active'
        """,(bracket_match_id,)) as cur:
            if await cur.fetchone():
                raise ValueError("already_active")
        players=[int(match["player_one_id"]),int(match["player_two_id"])]
        cur=await db.execute("""
          INSERT INTO prime_game_sessions(guild_id,channel_id,game_key,players_json,state_json,current_player_id)
          VALUES(?,?,?,?,?,?)
        """,(guild_id,match["channel_id"],game.key,json.dumps(players),json.dumps(game.initial_state(players)),players[0]))
        session_id=int(cur.lastrowid)
        await db.execute("INSERT INTO prime_arcade_tournament_links(session_id,bracket_match_id) VALUES(?,?)",(session_id,bracket_match_id))
        await db.commit()
        return session_id


async def advance_linked_bracket(db,session_id,guild_id,winner_id):
    """Use the same transaction as the match finish, preserving exactly-once advancement."""
    if winner_id is None:
        return False
    async with db.execute("""
      SELECT m.*,t.status AS tournament_status
      FROM prime_arcade_tournament_links l
      JOIN tournament_bracket_matches m ON m.id=l.bracket_match_id
      JOIN tournaments t ON t.id=m.tournament_id
      WHERE l.session_id=? AND m.guild_id=? AND t.guild_id=?
    """,(session_id,guild_id,guild_id)) as cur:
        row=await cur.fetchone()
    if not row or row["status"]!="scheduled" or row["tournament_status"]!="started":
        return False
    if winner_id not in (row["player_one_id"],row["player_two_id"]):
        raise ValueError("invalid_bracket_winner")
    cur=await db.execute("""
      UPDATE tournament_bracket_matches SET winner_id=?,score='1-0',status='completed',
      recorded_by=NULL,resolved_at=CURRENT_TIMESTAMP WHERE id=? AND status='scheduled'
    """,(winner_id,row["id"]))
    if cur.rowcount!=1:
        return False
    await _create_next_tournament_round(db,row["tournament_id"],guild_id,row["round_number"])
    return True


async def set_auto_publish(guild_id,tournament_id,game_key,enabled):
    game=registry.get(game_key)
    if type(enabled) is not bool or not game.min_players<=2<=game.max_players:
        raise ValueError("invalid_auto_policy")
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT 1 FROM tournaments WHERE id=? AND guild_id=? AND status='started'",(tournament_id,guild_id)) as cur:
            if not await cur.fetchone():
                raise ValueError("tournament_unavailable")
        if enabled and not await is_enabled(db,guild_id,game.key):
            raise ValueError("game_disabled")
        await db.execute("""INSERT INTO prime_arcade_tournament_auto(tournament_id,guild_id,game_key,enabled)
            VALUES(?,?,?,?) ON CONFLICT(tournament_id) DO UPDATE SET game_key=excluded.game_key,enabled=excluded.enabled""",
            (tournament_id,guild_id,game.key,int(enabled)))
        await db.commit()


async def pending_auto_matches(limit=10):
    """Only fresh scheduled matches. Draws and failed publications need staff replay."""
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""
            SELECT m.id,m.guild_id,a.game_key FROM tournament_bracket_matches m
            JOIN tournaments t ON t.id=m.tournament_id AND t.guild_id=m.guild_id
            JOIN prime_arcade_tournament_auto a ON a.tournament_id=t.id AND a.guild_id=t.guild_id
            LEFT JOIN prime_arcade_game_settings s ON s.guild_id=m.guild_id AND s.game_key=a.game_key
            WHERE t.status='started' AND m.status='scheduled' AND m.player_two_id IS NOT NULL
              AND a.enabled=1 AND COALESCE(s.enabled,1)=1
              AND NOT EXISTS(SELECT 1 FROM prime_arcade_tournament_links l WHERE l.bracket_match_id=m.id)
            ORDER BY m.tournament_id,m.round_number,m.match_number LIMIT ?
        """,(max(1,min(int(limit),20)),)) as cur:
            return [dict(row) for row in await cur.fetchall()]
