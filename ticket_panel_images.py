"""Validated ticket panel banners stored with their own panel."""
from __future__ import annotations

import base64
import binascii
import io
import re
import warnings

from PIL import Image, ImageOps

THUMBNAIL_FILENAME = "aiges-ticket-thumb.webp"
MAX_DATA_URI = 180_000
MAX_PIXELS = 16_000_000
_FORMATS = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}


def normalize_ticket_thumbnail(value: str | None) -> str:
    """Return a sanitized, bounded WebP data URL; empty means remove."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or len(value) > MAX_DATA_URI:
        raise ValueError("حجم صورة اللوحة كبير جداً")
    match = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", value)
    if not match:
        raise ValueError("اختر صورة PNG أو JPG أو WebP من جهازك")
    try:
        raw = base64.b64decode(match.group(2), validate=True)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if (source.format != _FORMATS[match.group(1)]
                        or source.width * source.height > MAX_PIXELS):
                    raise ValueError("نوع الصورة أو أبعادها غير صالحة")
                image = ImageOps.exif_transpose(source).convert("RGBA")
                image.thumbnail((1024, 640), Image.Resampling.LANCZOS)
                # Keep the original aspect ratio; fit the existing bounded data URI.
                for _ in range(4):
                    for quality in (85, 72, 58):
                        output = io.BytesIO()
                        image.save(output, format="WEBP", quality=quality, method=4)
                        data = "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode("ascii")
                        if len(data) <= MAX_DATA_URI:
                            return data
                    image.thumbnail((max(1, int(image.width * .8)), max(1, int(image.height * .8))),
                                    Image.Resampling.LANCZOS)
        raise ValueError("حجم صورة اللوحة كبير جداً")
    except (OSError, binascii.Error, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("تعذر قراءة صورة اللوحة") from exc


def ticket_thumbnail_bytes(value: str) -> bytes:
    """Decode the server-normalised image stored in the panel row."""
    prefix = "data:image/webp;base64,"
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) > MAX_DATA_URI:
        raise ValueError("صورة اللوحة غير صالحة")
    return base64.b64decode(value[len(prefix):], validate=True)
