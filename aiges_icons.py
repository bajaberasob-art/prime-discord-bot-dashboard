"""Application emoji registry shared by the single Discord client in this process."""
import asyncio
from functools import lru_cache
import io
import json
import logging
import os
from pathlib import Path
from zipfile import ZipFile

import discord
from PIL import Image

PACK = Path(__file__).resolve().parent / "assets" / "aiges-icons.zip"
LOG = logging.getLogger(__name__)
icons = {}
legacy = {}
status = "بانتظار اتصال البوت"


@lru_cache(maxsize=1)
def manifest():
    with ZipFile(PACK) as pack:
        return json.loads(pack.read("manifest.json"))


def emoji(key, fallback=None):
    return icons.get(key, fallback)


def text(key, fallback):
    return str(emoji(key, fallback))


def help_set(overrides=None):
    overrides = overrides or {}
    result = dict(legacy)
    for key in manifest():
        if key.startswith("help_"):
            icon = icons.get(overrides.get(key)) or icons.get(key)
            if icon:
                result[key[5:]] = str(icon)
    return result


def decorate(view, mapping):
    for item in view.children:
        chosen = icons.get(mapping.get(getattr(item, "custom_id", None)))
        if chosen:
            item.emoji = chosen


def catalog():
    return dict(status=status, installed=len(icons), total=len(manifest()), items=[
        dict(key=k, label=v, url=str(icons[k].url) if k in icons else "")
        for k, v in manifest().items()])


async def sync(bot):
    """Only create missing, namespaced assets. Never delete or rename existing emojis."""
    global status
    status = "جارٍ قراءة إيموجيات التطبيق"
    try:
        existing = await bot.fetch_application_emojis()
    except (discord.DiscordException, OSError):
        LOG.warning("Application emoji fetch failed", exc_info=True)
        status = "تعذّرت قراءة إيموجيات التطبيق. ستُعاد المحاولة تلقائيًا."
        return False
    available = {e.name: e for e in existing}
    legacy.clear()
    legacy.update({name[6:]: str(e) for name, e in available.items() if name.startswith("prime_")})
    icons.clear()
    icons.update({k: available["aiges_"+k] for k in manifest() if "aiges_"+k in available})
    if len(icons) == len(manifest()):
        status = "المكتبة جاهزة"
        return True
    if os.getenv("AIGES_INSTALL_ICONS", "1") == "0":
        status = "الرفع التلقائي متوقف"
        return True
    status = "جارٍ تثبيت الإيموجيات الناقصة"
    with ZipFile(PACK) as pack:
        paths = {Path(n).stem: n for n in pack.namelist() if n.startswith("icons/") and not n.endswith("/")}
        for key in manifest():
            if key in icons:
                continue
            if len(available) >= 2000:
                status = "مكتبة التطبيق ممتلئة. لم تُحذف أي أيقونة."
                return False
            try:
                name = "aiges_" + key
                icon = await bot.create_application_emoji(name=name, image=pack.read(paths[key]))
            except (discord.DiscordException, OSError) as exc:
                status = f"توقف الرفع عند {key} ({getattr(exc, 'status', 'اتصال')}). ستُعاد المحاولة تلقائيًا."
                LOG.warning("Application emoji upload paused at %s", key, exc_info=True)
                return False
            icons[key] = available[name] = icon
            await asyncio.sleep(0.35)
    status = "المكتبة جاهزة"
    LOG.info("AIGES application icons ready: %d", len(icons))
    return True


@lru_cache(maxsize=6)
def guide(buttons):
    """Compose pre-typeset cards in the same four-column order as the Discord View."""
    if not 1 <= len(buttons) <= 20 or any("room_"+k not in manifest() for k in buttons):
        raise ValueError("Invalid voice layout")
    with ZipFile(PACK) as pack, Image.open(io.BytesIO(pack.read("header.jpg"))) as header:
        h = header.height
        canvas = Image.new("RGB", (1600, h + ((len(buttons)+3)//4)*254 + 20), "black")
        canvas.paste(header)
        for i, key in enumerate(buttons):
            count = min(4, len(buttons) - (i//4)*4)
            start = (1600 - count*395 + 15)//2
            with Image.open(io.BytesIO(pack.read("guide/"+key+".png"))) as tile:
                rgba = tile.convert("RGBA")
                canvas.paste(rgba, (start + i%4*395, h + i//4*254), rgba)
        out = io.BytesIO()
        canvas.save(out, "JPEG", quality=91, subsampling=0)
        return out.getvalue()
