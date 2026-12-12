"""Guild-scoped persistent image assets for service notification embeds."""
from __future__ import annotations
import hashlib
import io
import re
import discord
from PIL import Image
from community_applications_store import ApplicationStoreError, load_service_media, save_service_media

MAX_MEDIA_BYTES = 4 * 1024 * 1024
MIMES = {"PNG":"image/png","JPEG":"image/jpeg","WEBP":"image/webp","GIF":"image/gif"}
EXTENSIONS = {"image/png":"png","image/jpeg":"jpg","image/webp":"webp","image/gif":"gif"}

def validate_image(data):
    if not data or len(data)>MAX_MEDIA_BYTES:
        raise ApplicationStoreError("حجم الصورة يجب ألا يتجاوز 4 ميجابايت.")
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt=img.format
            if fmt not in MIMES or not 1<=img.width<=4096 or not 1<=img.height<=4096:
                raise ValueError("invalid image")
            frames=int(getattr(img,"n_frames",1))
            if frames>50 or img.width*img.height*frames>36_000_000:
                raise ValueError("too many pixels")
            for index in range(frames):
                img.seek(index)
                img.load()
    except (OSError,ValueError,Image.DecompressionBombError,EOFError) as error:
        raise ApplicationStoreError("صورة غير سليمة أو تتجاوز حدود المعالجة.") from error
    return MIMES[fmt]

async def store_image(guild_id, data, mime):
    asset_id=hashlib.sha256(data).hexdigest()
    await save_service_media(guild_id,asset_id,mime,data)
    return "prime-asset:"+asset_id

async def verify_asset_refs(guild_id, notifications):
    for config in notifications.values():
        for field in ("thumbnail","image"):
            value=config.get(field,"")
            if value.startswith("prime-asset:") and not await load_service_media(guild_id,value.split(":",1)[1]):
                raise ApplicationStoreError("ملف الصورة غير موجود في هذا السيرفر.")

async def attach_service_images(guild_id, config, embed):
    files={}
    for field in ("thumbnail","image"):
        value=config.get(field,"")
        if not value.startswith("prime-asset:"):
            continue
        asset_id=value.split(":",1)[1]
        if not re.fullmatch(r"[0-9a-f]{64}",asset_id):
            raise ApplicationStoreError("معرف الصورة غير صالح.")
        if asset_id not in files:
            asset=await load_service_media(guild_id,asset_id)
            if not asset:
                raise ApplicationStoreError("ملف الصورة غير موجود في هذا السيرفر.")
            filename=f"prime-{asset_id[:16]}.{EXTENSIONS[asset['mime']]}"
            files[asset_id]=discord.File(io.BytesIO(asset["data"]),filename=filename)
        url="attachment://"+files[asset_id].filename
        if field=="thumbnail":
            embed.set_thumbnail(url=url)
        else:
            embed.set_image(url=url)
    return list(files.values())
