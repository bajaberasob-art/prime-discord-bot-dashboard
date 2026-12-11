"""Round arbitration and independent persistent party score ledger."""
from dataclasses import dataclass,field
import math
import asyncio
import time
from database import connect
from prime_games.party_data import normalize,parse_guess


def distance_km(a,b):
    p1,p2=map(math.radians,(a[0],b[0]))
    dlat=p2-p1;dlon=math.radians(b[1]-a[1])
    v=math.sin(dlat/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dlon/2)**2
    return 6371.0088*2*math.asin(math.sqrt(min(1,max(0,v))))


def geo_points(distance):
    # 1,000 at the site, zero at 5,000 km; monotonically decreasing.
    return max(0,round(1000*(1-distance/5000)))


@dataclass
class Round:
    puzzle:object
    deadline:float
    message_id:int=0
    winner:int|None=None
    guesses:dict=field(default_factory=dict)
    closed:bool=False
    event:asyncio.Event=field(default_factory=asyncio.Event)
    eligible:frozenset|None=None
    hints_used:set=field(default_factory=set)
    geo_max:int=1000
    geo_cutoff:int=5000

    def accept(self,user_id,text,message_id,now=None):
        # Synchronous, no await before marking the winner: atomic in event loop.
        if self.closed or not self.message_id or message_id<=self.message_id or (time.monotonic() if now is None else now)>=self.deadline:
            return False
        if self.eligible is not None and user_id not in self.eligible:return False
        if self.puzzle.location:
            if user_id in self.guesses or len(self.guesses)>=100:
                return False
            guess=parse_guess(text)
            if not guess:return False
            self.guesses[user_id]=guess
            if self.eligible is not None and len(self.guesses)==len(self.eligible):self.event.set()
            return True
        # Preserve mathematical signs; textual normalization must not equate -7 with 7.
        import re
        answers=self.puzzle.answers
        if answers and all(re.fullmatch(r"-?\d+",a) for a in answers):
            value=text.strip().replace("−","-")
            if not re.fullmatch(r"-?\d+",value) or int(value) not in {int(a) for a in answers}:
                return False
        elif self.puzzle.image_text and len(answers)==1 and all(len(part)==1 for part in answers[0].split()):
            # Split requires separated letters, not punctuation or the joined word.
            if " ".join(normalize(part) for part in text.split())!=normalize(answers[0]):
                return False
        elif normalize(text) not in {normalize(a) for a in answers}:
            return False
        self.winner=user_id
        self.closed=True
        self.event.set()
        return True

    def results(self):
        self.closed=True
        if self.puzzle.location:
            _,_,lat,lon,_=self.puzzle.location
            rows=[]
            for user,(label,glat,glon) in self.guesses.items():
                dist=distance_km((lat,lon),(glat,glon))
                points=max(0,round(self.geo_max*(1-dist/self.geo_cutoff)))
                if user in self.hints_used:points=round(points*0.75)
                rows.append((user,points,dist,label,glat,glon))
            rows.sort(key=lambda row:row[2])
            if self.eligible is not None:
                # Missing guesses have no real coordinates or distance.
                # Persist zero explicitly; never place a fake marker at (0,0).
                rows.extend((uid,0,None,"لم يجب",None,None)
                            for uid in sorted(self.eligible-self.guesses.keys()))
            return rows
        return [(self.winner,100,0,"",0,0)] if self.winner is not None else []


async def ensure_party_schema(db):
    from prime_games.geo_settings import ensure_geo_schema
    await ensure_geo_schema(db)
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_party_scores(
        event_id TEXT NOT NULL,round_number INTEGER NOT NULL,guild_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,game_key TEXT NOT NULL,points INTEGER NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(event_id,round_number,user_id))""")
    await db.execute("""CREATE INDEX IF NOT EXISTS idx_party_scores_guild
        ON prime_arcade_party_scores(guild_id,game_key,user_id)""")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_party_settings(
        guild_id INTEGER PRIMARY KEY,enabled INTEGER NOT NULL DEFAULT 1,
        seconds INTEGER NOT NULL DEFAULT 30,rounds INTEGER NOT NULL DEFAULT 5)""")


async def record_round(event_id,round_number,guild_id,game,rows):
    async with connect() as db:
        await db.executemany("""INSERT OR IGNORE INTO prime_arcade_party_scores
            (event_id,round_number,guild_id,user_id,game_key,points) VALUES(?,?,?,?,?,?)""",
            [(event_id,round_number,guild_id,row[0],game,row[1]) for row in rows if row[0]>0])
        await db.commit()


async def party_ranks(guild_id):
    async with connect() as db:
        async with db.execute("""SELECT user_id,SUM(points) FROM prime_arcade_party_scores
            WHERE guild_id=? GROUP BY user_id ORDER BY SUM(points) DESC,user_id LIMIT 10""",(guild_id,)) as cur:
            return await cur.fetchall()


async def settings(guild_id):
    async with connect() as db:
        async with db.execute("SELECT enabled,seconds,rounds FROM prime_arcade_party_settings WHERE guild_id=?",(guild_id,)) as cur:
            row=await cur.fetchone()
    return {"enabled":bool(row[0]),"seconds":row[1],"rounds":row[2]} if row else {"enabled":True,"seconds":30,"rounds":5}


async def save_settings(guild_id,enabled,seconds,rounds):
    if type(enabled) is not bool or type(seconds) is not int or type(rounds) is not int or not 10<=seconds<=90 or not 1<=rounds<=10:
        raise ValueError("invalid_party_settings")
    async with connect() as db:
        await db.execute("""INSERT INTO prime_arcade_party_settings(guild_id,enabled,seconds,rounds)
            VALUES(?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET enabled=excluded.enabled,seconds=excluded.seconds,rounds=excluded.rounds""",(guild_id,int(enabled),seconds,rounds))
        await db.commit()
