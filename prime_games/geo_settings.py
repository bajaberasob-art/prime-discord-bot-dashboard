"""Independent per-server Geo Hunt settings; no separate wallet."""
from database import connect

DEFAULT={"rounds":6,"seconds":30,"lobby_seconds":45,"hints":True,"points":1000,"cutoff_km":5000,"source":"auto"}


async def ensure_geo_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_geo_settings(
        guild_id INTEGER PRIMARY KEY,rounds INTEGER NOT NULL,seconds INTEGER NOT NULL,
        lobby_seconds INTEGER NOT NULL,hints INTEGER NOT NULL,points INTEGER NOT NULL,
        cutoff_km INTEGER NOT NULL,source TEXT NOT NULL)""")


async def geo_settings(guild_id):
    async with connect() as db:
        async with db.execute("SELECT rounds,seconds,lobby_seconds,hints,points,cutoff_km,source FROM prime_geo_settings WHERE guild_id=?",(guild_id,)) as cur:
            row=await cur.fetchone()
    if row is None:return dict(DEFAULT)
    result=dict(zip(DEFAULT,row));result["hints"]=bool(result["hints"])
    return result


async def save_geo_settings(guild_id,body):
    limits={"rounds":(1,10),"seconds":(10,90),"lobby_seconds":(15,120),"points":(10,1000),"cutoff_km":(500,10000)}
    if any(type(body.get(key)) is not int or not lo<=body[key]<=hi for key,(lo,hi) in limits.items()):
        raise ValueError("invalid_geo_settings")
    if type(body.get("hints")) is not bool or body.get("source") not in ("auto","commons"):
        raise ValueError("invalid_geo_settings")
    async with connect() as db:
        await db.execute("""INSERT INTO prime_geo_settings(guild_id,rounds,seconds,lobby_seconds,hints,points,cutoff_km,source)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET rounds=excluded.rounds,seconds=excluded.seconds,
            lobby_seconds=excluded.lobby_seconds,hints=excluded.hints,points=excluded.points,
            cutoff_km=excluded.cutoff_km,source=excluded.source""",
            (guild_id,*(body[key] for key in DEFAULT)))
        await db.commit()
