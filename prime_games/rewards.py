"""Guild reward policies and exactly-once daily mission claims.

Match rewards and mission payouts share one rolling 24h wallet cap.
Only published durable games qualify for daily missions.
"""
from database import connect
from prime_games.registry import registry

MAX_DAILY_GAME_REWARD_COINS=250
DEFAULT_MISSIONS={"match_target":3,"win_target":1,"match_reward":0,"win_reward":0}


async def ensure_reward_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_reward_policy(
        guild_id INTEGER NOT NULL,game_key TEXT NOT NULL,coins INTEGER NOT NULL,
        PRIMARY KEY(guild_id,game_key))""")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_mission_policy(
        guild_id INTEGER PRIMARY KEY,match_target INTEGER NOT NULL,win_target INTEGER NOT NULL,
        match_reward INTEGER NOT NULL,win_reward INTEGER NOT NULL)""")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_mission_claims(
        guild_id INTEGER NOT NULL,user_id INTEGER NOT NULL,day TEXT NOT NULL,
        mission TEXT NOT NULL,amount INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(guild_id,user_id,day,mission))""")


async def reward_for(db,guild_id,game_key):
    game=registry.get(game_key)
    async with db.execute("SELECT coins FROM prime_arcade_reward_policy WHERE guild_id=? AND game_key=?",(guild_id,game.key)) as cur:
        row=await cur.fetchone()
    return int(row[0]) if row else game.reward_coins


async def get_reward(guild_id,game_key):
    async with connect() as db:
        return await reward_for(db,guild_id,game_key)


async def set_reward(guild_id,game_key,coins):
    game=registry.get(game_key)
    if type(coins) is not int or not 0<=coins<=100:
        raise ValueError("invalid_reward")
    async with connect() as db:
        await db.execute("INSERT INTO prime_arcade_reward_policy(guild_id,game_key,coins) VALUES(?,?,?) ON CONFLICT(guild_id,game_key) DO UPDATE SET coins=excluded.coins",(guild_id,game.key,coins))
        await db.commit()


async def mission_policy(db,guild_id):
    async with db.execute("SELECT match_target,win_target,match_reward,win_reward FROM prime_arcade_mission_policy WHERE guild_id=?",(guild_id,)) as cur:
        row=await cur.fetchone()
    return dict(zip(DEFAULT_MISSIONS,row)) if row else dict(DEFAULT_MISSIONS)


async def get_mission_policy(guild_id):
    async with connect() as db:
        return await mission_policy(db,guild_id)


async def set_mission_policy(guild_id,match_target,win_target,match_reward,win_reward):
    values=(match_target,win_target,match_reward,win_reward)
    if any(type(x) is not int for x in values) or not (1<=match_target<=20 and 1<=win_target<=10 and 0<=match_reward<=50 and 0<=win_reward<=50):
        raise ValueError("invalid_mission_policy")
    async with connect() as db:
        await db.execute("""INSERT INTO prime_arcade_mission_policy(guild_id,match_target,win_target,match_reward,win_reward)
            VALUES(?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET match_target=excluded.match_target,
            win_target=excluded.win_target,match_reward=excluded.match_reward,win_reward=excluded.win_reward""",(guild_id,*values))
        await db.commit()


async def remaining_budget(db,guild_id,user_id):
    async with db.execute("""SELECT
        (SELECT COALESCE(SUM(amount),0) FROM prime_game_reward_claims
          WHERE guild_id=? AND user_id=? AND created_at>=datetime('now','-24 hours'))
        +
        (SELECT COALESCE(SUM(amount),0) FROM prime_arcade_mission_claims
          WHERE guild_id=? AND user_id=? AND created_at>=datetime('now','-24 hours'))
        """,(guild_id,user_id,guild_id,user_id)) as cur:
        paid=int((await cur.fetchone())[0])
    return max(0,MAX_DAILY_GAME_REWARD_COINS-paid)


async def mission_progress(db,guild_id,user_id):
    policy=await mission_policy(db,guild_id)
    async with db.execute("""SELECT COUNT(*),COALESCE(SUM(s.winner_id=?),0)
        FROM prime_game_sessions s
        WHERE s.guild_id=? AND s.status='finished' AND s.message_id>0
          AND s.updated_at>=datetime('now','start of day')
          AND EXISTS(SELECT 1 FROM json_each(s.players_json) p WHERE p.value=?)
        """,(user_id,guild_id,user_id)) as cur:
        matches,wins=await cur.fetchone()
    async with db.execute("""SELECT mission FROM prime_arcade_mission_claims
        WHERE guild_id=? AND user_id=? AND day=date('now') ORDER BY mission""",(guild_id,user_id)) as cur:
        claimed=[row[0] for row in await cur.fetchall()]
    return {**policy,"matches":matches,"wins":wins,"claimed":claimed}


async def claim_mission(guild_id,user_id,mission):
    if mission not in {"match","win"}:
        raise ValueError("invalid_mission")
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        progress=await mission_progress(db,guild_id,user_id)
        amount=progress[mission+"_reward"]
        if mission in progress["claimed"]:
            raise ValueError("already_claimed")
        if not amount:
            raise ValueError("mission_disabled")
        if progress["matches" if mission=="match" else "wins"]<progress[mission+"_target"]:
            raise ValueError("mission_incomplete")
        if await remaining_budget(db,guild_id,user_id)<amount:
            raise ValueError("daily_cap")
        await db.execute("""INSERT INTO prime_arcade_mission_claims(guild_id,user_id,day,mission,amount)
            VALUES(?,?,date('now'),?,?)""",(guild_id,user_id,mission,amount))
        await db.execute("INSERT OR IGNORE INTO users(user_id,guild_id) VALUES(?,?)",(user_id,guild_id))
        await db.execute("UPDATE users SET balance=balance+? WHERE user_id=? AND guild_id=?",(amount,user_id,guild_id))
        await db.execute("INSERT INTO economy_transactions(guild_id,from_user_id,to_user_id,amount,kind) VALUES(?,NULL,?,?,'arcade_mission')",(guild_id,user_id,amount))
        await db.commit()
        return amount
