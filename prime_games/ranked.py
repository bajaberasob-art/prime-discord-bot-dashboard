"""Opt-in human-only monthly ranked ladder, updated in the game transaction."""
from datetime import datetime,timezone
from database import connect
import math
import aiosqlite

GAMES=("xo","connect4","rps","quiz","memory","dice","word")
TIERS=((1800,"LEGEND"),(1600,"MASTER"),(1450,"DIAMOND"),(1300,"PLATINUM"),(1150,"GOLD"),(1000,"SILVER"),(0,"BRONZE"))

def season(now=None):
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")

def tier(rating):
    return next(name for minimum,name in TIERS if rating>=minimum)

def changes(a,b,score):
    expected=1/(1+10**(max(-1200,min(1200,b-a))/400))
    delta=round(32*(score-expected))
    return max(100,a+delta),max(100,b-delta)

async def ensure_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_ranked_matches(
        session_id INTEGER PRIMARY KEY,guild_id INTEGER NOT NULL,season TEXT NOT NULL,
        first_id INTEGER NOT NULL,second_id INTEGER NOT NULL,rated_at TEXT,delta_first INTEGER,delta_second INTEGER)""")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_rankings(
        guild_id INTEGER NOT NULL,season TEXT NOT NULL,user_id INTEGER NOT NULL,
        rating INTEGER NOT NULL DEFAULT 1000,matches INTEGER NOT NULL DEFAULT 0,
        wins INTEGER NOT NULL DEFAULT 0,draws INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(guild_id,season,user_id))""")

async def register(db,session_id,guild_id,players):
    if len(players)!=2 or len(set(players))!=2 or any(type(p) is not int or p<=0 for p in players):
        raise ValueError("ranked_requires_humans")
    first,second=sorted(players)
    async with db.execute("""SELECT COUNT(*) FROM prime_arcade_ranked_matches r JOIN prime_game_sessions s ON s.id=r.session_id
        WHERE r.guild_id=? AND r.first_id=? AND r.second_id=? AND (s.status='active' OR r.rated_at>=datetime('now','-24 hours'))""",(guild_id,first,second)) as cur:
        used=(await cur.fetchone())[0]
    if used>=3:raise ValueError("ranked_pair_limit")
    await db.execute("INSERT INTO prime_arcade_ranked_matches(session_id,guild_id,season,first_id,second_id) VALUES(?,?,?,?,?)",(session_id,guild_id,season(),first,second))

async def finalize(db,session,winner,draw):
    if not session.get("message_id") or not (winner is not None or draw):return False
    async with db.execute("SELECT season,first_id,second_id,rated_at FROM prime_arcade_ranked_matches WHERE session_id=? AND guild_id=?",(session["id"],session["guild_id"])) as cur:row=await cur.fetchone()
    if not row or row[3] is not None:return False
    period,a,b,_=row;gid=session["guild_id"]
    if period!=season() or set(session["players"])!={a,b} or (winner is not None and winner not in (a,b)):return False
    for uid in (a,b):
        await db.execute("INSERT OR IGNORE INTO prime_arcade_rankings(guild_id,season,user_id) VALUES(?,?,?)",(gid,period,uid))
    async with db.execute("SELECT user_id,rating FROM prime_arcade_rankings WHERE guild_id=? AND season=? AND user_id IN (?,?)",(gid,period,a,b)) as cur:ratings=dict(await cur.fetchall())
    na,nb=changes(ratings[a],ratings[b],.5 if draw else 1 if winner==a else 0)
    update=await db.execute("""UPDATE prime_arcade_ranked_matches SET rated_at=CURRENT_TIMESTAMP,delta_first=?,delta_second=?
        WHERE session_id=? AND rated_at IS NULL""",(na-ratings[a],nb-ratings[b],session["id"]))
    if update.rowcount!=1:return False
    for uid,rating in ((a,na),(b,nb)):
        await db.execute("""UPDATE prime_arcade_rankings SET rating=?,matches=matches+1,wins=wins+?,draws=draws+?
            WHERE guild_id=? AND season=? AND user_id=?""",(rating,int(winner==uid),int(draw),gid,period,uid))
    return True

async def standings(guild_id,period=None,limit=20):
    period=period or season()
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT user_id,rating,matches,wins,draws FROM prime_arcade_rankings WHERE guild_id=? AND season=?
            ORDER BY rating DESC,wins DESC,user_id LIMIT ?""",(guild_id,period,max(1,min(25,limit)))) as cur:
            return [{**dict(row),"tier":tier(row["rating"])} for row in await cur.fetchall()]

async def player_rank(guild_id,user_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT rating,matches,wins,draws FROM prime_arcade_rankings WHERE guild_id=? AND season=? AND user_id=?",(guild_id,season(),user_id)) as cur:row=await cur.fetchone()
        async with db.execute("""SELECT season,rating FROM prime_arcade_rankings WHERE guild_id=? AND user_id=? AND season<? AND matches>=5
            ORDER BY rating DESC,season DESC LIMIT 1""",(guild_id,user_id,season())) as cur:past=await cur.fetchone()
    value=dict(row) if row else {"rating":1000,"matches":0,"wins":0,"draws":0}
    return {**value,"tier":tier(value["rating"]),"season":season(),"season_title":f"{past[0]} · {tier(past[1])}" if past else None}

async def history(guild_id,user_id,limit=12):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT s.id,s.game_key,s.winner_id,s.result,s.updated_at,
            r.season,r.rated_at FROM prime_game_sessions s LEFT JOIN prime_arcade_ranked_matches r ON r.session_id=s.id
            WHERE s.guild_id=? AND s.status='finished' AND s.message_id>0
            AND EXISTS(SELECT 1 FROM json_each(s.players_json) p WHERE p.value=?)
            ORDER BY s.id DESC LIMIT ?""",(guild_id,user_id,max(1,min(20,limit)))) as cur:return [dict(row) for row in await cur.fetchall()]
