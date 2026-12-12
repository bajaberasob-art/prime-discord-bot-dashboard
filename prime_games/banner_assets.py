"""Local approved PRIME ARCADE artwork with strict keys and safe fallback."""
from pathlib import Path
from io import BytesIO
import logging

import discord
from PIL import Image

logger = logging.getLogger(__name__)
BANNER_ROOT = Path(__file__).resolve().parent.parent / "assets" / "arcade" / "banners"
BANNER_KEYS = frozenset({
    "hero", "mafia", "musical_chairs", "connect4_power", "blind_vaults",
    "uno_visual", "buckshot", "crystal", "roulette_royale", "bank_heist",
    "xo", "connect4", "rps", "quiz", "memory", "dice", "word", "math",
    "sequence", "color",
})
MAX_BANNER_BYTES = 4 * 1024 * 1024


def banner_path(key):
    if key not in BANNER_KEYS:
        return None
    path = BANNER_ROOT / f"{key}.png"
    try:
        if path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MAX_BANNER_BYTES:
            return path
    except OSError:
        pass
    return None


def banner_file(key, filename):
    """Return original artwork, retaining the caller's Discord attachment name."""
    path = banner_path(key)
    if path is None:
        return None
    try:
        with path.open("rb") as source:
            data = source.read(MAX_BANNER_BYTES + 1)
        if len(data) > MAX_BANNER_BYTES:
            return None
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG" or image.size != (1280, 720):
                return None
            image.verify()
        return discord.File(BytesIO(data), filename=filename)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        logger.warning("Invalid arcade banner: %s", key)
        return None
