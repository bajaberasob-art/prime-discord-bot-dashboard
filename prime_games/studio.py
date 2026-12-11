"""Per-guild Game Studio settings and scoped render context."""
from __future__ import annotations
import asyncio
import base64
import binascii
import contextvars
import functools
import io
import re
from contextlib import contextmanager

from PIL import Image, ImageOps
from database import connect
from prime_games.studio_rules import ensure_rules_schema,rules_in,save_in,describe,snapshot

ROOM_KEYS=("xo","connect4","memory","dice","rps","quiz","word")
LIVE_KEYS=("mafia","roulette_royale","bank_heist","blind_vaults","connect4_power","uno_visual","musical_chairs","buckshot")
KEYS=ROOM_KEYS+LIVE_KEYS
MAX_UPLOAD=150*1024
MAX_PIXELS=4_000_000
ACTIVE_PROFILE=contextvars.ContextVar("arcade_studio_profile",default=None)


def defaults(key):
    if key not in KEYS:
        raise ValueError("invalid_studio_game")
    return {"game_key":key,"accent":None,"secondary":None,"motion":True,
            "mode":"tactical" if key=="xo" else "modern" if key in ROOM_KEYS else None,
            "has_background":False}


async def ensure_studio_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_studio(
        guild_id INTEGER NOT NULL, game_key TEXT NOT NULL, accent TEXT, secondary TEXT,
        motion INTEGER NOT NULL DEFAULT 1, mode TEXT, background BLOB,
        PRIMARY KEY(guild_id,game_key))""")
    await ensure_rules_schema(db)
    from prime_games.studio_assets import ensure_schema
    await ensure_schema(db)


def _color(value):
    if value is None or value=="":
        return None
    if not isinstance(value,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",value):
        raise ValueError("invalid_studio_color")
    rgb=tuple(int(value[i:i+2],16) for i in (1,3,5))
    if max(rgb)<100:
        raise ValueError("studio_color_too_dark")
    return value.upper()


def _decode_background(value):
    if not isinstance(value,str) or len(value)>MAX_UPLOAD*4//3+8:
        raise ValueError("studio_image_too_large")
    try:
        raw=base64.b64decode(value,validate=True)
        if not raw or len(raw)>MAX_UPLOAD:
            raise ValueError("studio_image_too_large")
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in {"JPEG","PNG","WEBP"} or image.width*image.height>MAX_PIXELS or image.is_animated:
                raise ValueError("invalid_studio_image")
            image.load()
            fitted=ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"),(900,570))
            output=io.BytesIO()
            fitted.save(output,"JPEG",quality=78,optimize=True)
            if output.tell()>MAX_UPLOAD:
                raise ValueError("studio_image_too_large")
            return output.getvalue()
    except (OSError,binascii.Error,Image.DecompressionBombError) as exc:
        raise ValueError("invalid_studio_image") from exc


async def profile_in(db,guild_id,key,*,include_background=False):
    result=defaults(key)
    async with db.execute("SELECT accent,secondary,motion,mode,"+("background" if include_background else "background IS NOT NULL")+" FROM prime_arcade_studio WHERE guild_id=? AND game_key=?",(guild_id,key)) as cur:
        row=await cur.fetchone()
    if row:
        result.update(accent=row[0],secondary=row[1],motion=bool(row[2]),mode=row[3] or result["mode"],has_background=bool(row[4]))
        if include_background:
            result["background"]=row[4]
    result["rules"]=await rules_in(db,guild_id,key)
    result["rule_fields"]=describe(key)
    from prime_games.studio_assets import metadata_in,motion_in,asset_in
    result["assets"]=await metadata_in(db,guild_id,key)
    result["round_motion"]=await motion_in(db,guild_id,key)
    if "background" in result["assets"]:
        result["has_background"]=True
        if include_background:
            row=await asset_in(db,guild_id,key,"background")
            if row:result["background"]=row[0]
    return result


async def profile(guild_id,key,*,include_background=True):
    async with connect() as db:
        return await profile_in(db,guild_id,key,include_background=include_background)


async def profiles(guild_id):
    async with connect() as db:
        return [await profile_in(db,guild_id,key) for key in KEYS]


async def save_profile(guild_id,key,body):
    base=defaults(key)
    accent=_color(body.get("accent"));secondary=_color(body.get("secondary"))
    if accent and secondary:
        distance=sum((int(accent[i:i+2],16)-int(secondary[i:i+2],16))**2 for i in (1,3,5))
        if distance<2500:
            raise ValueError("studio_colors_too_similar")
    motion=body.get("motion",True)
    if type(motion) is not bool:
        raise ValueError("invalid_studio_motion")
    mode=body.get("mode",base["mode"])
    allowed={"classic","tactical","grand"} if key=="xo" else {"classic","modern"} if key in ROOM_KEYS else {None}
    if mode not in allowed:
        raise ValueError("invalid_studio_mode")
    remove=body.get("remove_background",False)
    if type(remove) is not bool or remove and body.get("background"):
        raise ValueError("invalid_studio_background")
    background=await asyncio.to_thread(_decode_background,body["background"]) if body.get("background") else None
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("""INSERT INTO prime_arcade_studio(guild_id,game_key,accent,secondary,motion,mode,background)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(guild_id,game_key) DO UPDATE SET
            accent=excluded.accent,secondary=excluded.secondary,motion=excluded.motion,mode=excluded.mode,
            background=CASE WHEN ? THEN NULL WHEN excluded.background IS NOT NULL THEN excluded.background ELSE prime_arcade_studio.background END""",
            (guild_id,key,accent,secondary,int(motion),mode,background,int(remove)))
        if "rules" in body:
            await save_in(db,guild_id,key,body["rules"])
        if "round_motion" in body:
            from prime_games.studio_assets import save_motion_in
            await save_motion_in(db,guild_id,key,body["round_motion"])
        if remove:
            await db.execute("DELETE FROM prime_arcade_assets WHERE guild_id=? AND game_key=? AND kind='background'",(guild_id,key))
        await db.commit()
    return await profile(guild_id,key,include_background=False)


@contextmanager
def render_profile(value):
    token=ACTIVE_PROFILE.set(value)
    try:
        yield
    finally:
        ACTIVE_PROFILE.reset(token)


def profile_call(value,fn,*args,**kwargs):
    with render_profile(value):
        return fn(*args,**kwargs)


def studio_method(fn):
    @functools.wraps(fn)
    def wrapped(self,*args,**kwargs):
        return profile_call(getattr(self,"studio_profile",None),fn,self,*args,**kwargs)
    return wrapped


async def local_rules(db,guild_id,game,players,*,xo_mode="server"):
    if game.key not in ROOM_KEYS:
        return game.initial_state(players)
    settings=await profile_in(db,guild_id,game.key)
    if game.key=="xo":
        mode=settings["mode"] if xo_mode=="server" else xo_mode
        if mode in (None,"classic"):
            return game.initial_state(players)
        from prime_games.xo_tactical import initial_state
        return snapshot(game.key,initial_state(mode),settings["rules"])
    if settings["mode"]=="classic":
        return snapshot(game.key,game.initial_state(players),settings["rules"])
    from prime_games.classic_v2 import local_state
    return snapshot(game.key,local_state(game,players),settings["rules"])
