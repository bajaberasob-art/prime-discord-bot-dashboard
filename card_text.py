"""Shared Arabic font and image card helpers, independent of game systems."""
from functools import lru_cache
from pathlib import Path
import logging
from PIL import ImageDraw, ImageFont
from image_text import draw_text

logger = logging.getLogger(__name__)
WHITE = "#f4f6ff"
FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
DEFAULT_FONT_CANDIDATES = (
    FONT_DIR / "NotoSansArabic-Regular.ttf",
    FONT_DIR / "DejaVuSans.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
)

@lru_cache(maxsize=64)
def _font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    """Load an available project/system font and fall back to Pillow's bitmap font."""
    candidates = []
    if bold:
        candidates.extend((FONT_DIR / "NotoSansArabic-Bold.ttf",
                           FONT_DIR / "DejaVuSans-Bold.ttf",
                           Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")))
    candidates.extend(DEFAULT_FONT_CANDIDATES)
    for path in candidates:
        try:
            if path.is_file():
                return ImageFont.truetype(str(path), size=size)
        except (OSError, ValueError):
            logger.debug("Could not load font %s", path, exc_info=True)
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow versions whose load_default has no size parameter.
        return ImageFont.load_default()


def _safe_text(value: object, limit: int = 240) -> str:
    """Normalize user-supplied text before passing it to Pillow."""
    text = str(value or "")
    text = "".join(char for char in text if char >= " " and char not in "\x7f")
    return text[:limit]


def draw_arabic_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: object,
    *,
    font: ImageFont.ImageFont | None = None,
    fill: str | tuple[int, int, int] = WHITE,
    anchor: str | None = None,
    direction: str | None = None,
    stroke_width: int = 0,
    stroke_fill: str | tuple[int, int, int] | None = None,
) -> None:
    """Draw a mixed-script label with the same fallback used for measurement."""
    draw_text(
        draw, xy, _safe_text(text), font=font or _font(22), anchor=anchor, direction=direction,
        fill=fill, stroke_width=max(0, int(stroke_width)), stroke_fill=stroke_fill,
    )

