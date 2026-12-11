"""Player statistics computed from actual completed games and reward claims."""
import aiosqlite
from database import connect


async def player_stats(guild_id,user_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""
            SELECT COUNT(*) AS matches,
                COALESCE(SUM(s.winner_id=?),0) AS wins,
                COALESCE(SUM(s.result='draw'),0) AS draws
            FROM prime_game_sessions s
            WHERE s.guild_id=? AND s.status='finished'
              AND EXISTS (SELECT 1 FROM json_each(s.players_json) p WHERE p.value=?)
        """,(user_id,guild_id,user_id)) as cur:
            result=dict(await cur.fetchone())
        async with db.execute("SELECT COALESCE(SUM(amount),0) FROM prime_game_reward_claims WHERE guild_id=? AND user_id=?",(guild_id,user_id)) as cur:
            result["coins"]=int((await cur.fetchone())[0])
        async with db.execute("""
            SELECT COUNT(*) AS matches,COALESCE(SUM(s.winner_id=?),0) AS wins
            FROM prime_game_sessions s WHERE s.guild_id=? AND s.status='finished'
              AND s.updated_at>=datetime('now','start of day')
              AND EXISTS(SELECT 1 FROM json_each(s.players_json) p WHERE p.value=?)
        """,(user_id,guild_id,user_id)) as cur:
            today=dict(await cur.fetchone())
    result["losses"]=result["matches"]-result["wins"]-result["draws"]
    result["achievements"]=[label for achieved,label in (
        (result["wins"]>=1,"الانتصار الأول"),
        (result["matches"]>=10,"مخضرم الساحة"),
        (result["wins"]>=10,"بطل PRIME"),
        (result["coins"]>=100,"جامع العملات"),
    ) if achieved]
    result["daily"]={"matches":today["matches"],"wins":today["wins"],"match_target":3,"win_target":1}
    return result


async def leaderboard(guild_id,limit=10):
    limit=max(1,min(int(limit),25))
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""
            SELECT winner_id AS user_id,COUNT(*) AS wins
            FROM prime_game_sessions
            WHERE guild_id=? AND status='finished' AND winner_id IS NOT NULL
            GROUP BY winner_id ORDER BY wins DESC,winner_id ASC LIMIT ?
        """,(guild_id,limit)) as cur:
            return [dict(row) for row in await cur.fetchall()]
