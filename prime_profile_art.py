"""The built-in PRIME profile. No network requests or member data in cached art."""
import io
import math
import random
from functools import lru_cache

import cairosvg
from PIL import Image, ImageDraw, ImageOps

from profile_card_generator import (
    _draw_display_text, _fit_avatar, _fit_font, _image_from_bytes, _number, _safe_color,
)

W, H = 1200, 620
CYAN = "#55E5FF"


@lru_cache(maxsize=1)
def _sky():
    rng = random.Random(721)
    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="620">
    <defs>
      <radialGradient id="sky" cx=".22" cy=".65" r=".72">
        <stop stop-color="#cefaff"/><stop offset=".16" stop-color="#279ac9"/>
        <stop offset=".34" stop-color="#275288"/><stop offset=".54" stop-color="#17284f"/>
        <stop offset=".85" stop-color="#0b1227"/><stop offset="1" stop-color="#090e20"/>
      </radialGradient>
      <linearGradient id="moon" x2=".65" y2=".95">
        <stop stop-color="#101530"/><stop offset=".6" stop-color="#142550"/>
        <stop offset=".88" stop-color="#2361a0"/><stop offset="1" stop-color="#71eaff"/>
      </linearGradient>
    </defs>
    <rect width="1200" height="620" fill="url(#sky)"/>''']
    for _ in range(390):
        x, y = rng.randrange(1200), rng.randrange(414)
        parts.append(f'<circle cx="{x}" cy="{y}" r="{rng.choice([.6,.8,1,1.6])}" fill="white" opacity="{rng.random()*.72:.2f}"/>')
    parts.append('''<path d="M455 135l140 -69 -110 58Z M64 215l84 -40 -70 36Z" fill="#bcfaff" opacity=".68"/>
    <circle cx="248" cy="288" r="174" stroke="#8fdafa" stroke-opacity=".28" fill="none"/>''')
    for n in range(42, 0, -2):
        parts.append(f'<circle cx="248" cy="288" r="{131+n}" fill="#65eeff" opacity=".045"/>')
    parts.append('''<circle cx="248" cy="288" r="131" fill="url(#moon)" stroke="#c6ffff" stroke-width="3"/>
    <ellipse cx="248" cy="280" rx="261" ry="36" transform="rotate(-22 248 280)" stroke="#dcffff" stroke-opacity=".68" fill="none"/>
    <path d="M160 185l5 17 18 4-18 4-5 18-4-18-18-4 18-4Z" fill="white"/>''')
    for layer, color in enumerate(("#396899", "#1e416a", "#101f3d", "#090f21")):
        points = []
        for x in range(0, 1201, 4):
            y = int(335 + layer*28 - abs(x-256)*.32 + 17*math.sin(x*.036+layer*3)
                    + 8*math.sin(x*.082+layer) + rng.randrange(-5, 6))
            points.append(f"{x},{y}")
        parts.append(f'<polygon points="0,620 {" ".join(points)} 1200,620" fill="{color}"/>')
    parts.append('</svg>')
    raw = cairosvg.svg2png(bytestring="".join(parts).encode())
    return Image.open(io.BytesIO(raw)).convert("RGBA")


@lru_cache(maxsize=1)
def _shade():
    row = Image.new("L", (W, 1))
    row.putdata([int(246*min(1, max(0, (x-290)/355))) for x in range(W)])
    return row.resize((W, H))


@lru_cache(maxsize=1)
def _symbols():
    # Storefront star monogram, wallet, mic, chat, streak, rank.
    paths = [
        '<path d="M24 3.5 29.4 16l13.1 1.2-9.8 8.8 2.9 12.9L24 32.1 12.4 39l2.9-12.9-9.8-8.8L18.6 16 24 3.5Z" fill="#55e5ff" stroke="none"/><path d="M19 17.5h7.5a5.5 5.5 0 0 1 0 11H19v-11Zm0 0v14" stroke="#07111f"/>',
        '<rect x="5" y="12" width="38" height="28" rx="6"/><path d="M7 14L33 6v6m10 9H32a5 5 0 0 0 0 10h11"/>',
        '<rect x="17" y="4" width="14" height="26" rx="7"/><path d="M10 22a14 14 0 0 0 28 0M24 36v7m-6 0h12"/>',
        '<path d="M14 7h20q8 0 8 8v14q0 8-8 8H20L8 44v-9q-3-2-3-6V15q0-8 9-8ZM14 18h19M14 26h12"/>',
        '<path d="M24 43C4 43 5 22 16 15q-1 7 3 9Q27 15 23 4C45 18 44 43 24 43ZM24 43Q14 39 26 27Q35 40 24 43Z"/>',
        '<path d="M13 6h22v11a11 11 0 0 1-22 0ZM13 10H5q0 13 10 13m20-13h8q0 13-10 13m-9 5v12m-9 1h18"/>',
    ]
    icons = []
    for path, color in zip(paths, [CYAN, "#ffcf70", "#b998ff", CYAN, "#ff9167", "#ffcf70"]):
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48" fill="none" stroke="{color}" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round">{path}</svg>'
        icons.append(Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA"))
    return icons


def render(profile, avatar_bytes, background_bytes, flag_bytes, badge_bytes):
    style = profile.get("color_style") or {}
    accent = _safe_color(profile.get("accent_color") or style.get("accent"), CYAN)
    bar = _safe_color(profile.get("xp_color") or style.get("xp"), accent)
    divider = _safe_color(profile.get("divider_color") or style.get("divider"), "#28334d")
    white = _safe_color(profile.get("font_color"), "#f7faff")
    muted = "#b4c4dd"
    bg = _image_from_bytes(background_bytes)
    sky = _sky()
    if bg is not None:
        sky = sky.copy()
        sky.alpha_composite(ImageOps.fit(bg, (W, 443)))
    card = Image.composite(Image.new("RGBA", (W, H), "#090f21"), sky, _shade())
    d = ImageDraw.Draw(card)

    def label(x, y, value, size, width, color=white, anchor="mm"):
        text = " ".join(str(value).split())[:80]
        font = _fit_font(text, width, size, minimum_size=18, bold=True)
        if font.getlength(text) > width:
            while text and font.getlength(text + "…") > width:
                text = text[:-1]
            text += "…"
        _draw_display_text(d, (x, y), text, font=font, fill=color, anchor=anchor,
                           stroke_width=int(color != "#091124"), stroke_fill="#0a1124")

    icons = _symbols()
    d.rounded_rectangle((34, 30, 243, 96), 32, fill="#090f21")
    card.alpha_composite(icons[0], (46, 40))
    label(105, 63, "P R I M E", 25, 122, "#ffffff", "lm")
    card.alpha_composite(_fit_avatar(avatar_bytes, 206, accent), (924, 56))
    d.rounded_rectangle((962, 247, 1110, 294), 23, fill=accent)
    level_color = "#091124" if sum(bytes.fromhex(accent[1:])) > 380 else "#ffffff"
    label(1036, 270, f'LV. {_number(profile.get("level"))}', 27, 130, level_color)
    label(880, 135, profile.get("display_name") or "PRIME", 59, 392, white, "rm")
    label(880, 205, "@"+str(profile.get("username") or "member"), 29, 366, muted, "rm")
    flag = _image_from_bytes(flag_bytes)
    if flag:
        card.alpha_composite(ImageOps.fit(flag, (52, 34)), (828, 252))
    for i, raw in enumerate((badge_bytes or [])[:5]):
        icon = _image_from_bytes(raw)
        if icon:
            icon.thumbnail((46, 46))
            card.alpha_composite(icon, (752-56*i, 245))
    xp = max(0, _number(profile.get("xp")))
    goal = max(1, _number(profile.get("required_xp")))
    label(520, 351, f"{xp:,} / {goal:,} XP", 28, 452, "#ffffff", "lm")
    label(1146, 351, f"{min(100, xp*100//goal)}%", 28, 120, bar, "rm")
    d.rounded_rectangle((520, 382, 1146, 400), 9, fill="#28334d")
    length = min(626, 626*xp//goal)
    if length:
        d.rounded_rectangle((520, 382, 520+length, 400), min(9, length//2), fill=bar)
    d.rectangle((0, 443, W, H), fill="#0e172c")
    d.line((0, 443, W, 443), fill=divider, width=2)
    hours, mins = divmod(max(0, _number(profile.get("voice_seconds")))//60, 60)
    stats = [("الرصيد", f'{_number(profile.get("balance")):,}'), ("الصوت", f"{hours}:{mins:02d}"),
             ("الرسائل", f'{_number(profile.get("messages")):,}'), ("الستريك", _number(profile.get("streak_days"))),
             ("الترتيب", f'#{profile["rank"]}' if profile.get("rank") else "—")]
    for i, (title, value) in enumerate(stats):
        x = 120+240*i
        if i:
            d.line((x-120, 480, x-120, 582), fill=divider, width=2)
        card.alpha_composite(icons[i+1].resize((36, 36)), (x+36, 478))
        label(x-20, 494, title, 26, 104, muted)
        label(x, 558, value, 41, 208)
    mask = Image.new("L", (W, H))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W-1, H-1), 36, fill=255)
    card.putalpha(mask)
    out = io.BytesIO()
    card.save(out, format="PNG")
    out.seek(0)
    return out
