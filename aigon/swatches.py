"""Render a private preview of the color swatches available to a member."""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .store import color_code

FONT = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "DejaVuSans-Bold.ttf"


def preview(keys, items):
    columns = min(len(keys), 8)
    rows = (len(keys) + columns - 1) // columns
    image = Image.new("RGB", (columns * 100 + 16, rows * 72 + 16), "#141218")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), 27)
    for index, key in enumerate(keys):
        hex_code = color_code(key, items[key])
        start = tuple(bytes.fromhex(hex_code[1:]))
        secondary = items[key].get("secondary_hex")
        end = tuple(bytes.fromhex(secondary[1:])) if secondary else start
        red, green, blue = [(first + last)/2 for first,last in zip(start,end)]
        luminance = (.2126 * red + .7152 * green + .0722 * blue) / 255
        ink = "#141218" if luminance > 0.53 else "#ffffff"
        x, y = 12 + index % columns * 100, 12 + index // columns * 72
        if secondary:
            line = Image.new("RGB", (92, 1))
            for column in range(92):
                line.putpixel((column, 0), tuple(round(first + (last-first)*column/91)
                                                   for first,last in zip(start,end)))
            mask = Image.new("L", (92, 65))
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, 91, 64), radius=12, fill=255)
            image.paste(line.resize(mask.size), (x,y), mask)
        else:
            draw.rounded_rectangle((x, y, x+91, y+64), radius=12, fill=hex_code)
        draw.text((x+46, y+32), key, fill=ink, font=font, anchor="mm")
    output = BytesIO()
    image.save(output, "PNG")
    output.seek(0)
    return output
