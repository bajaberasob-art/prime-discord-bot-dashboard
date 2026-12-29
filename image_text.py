"""Local, Unicode-aware text layout for Pillow image renderers."""

from functools import lru_cache
from pathlib import Path
import unicodedata

from arabic_reshaper import ArabicReshaper
from bidi.algorithm import get_display
from fontTools.ttLib import TTFont, TTLibError
from PIL import ImageFont
import regex


FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
NOTO = Path("/usr/share/fonts/truetype/noto")
GRAPHEME = regex.compile(r"\X")
_ARABIC = regex.compile(r"\p{Script=Arabic}")
_KANA = regex.compile(r"[\p{Script=Hiragana}\p{Script=Katakana}]")
_HANGUL = regex.compile(r"\p{Script=Hangul}")
_JOINERS = {"\u200c", "\u200d", "\ufe0e", "\ufe0f"}
_RESHAPER = ArabicReshaper(configuration={
    "delete_harakat": False, "shift_harakat_position": True, "delete_tatweel": False,
})


def clean_text(value):
    text = str(value) if value is not None else ""
    cleaned = "".join(
        " " if char in "\r\n\t" else char
        for char in text
        if char in _JOINERS or char in "\r\n\t" or unicodedata.category(char) not in {"Cc", "Cf", "Cs"}
    )
    # Decorative mathematical alphabets are ordinary letters in Discord names.
    return unicodedata.normalize("NFC", "".join(
        unicodedata.normalize("NFKC", char) if "\U0001d400" <= char <= "\U0001d7ff" else char
        for char in cleaned
    ))


@lru_cache(maxsize=48)
def coverage(path, index=0):
    try:
        with TTFont(path, fontNumber=index, lazy=True) as font:
            return frozenset(key for key, glyph in (font.getBestCmap() or {}).items() if glyph != ".notdef")
    except (OSError, ValueError, IndexError, TTLibError):
        return frozenset()


def _covered(cluster, supported):
    return all(char in _JOINERS or (char != "\ufffd" and ord(char) in supported) for char in cluster)


def _fallback_faces(text, bold=False):
    style = "Bold" if bold else "Regular"
    index = 0 if _KANA.search(text) else 1 if _HANGUL.search(text) else 2
    candidates = [
        (NOTO / f"NotoSansArabic-{style}.ttf", 0),
        (FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), 0),
        (Path("/usr/share/fonts/opentype/noto") / f"NotoSansCJK-{style}.ttc", index),
        (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), index),
        (NOTO / "NotoSansSymbols2-Regular.ttf", 0),
        (FONT_DIR / "NotoEmoji.ttf", 0),
    ]
    return tuple(dict.fromkeys((str(path), index) for path, index in candidates if path.is_file()))


def readable_text(value, faces):
    text = clean_text(value)
    maps = tuple(coverage(path, index) for path, index in faces)
    result = []
    for cluster in GRAPHEME.findall(text):
        if any(_covered(cluster, supported) for supported in maps):
            result.append(cluster)
            continue
        simple = unicodedata.normalize("NFKC", cluster)
        if any(_covered(simple, supported) for supported in maps):
            result.append(simple)
        else:
            # Keep the supported base of a cluster when only an adornment is missing.
            result.append("".join(char for char in simple if char not in _JOINERS
                                  and any(_covered(char, supported) for supported in maps)) or "…")
    return "".join(result)


def readable_name(display_name, username=None, fallback="Member"):
    for candidate in (display_name, username):
        if candidate:
            shown = readable_text(candidate, _fallback_faces(str(candidate)))
            if shown.strip("… "):
                return shown.strip()
    return fallback


def visual_text(text, direction=None):
    shaped = _RESHAPER.reshape(clean_text(text))
    return get_display(shaped, base_dir={"ltr": "L", "rtl": "R"}.get(direction))


@lru_cache(maxsize=96)
def _load(path, index, size):
    return ImageFont.truetype(path, size, index=index, layout_engine=ImageFont.Layout.BASIC)


def text_runs(value, font, *, direction=None):
    raw = clean_text(value)
    path = getattr(font, "path", None)
    primary = (str(path), getattr(font, "index", 0)) if isinstance(path, (str, Path)) else None
    bold = "bold" in font.getname()[1].lower() if hasattr(font, "getname") else False
    faces = tuple(dict.fromkeys((primary,) + _fallback_faces(raw, bold))) if primary else _fallback_faces(raw, bold)
    if primary and _covered(raw, coverage(*primary)) and font.layout_engine == ImageFont.Layout.RAQM:
        options = {"direction": direction} if direction else {}
        if _ARABIC.search(raw):
            options["language"] = "ar"
        return [(raw, font, options)]

    visual = visual_text(readable_text(raw, faces), direction)
    runs = []
    for cluster in GRAPHEME.findall(visual):
        face = next((face for face in faces if _covered(cluster, coverage(*face))), None)
        if face is None:
            cluster = "…"
            face = next((face for face in faces if _covered(cluster, coverage(*face))), None)
        run_font = _load(*face, font.size) if face else font
        if runs and runs[-1][1] is run_font:
            runs[-1] = (runs[-1][0] + cluster, run_font, {})
        else:
            runs.append((cluster, run_font, {}))
    return runs


def text_width(value, font):
    return sum(face.getlength(text, **options) for text, face, options in text_runs(value, font))


def ellipsize(value, width, font):
    text = clean_text(value)
    if text_width(text, font) <= width:
        return text
    if text_width("…", font) > width:
        return ""
    clusters = GRAPHEME.findall(text)
    while clusters and text_width("".join(clusters) + "…", font) > width:
        clusters.pop()
    return "".join(clusters).rstrip() + "…"


def draw_text(draw, xy, value, *, font, anchor=None, direction=None, **style):
    runs = text_runs(value, font, direction=direction)
    if not runs:
        return
    if len(runs) == 1:
        text, face, options = runs[0]
        draw.text(xy, text, font=face, anchor=anchor, **options, **style)
        return

    x, y = xy
    horizontal, vertical = anchor or "la"
    widths = [face.getlength(text, **options) for text, face, options in runs]
    x -= sum(widths) * {"l": 0, "m": 0.5, "r": 1}[horizontal]
    ascent, descent = font.getmetrics()
    if vertical in {"t", "b"}:
        boxes = [face.getbbox(text, anchor="ls") for text, face, _ in runs]
        y -= min(box[1] for box in boxes) if vertical == "t" else max(box[3] for box in boxes)
    else:
        y += {"a": ascent, "s": 0, "d": -descent, "m": (ascent - descent) / 2}[vertical]
    for (text, face, options), width in zip(runs, widths):
        draw.text((x, y), text, font=face, anchor="ls", **options, **style)
        x += width
