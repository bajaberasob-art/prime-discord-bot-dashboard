"""Guild-scoped visual asset library; bounded decoding and storage."""
from __future__ import annotations
import asyncio
import base64
import binascii
import io
from PIL import Image,ImageOps
from database import connect

MAX_INPUT=4*1024*1024
MAX_STORED=3*1024*1024
MAX_GUILD=45*1024*1024
MAX_PIXELS=8_000_000
MAX_FRAMES=60
KINDS={"background","cover"}


def validate_key(key,kind):
    from prime_games.studio import KEYS
    if key not in KEYS or kind not in KINDS:
        raise ValueError("invalid_asset_slot")


async def ensure_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_assets(
        guild_id INTEGER NOT NULL,game_key TEXT NOT NULL,kind TEXT NOT NULL,
        data BLOB NOT NULL,mime TEXT NOT NULL,frames INTEGER NOT NULL,
        PRIMARY KEY(guild_id,game_key,kind))""")
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_motion(
        guild_id INTEGER NOT NULL,game_key TEXT NOT NULL,round_motion INTEGER NOT NULL,
        PRIMARY KEY(guild_id,game_key))""")


def normalize(raw,kind):
    if kind not in KINDS or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_INPUT:
        raise ValueError("invalid_asset_size")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in {"PNG","JPEG","WEBP","GIF"} or source.width*source.height>MAX_PIXELS:
                raise ValueError("invalid_asset_image")
            count=getattr(source,"n_frames",1)
            if count>MAX_FRAMES or source.width*source.height*count>100_000_000:
                raise ValueError("asset_animation_too_large")
            size=(1280,720) if kind=="cover" else (1200,760)
            # Covers are static; animated board backgrounds are limited to six samples.
            if count>1 and kind=="background":
                indexes=sorted({i*(count-1)//(min(count,6)-1) for i in range(min(count,6))})
                frames=[]
                for index in indexes:
                    source.seek(index)
                    frames.append(ImageOps.fit(source.convert("RGB"),(900,570)).quantize(colors=128))
                out=io.BytesIO()
                frames[0].save(out,"GIF",save_all=True,append_images=frames[1:],duration=220,loop=0,disposal=2,optimize=True)
                mime="image/gif"
                actual=len(frames)
            else:
                image=ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"),size)
                out=io.BytesIO()
                if kind=="cover":
                    image.save(out,"PNG",optimize=True)
                    mime="image/png"
                else:
                    image.save(out,"JPEG",quality=90,optimize=True)
                    mime="image/jpeg"
                actual=1
            data=out.getvalue()
            if len(data)>MAX_STORED:
                raise ValueError("asset_output_too_large")
            return data,mime,actual
    except (OSError,SyntaxError,Image.DecompressionBombError) as exc:
        raise ValueError("invalid_asset_image") from exc


async def put(guild_id,key,kind,encoded):
    validate_key(key,kind)
    if not isinstance(encoded,str) or len(encoded)>MAX_INPUT*4//3+8:
        raise ValueError("invalid_asset_size")
    try:raw=base64.b64decode(encoded,validate=True)
    except (binascii.Error,ValueError) as exc:raise ValueError("invalid_asset_image") from exc
    data,mime,frames=await asyncio.to_thread(normalize,raw,kind)
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""SELECT COALESCE(SUM(length(data)),0) FROM prime_arcade_assets
            WHERE guild_id=? AND NOT(game_key=? AND kind=?)""",(guild_id,key,kind)) as cur:
            total=(await cur.fetchone())[0]
        if total+len(data)>MAX_GUILD:
            raise ValueError("asset_library_quota")
        await db.execute("""INSERT INTO prime_arcade_assets(guild_id,game_key,kind,data,mime,frames)
            VALUES(?,?,?,?,?,?) ON CONFLICT(guild_id,game_key,kind) DO UPDATE SET
            data=excluded.data,mime=excluded.mime,frames=excluded.frames""",(guild_id,key,kind,data,mime,frames))
        await db.commit()
    return {"kind":kind,"mime":mime,"frames":frames,"size":len(data)}


async def remove(guild_id,key,kind):
    validate_key(key,kind)
    async with connect() as db:
        await db.execute("DELETE FROM prime_arcade_assets WHERE guild_id=? AND game_key=? AND kind=?",(guild_id,key,kind))
        # Removing a new background also removes its legacy predecessor.
        if kind=="background":
            await db.execute("UPDATE prime_arcade_studio SET background=NULL WHERE guild_id=? AND game_key=?",(guild_id,key))
        await db.commit()


async def asset_in(db,guild_id,key,kind):
    async with db.execute("SELECT data,mime,frames FROM prime_arcade_assets WHERE guild_id=? AND game_key=? AND kind=?",(guild_id,key,kind)) as cur:
        return await cur.fetchone()


async def get(guild_id,key,kind):
    validate_key(key,kind)
    async with connect() as db:
        return await asset_in(db,guild_id,key,kind)


async def metadata_in(db,guild_id,key):
    async with db.execute("SELECT kind,mime,frames,length(data) FROM prime_arcade_assets WHERE guild_id=? AND game_key=?",(guild_id,key)) as cur:
        return {row[0]:{"mime":row[1],"frames":row[2],"size":row[3]} for row in await cur.fetchall()}


async def motion_in(db,guild_id,key):
    async with db.execute("SELECT round_motion FROM prime_arcade_motion WHERE guild_id=? AND game_key=?",(guild_id,key)) as cur:
        row=await cur.fetchone()
    return bool(row[0]) if row else False


async def save_motion_in(db,guild_id,key,value):
    if type(value) is not bool:raise ValueError("invalid_round_motion")
    await db.execute("""INSERT INTO prime_arcade_motion(guild_id,game_key,round_motion) VALUES(?,?,?)
        ON CONFLICT(guild_id,game_key) DO UPDATE SET round_motion=excluded.round_motion""",(guild_id,key,int(value)))


async def cover_file(guild_id,key,filename):
    import discord
    from prime_games.studio import KEYS
    if key not in KEYS:return None
    row=await get(guild_id,key,"cover")
    return discord.File(io.BytesIO(row[0]),filename=filename) if row else None
