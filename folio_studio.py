"""Still-image studio. No timers, animation frames or background workers."""
import colorsys
import io
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

SIZES = {"portrait": (1024, 1536), "square": (1080, 1080), "wide": (1600, 900),
         "panorama": (1800, 650), "mini": (1200, 480)}
ART = "dunes tide midnight grove sakura orbit aurora spire snow west koi neon".split()
SKINS = "royal obsidian sakura motor cosmic passport crystal knight cyber minimal arabian collector".split()
FIELDS = "avatar name handle level xp messages rank balance voice streak joined flag badges bio quote".split()
FEATURES = ("editor", "palette", "layout", "evolution")
TIERS = ("common", "uncommon", "rare", "epic", "legendary", "mythic", "exclusive")
RANGES = {"x": (0, 100, 50), "y": (0, 100, 50), "zoom": (100, 300, 100),
          "rotation": (-180, 180, 0), "brightness": (20, 180, 100), "contrast": (20, 180, 100),
          "saturation": (0, 200, 100), "blur": (0, 18, 0), "opacity": (0, 100, 100), "fade": (0, 65, 25)}


def clean(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("size"), str) or raw["size"] not in SIZES:
        raise ValueError("invalid_studio")
    result = {"size": raw["size"]}
    for key, (lo, hi, default) in RANGES.items():
        v = raw.get(key, default)
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError("invalid_adjustment")
        result[key] = v
    for key, choices in (("skin", SKINS), ("mode", ["original", "smart", "manual"])):
        result[key] = raw.get(key) if raw.get(key) in choices else choices[0]
    result["hide"] = [k for k in FIELDS if isinstance(raw.get("hide"), list) and k in raw["hide"]]
    for key in ("bio", "quote"):
        result[key] = " ".join(str(raw.get(key) or "").split())[:80]
    for key in ("accent", "text", "track", "base"):
        if re.fullmatch("#[a-fA-F0-9]{6}", str(raw.get(key, ""))):
            result[key] = raw[key]
    result["evolution"] = raw.get("evolution") is True
    return result


def rules(meta):
    r = meta.get("studio_rules") or {}
    if not isinstance(r, dict):
        raise ValueError("invalid_rules")
    role = str(r.get("role") or "").strip()
    if role and not re.fullmatch("[0-9]{1,20}", role):
        raise ValueError("invalid_role")
    out = {"role": role, "tier": r.get("tier") if r.get("tier") in TIERS else "common",
           "locked": [k for k in FIELDS if isinstance(r.get("locked"), list) and k in r["locked"]]}
    for key in (*FEATURES, "minimum", "limit"):
        n = r.get(key, 0)
        if type(n) is not int or not 0 <= n <= 1000000:
            raise ValueError("invalid_rule")
        out[key] = n
    return out


def features(cfg):
    return {"layout", *({"editor"} if any(cfg[k] != rng[2] for k, rng in RANGES.items()) else set()),
            *({"palette"} if cfg["mode"] != "original" else set()),
            *({"evolution"} if cfg["evolution"] else set())}


def photo_fit(im, size, cfg):
    w, h = size
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((2048, 2048))
    angle = cfg["rotation"]
    # Inverse-map the requested viewport. Its four corners stay inside the source.
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    rw, rh = abs(c)*w + abs(s)*h, abs(s)*w + abs(c)*h
    f = min(im.width/rw, im.height/rh)*100/cfg["zoom"]
    x = rw*f/2 + (im.width-rw*f)*cfg["x"]/100
    y = rh*f/2 + (im.height-rh*f)*cfg["y"]/100
    im = im.transform(size, Image.Transform.AFFINE,
                      (c*f, s*f, x-f*(c*w+s*h)/2, -s*f, c*f, y-f*(-s*w+c*h)/2),
                      Image.Resampling.BICUBIC)
    for key, op in (("brightness", ImageEnhance.Brightness), ("saturation", ImageEnhance.Color),
                    ("contrast", ImageEnhance.Contrast)):
        if cfg[key] != 100:
            im = op(im).enhance(cfg[key]/100)
    return im.filter(ImageFilter.GaussianBlur(cfg["blur"])) if cfg["blur"] else im


def palette(image):
    sample = image.resize((32, 32)).quantize(colors=8).convert("RGB")
    def weight(pair):
        count, rgb = pair
        h, s, v = colorsys.rgb_to_hsv(*(x/255 for x in rgb))
        return count**.5 * (.15+s) * (.1+v)
    rgb = max(sample.getcolors(), key=weight)[1]
    hue, sat, _ = colorsys.rgb_to_hsv(*(v/255 for v in rgb))
    def color(s, v):
        return "#%02x%02x%02x" % tuple(round(i*255) for i in colorsys.hsv_to_rgb(hue, s, v))
    return color(min(.67, sat), 1), color(.55, .14)


def render(profile, template, config, avatar, background, flag, badges, raw_frame=None):
    from profile_card_generator import _image_from_bytes, _fit_avatar, _fit_font, _draw_display_text
    cfg = clean(config)
    meta, style = template["metadata"], template.get("style", {})
    key = str(template.get("slug", "")).removeprefix("folio-")
    hide = set(cfg["hide"]) - set(rules(meta)["locked"])
    w, h = SIZES[cfg["size"]]
    vertical = h >= w
    aw, ah = (w, int(h*.37)) if vertical else (int(w*.38), h)
    if key in ART and template.get("asset_path") == f"assets/profile_templates/folio-{key}.webp":
        with Image.open(Path(__file__).parent / "assets" / "profile_templates" / "studio" / (key+".webp")) as src:
            art = src.convert("RGB")
    else:
        art = _image_from_bytes(raw_frame)
        if art is None:
            return None
        slot = meta.get("background_area", {})
        x, y = int(slot.get("x", 0)), int(slot.get("y", 0))
        art = art.crop((x, y, x+max(1, min(2048, int(slot.get("width", art.width)))),
                       y+max(1, min(1600, int(slot.get("height", art.height)))))).convert("RGB")
    original = ImageOps.fit(art, (aw, ah))
    photo = _image_from_bytes(background)
    adjusted = photo_fit(photo if photo is not None else art, (aw, ah), cfg)
    scene = Image.blend(original, adjusted, cfg["opacity"]/100)
    from profile_card_generator import _safe_color
    accent, base = _safe_color(style.get("accent"), "#EDC67A"), _safe_color(style.get("deep"), "#111523")
    if cfg["mode"] == "smart":
        accent, base = palette(scene)
    manual = cfg if cfg["mode"] == "manual" else {}
    accent, base = manual.get("accent", accent), manual.get("base", base)
    text, track = manual.get("text", "#FAFAFA"), manual.get("track", accent)
    skin = cfg["skin"]
    level = int(profile.get("level") or 0)
    stage = sum(level >= i for i in (10, 25, 50, 100, 200)) if cfg["evolution"] else 0
    im = Image.new("RGB", (w, h), base)
    if cfg["fade"]:
        n = max(1, int((ah if vertical else aw)*cfg["fade"]/100))
        gradient = Image.linear_gradient("L")
        if not vertical:
            gradient = gradient.transpose(Image.Transpose.ROTATE_90)
        size = (aw, n) if vertical else (n, ah)
        scene.paste(base, (aw-size[0], ah-size[1], aw, ah), gradient.resize(size))
    im.paste(scene)
    draw = ImageDraw.Draw(im, "RGBA")
    unit = min(w, h)
    pad = int(unit*.043)
    font = "tech" if skin in ("motor", "cyber") else "elegant" if skin in ("royal", "arabian") else "modern"

    def label(value, x, y, width, size, color=text, bold=False):
        value = str(value)
        face = _fit_font(value, int(width), max(10, int(size)), bold=bold, font_family=font,
                         use_family_for_arabic=False)
        _draw_display_text(draw, (int(x), int(y)), value, font=face, fill=color, anchor="mm",
                           stroke_width=1, stroke_fill="#080B12")

    if skin == "obsidian":
        draw.polygon([(w//2,h),(w,h//2),(w,h)],fill="#00000065")
    if skin == "collector":
        draw.rounded_rectangle((21,21,w-22,h-22),18,outline=accent+"AA",width=2)
    if stage >= 1:
        for gap in range(3,18,3):
            draw.rounded_rectangle((14+gap,14+gap,w-15-gap,h-15-gap),20,
                                   outline=accent+format(40-gap*2, "02x"),width=3)
    if skin != "minimal":
        draw.rounded_rectangle((13, 13, w-14, h-14), 24, outline=accent+"AA", width=2+stage//2)
    if skin in ("royal", "arabian", "collector") or stage >= 2:
        for x in (36, w-37):
            for y in (36, h-37):
                draw.regular_polygon((x, y, 11), 4, fill=accent)
                if skin == "arabian":
                    draw.regular_polygon((x, y, 14), 4, rotation=45, outline=accent)
    if skin in ("cosmic", "sakura"):
        for i in range(32):
            x, y = (i*157+64)%aw, (i*i*61+65)%ah
            draw.regular_polygon((x, y, 3+i%6), 5 if skin == "sakura" else 4,
                                 rotation=i*17, fill=("#FFCCD8" if skin=="sakura" else accent)+"AA")
    if skin in ("motor", "cyber"):
        for i in range(6):
            x = w-pad-35-i*16
            draw.polygon([(x, 24), (x+10, 24), (x, 42), (x-10, 42)], fill=accent)
    if skin == "passport":
        for i in range(38):
            x = pad+i*6
            draw.line((x, ah-pad-18, x, ah-pad), fill=accent, width=1+i%4)
    if "avatar" not in hide:
        size = int(unit*(.20 if vertical else .37))
        cx, cy = (w//2, ah) if vertical else (aw//2, h//2)
        radius = size//2+14
        if stage or skin in ("crystal", "knight"):
            for k in range(1+stage):
                r = radius+5*k
                draw.regular_polygon((cx, cy, r*1.12), 6 if skin=="knight" else 12,
                                     rotation=15*k, outline=accent+"A0")
        av = _fit_avatar(avatar, size, accent, accent)
        im.paste(av, (cx-av.width//2, cy-av.height//2), av)
        if stage >= 4:
            y = cy-radius-26
            draw.polygon([(cx-25,y-22),(cx-10,y-12),(cx,y-30),(cx+10,y-12),
                          (cx+25,y-22),(cx+19,y),(cx-19,y)], fill=accent)
    else:
        size = 0
    if "flag" not in hide:
        badge = _image_from_bytes(flag)
        if badge:
            im.paste(ImageOps.fit(badge, (70, 44)), (aw-112, 46))
    if "badges" not in hide:
        for i, raw in enumerate((badges or [])[:5]):
            badge = _image_from_bytes(raw)
            if badge:
                badge = ImageOps.fit(badge, (43, 43))
                im.paste(badge, (42+i*50, 46), badge)
    left = pad if vertical else aw+pad
    width = w-left-pad
    middle = left + width//2
    top = ah+size//2+pad if vertical else pad+16
    rows = []
    for k, value, weight in (
        ("name", profile.get("display_name") or profile.get("username") or "AIGES", 1.5),
        ("handle", "@"+str(profile.get("username") or "member").lstrip("@"), .85),
        ("bio", cfg["bio"], .85), ("quote", cfg["quote"], .8)):
        if value and k not in hide:
            rows.append((k, value, weight))
    xp, goal = int(profile.get("xp") or 0), max(1, int(profile.get("required_xp") or 1))
    parts = []
    if "level" not in hide:
        parts.append(f"LV. {level}")
    if "xp" not in hide:
        parts.append(f"{xp:,} / {goal:,} XP")
    if parts:
        rows.append(("progress", "    ·    ".join(parts), 1.45 if "xp" not in hide else 1.85))
    stats = [(title, value) for k, title, value in (
        ("rank","الترتيب", "#"+str(profile.get("rank") or "—")),
        ("messages","الرسائل", f"{int(profile.get('messages') or 0):,}"),
        ("voice","الصوت", str(int(profile.get("voice_seconds") or 0)//3600)+"h"),
        ("balance","الرصيد", f"{int(profile.get('balance') or 0):,}"),
        ("streak","التتابع", str(profile.get("streak_days") or 0)),
        ("joined","الانضمام", profile.get("joined"))) if k not in hide and value]
    columns = 3 if vertical and len(stats)>3 else max(1,len(stats))
    count = math.ceil(len(stats)/columns)
    if stats:
        rows.append(("stats", "", 2.35*count))
    if profile.get("edition"):
        rows.append(("edition", profile["edition"], .7))
    step = (h-pad-top)/max(1, sum(r[2] for r in rows))
    for k, value, weight in rows:
        rh = step*weight
        y = top+rh*.5
        if k == "stats":
            for j in range(count):
                cells = stats[j*columns:(j+1)*columns]
                cw, ch = width/len(cells), rh/count
                for i, (title, number) in enumerate(cells):
                    x, yy = left+cw*i, top+ch*j
                    if skin != "minimal":
                        draw.rounded_rectangle((x+4, yy+4, x+cw-4, yy+ch-4),
                            3 if skin in ("motor","passport","cyber") else 15,
                            fill=accent+("29" if skin=="crystal" else "0C"), outline=accent+"55")
                    label(title, x+cw/2, yy+ch*.30, cw-18, min(32, ch*.23), accent)
                    label(number, x+cw/2, yy+ch*.68, cw-18, min(48, ch*.32), text, True)
        elif k == "progress":
            label(value, middle, top+rh*(.34 if "xp" not in hide else .5), width, min(42,rh*.34), accent, True)
            if "xp" not in hide:
                n = 30 if skin in ("cyber","motor","knight") else 1
                for i in range(n):
                    x = left+i*width/n
                    length = width/n-(4 if n>1 else 0)
                    a = top+rh*.70
                    b = a+min(22,rh*.15)
                    draw.rounded_rectangle((x,a,x+length,b), 8, fill="#FFFFFF24")
                    fill = length*max(0,min(1,xp/goal*n-i))
                    if fill >= 1:
                        draw.rounded_rectangle((x,a,x+fill,b), 8, fill=track)
        else:
            label(value, middle, y, width-10, min(76 if k=="name" else 36, rh*.65),
                  accent if k in ("quote","edition") else text, k=="name")
        top += rh
    output = io.BytesIO()
    im.save(output, "PNG", compress_level=3)
    output.seek(0)
    return output
