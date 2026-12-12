"""PRIME Eclipse: reusable, bounded Pillow visual components for live games."""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, replace
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageColor, ImageOps, ImageChops
from prime_games.studio import ACTIVE_PROFILE
from game_engine import draw_arabic_text, fit_text, draw_status_avatar

WIDTH, HEIGHT = 1200, 760
INK = "#070B15"
WHITE = "#F2F6FF"
MUTED = "#A2B0C8"
GOLD = "#FFCF80"
GREEN = "#73F1B4"


@dataclass(frozen=True)
class Theme:
    title: str
    subtitle: str
    accent: str
    secondary: str
    panel: str


THEMES = {
    "crystal": Theme("CRYSTAL CLASH","STRATEGY / RELIC TERRITORY","#55D7FF","#D99AFF","#18263B"),
    "math": Theme("MATH DUEL","SKILL / ARITHMETIC","#FFBD78","#86DFFF","#222438"),
    "sequence": Theme("SEQUENCE RUSH","SKILL / PATTERN","#82AFFF","#A7E4C8","#18263B"),
    "color": Theme("COLOR CIPHER","SKILL / CHROMATIC CODE","#AF98F8","#79DCE5","#251F3A"),
    "party": Theme("PRIME PARTY","LIVE / COMMUNITY CHALLENGE","#C1A8FF","#7ADBE0","#192338"),
    "geo": Theme("GEO HUNT","WORLD / EXPLORATION","#7ADDE2","#DCC18B","#172D38"),
    "mafia": Theme("MAFIA ROYALE","CITY / DEDUCTION","#B9A0F5","#D9BA7E","#1A1C30"),
    "roulette": Theme("ROULETTE ROYALE","ROYAL WHEEL","#D9BB79","#AB93ED","#211B34"),
    "heist": Theme("THE HEIST","TEAM STRATEGY","#79D3D1","#E7B76B","#172A35"),
    "vaults": Theme("BLIND VAULTS","AUCTION HALL","#B5A0EB","#7BD9D2","#242239"),
    "connect4_power": Theme("CONNECT 4 POWER","POWER ARENA","#5AE4D7","#F980A3","#14283C"),
    "uno": Theme("UNO TACTICAL", "CARD TABLE / STRATEGY", "#F9CF65", "#60D4BA", "#14252D"),
    "chairs": Theme("DANCE FLOOR", "RHYTHM / REACTION", "#B699FF", "#68E9DC", "#211B39"),
    "buckshot": Theme("BUCKSHOT / SURVIVAL", "TACTICAL / SURVIVAL", "#FF758C", "#9BD8E6", "#261D2E"),
    "xo": Theme("NEON BATTLE", "STRATEGY / ROLLING GRID", "#53E6F6", "#FA77AA", "#101D32"),
    "connect4": Theme("GRAVITY WARS", "STRATEGY / ORBITAL GRID", "#FF6B86", "#FFD16B", "#201B2E"),
    "memory": Theme("MIND ARENA", "MEMORY / RELIC COLLECTION", "#A99AFF", "#6AE7C8", "#1C1933"),
    "dice": Theme("DICE WARRIORS", "DUEL / CHANCE", "#F4A36C", "#6EE0F7", "#241D31"),
    "rps": Theme("ELEMENTAL FIGHT", "DUEL / ELEMENTS", "#F78C9C", "#86DDF3", "#211B2E"),
    "quiz": Theme("MILLIONAIRE ARENA", "QUIZ / KNOWLEDGE", "#F5C76D", "#8AB9FF", "#172239"),
    "word": Theme("SECRET VAULT", "PUZZLE / CIPHER", "#E9C577", "#76E4D3", "#20232E"),
}


def rgb(color):
    return ImageColor.getrgb(color)


def mix(a, b, weight):
    return tuple(round(x+(y-x)*weight) for x,y in zip(rgb(a),rgb(b)))


@lru_cache(maxsize=12)
def _backdrop(key, custom_theme=None):
    theme = custom_theme or THEMES[key]
    # Render static gradients at half resolution once, then copy for each game.
    w,h=WIDTH//2,HEIGHT//2
    base=Image.new("RGB",(w,h),INK)
    draw=ImageDraw.Draw(base)
    for y in range(h):
        draw.line((0,y,w,y),fill=mix(INK,theme.panel, .65*(1-y/h)))
    base=base.convert("RGBA")
    glow=Image.new("RGBA",base.size)
    d=ImageDraw.Draw(glow)
    d.ellipse((-150,-180,340,240),fill=(*rgb(theme.accent),55))
    d.ellipse((330,120,750,590),fill=(*rgb(theme.secondary),38))
    base.alpha_composite(glow.filter(ImageFilter.GaussianBlur(75)))
    base=base.resize((WIDTH,HEIGHT),Image.Resampling.BICUBIC)
    grid=Image.new("RGBA",base.size)
    d=ImageDraw.Draw(grid)
    for x in range(-HEIGHT,WIDTH,64):
        d.line((x,HEIGHT,x+HEIGHT,0),fill=(155,180,230,12),width=1)
    for x in range(0,WIDTH,32):
        for y in range(0,HEIGHT,32):
            d.point((x,y),fill=(200,220,255,35))
    base.alpha_composite(grid)
    return base


def text(draw,xy,value,size=22,color=WHITE,*,width=220,bold=False,anchor="mm"):
    value,font=fit_text(value,width,font_size=size,min_font_size=min(12,size),bold=bold)
    draw_arabic_text(draw,xy,value,font=font,fill=color,anchor=anchor)


def panel(draw,box,theme,*,edge=None,fill=None,radius=22,active=False):
    x1,y1,x2,y2=box
    draw.rounded_rectangle((x1+3,y1+7,x2+3,y2+7),radius=radius,fill="#050812")
    draw.rounded_rectangle(box,radius=radius,fill=fill or theme.panel,
                           outline=edge or "#34425C",width=3 if active else 1)
    draw.line((x1+radius,y1+2,x2-radius,y1+2),fill=edge or "#465672",width=1)


def pill(draw,box,label,theme,*,color=None,filled=False):
    x1,y1,x2,y2=box
    color=color or theme.accent
    draw.rounded_rectangle(box,radius=(y2-y1)//2,fill=color if filled else "#0B1322",outline=color,width=1)
    text(draw,((x1+x2)//2,(y1+y2)//2),label,15,INK if filled else color,width=x2-x1-14,bold=True)


def progress(draw,box,current,maximum,color):
    x1,y1,x2,y2=box
    draw.rounded_rectangle(box,radius=5,fill="#080D19",outline="#39465C")
    fraction=max(0,min(1,current/max(1,maximum)))
    end=x1+3+int((x2-x1-6)*fraction)
    if end>x1+3:
        draw.rounded_rectangle((x1+3,y1+3,end,y2-3),radius=3,fill=color)


def scene(key,session,*,title=None,subtitle=None):
    theme=THEMES[key]
    settings=ACTIVE_PROFILE.get() or {}
    theme=replace(theme,accent=settings.get('accent') or theme.accent,secondary=settings.get('secondary') or theme.secondary)
    image=_backdrop(key,theme).copy()
    if settings.get('background'):
        try:
            with Image.open(io.BytesIO(settings['background'])) as source:
                art=ImageOps.fit(source.convert('RGBA'),image.size)
                image=Image.blend(image,art,.19)
        except (OSError,ValueError):
            pass
    # Internal metadata survives Pillow resize; it is not written as PNG text.
    image.info["_eclipse_scene"]=(key,theme)
    d=ImageDraw.Draw(image)
    text(d,(36,34),"PRIME / ARCADE",17,theme.accent,width=220,bold=True,anchor="lm")
    text(d,(1164,34),f"SESSION #{session.get('id','—')}",16,MUTED,width=225,anchor="rm")
    text(d,(600,55),title or theme.title,39,WHITE,width=650,bold=True)
    text(d,(600,102),subtitle or theme.subtitle,16,MUTED,width=650)
    d.line((36,128,1164,128),fill="#35425C",width=1)
    d.line((490,128,710,128),fill=theme.accent,width=3)
    return image,theme


def player_card(image,theme,session,names,avatars,index,*,symbol,metric,detail,charge=None):
    players=session.get("players",[])
    uid=players[index] if index<len(players) else None
    active=uid is not None and session.get("status")=="active" and uid==session.get("current_player_id")
    winner=uid is not None and uid==session.get("winner_id")
    x=32 if index==0 else 928
    color=theme.accent if index==0 else theme.secondary
    d=ImageDraw.Draw(image)
    panel(d,(x,156,x+240,628),theme,edge=GOLD if winner else color if active else "#34425C",active=active or winner)
    pill(d,(x+38,174,x+202,208),"VICTOR" if winner else "YOUR TURN" if active else f"PLAYER 0{index+1}",theme,color=GOLD if winner else color,filled=active or winner)
    avatar=avatars[index] if index<len(avatars) else Image.new("RGBA",(92,92),"#29364F")
    draw_status_avatar(image,avatar,(x+74,230),92,status="winner" if winner else "target" if active else "alive")
    d=ImageDraw.Draw(image)
    text(d,(x+120,350),names[index] if index<len(names) else f"Player {index+1}",24,WHITE,width=204,bold=True)
    text(d,(x+120,394),symbol,40,color,width=204,bold=True)
    text(d,(x+120,449),metric,24,WHITE,width=204,bold=True)
    text(d,(x+120,483),detail,15,MUTED,width=204)
    if charge is not None:
        progress(d,(x+28,522,x+212,535),charge[0],charge[1],color)
    d.line((x+28,565,x+212,565),fill="#35425C")
    text(d,(x+120,596),"ACTIVE" if active else "MATCH COMPLETE" if winner else "STANDBY",16,color if active or winner else MUTED,width=204,bold=True)


def footer(image,theme,session,names,info):
    d=ImageDraw.Draw(image)
    panel(d,(32,658,1168,728),theme,edge="#3D4C65",radius=18)
    players=session.get("players",[])
    status=session.get("status")
    winner=session.get("winner_id")
    if winner is not None and winner in players:
        i=players.index(winner)
        headline="الفائز: "+(names[i] if i<len(names) else str(i+1))
        color=GOLD
    elif status=="finished":
        headline="تعادل";color=MUTED
    elif status=="cancelled":
        headline="انتهت الجلسة";color=MUTED
    else:
        headline=info;color=theme.accent
    text(d,(600,693),headline,23,color,width=1040,bold=True)
    return image


def victory_gif(image,max_bytes=3*1024*1024):
    """Short bounded victory sweep. Returns bytes or None for PNG fallback."""
    if (ACTIVE_PROFILE.get() or {}).get("motion") is False:
        return None
    base=image.convert("RGB").resize((900,570),Image.Resampling.LANCZOS)
    frames=[]
    for n in range(6):
        frame=base.convert("RGBA")
        layer=Image.new("RGBA",frame.size)
        d=ImageDraw.Draw(layer)
        strength=(35,65,100,65,35,10)[n]
        d.rounded_rectangle((8,8,891,561),radius=20,outline=(255,207,128,strength),width=5)
        # All frames carry the same final board; no private state or flashing text.
        for i in range(14):
            x=32+(i*67+n*5)%836
            y=22+(i*29+n*3)%42
            d.ellipse((x,y,x+3,y+3),fill=(255,227,160,strength))
        frame.alpha_composite(layer)
        frames.append(frame.convert("RGB").quantize(colors=96))
    buffer=io.BytesIO()
    frames[0].save(buffer,format="GIF",save_all=True,append_images=frames[1:],
                   duration=[150,150,150,150,150,900],loop=0,disposal=2,optimize=True)
    data=buffer.getvalue()
    return data if len(data)<=max_bytes else None


def round_gif(image,max_bytes=3*1024*1024):
    """Opt-in animation of unchanged background pixels; never redraw game state."""
    settings=ACTIVE_PROFILE.get() or {}
    if not settings.get("round_motion") or not settings.get("motion",True):
        return None
    raw=settings.get("background")
    meta=image.info.get("_eclipse_scene")
    base=image.convert("RGB")
    if base.width>1200:
        base.thumbnail((1200,850))
    base=base.resize((900,570),Image.Resampling.LANCZOS)
    frames=[]
    if raw and meta:
        key,theme=meta
        with Image.open(io.BytesIO(raw)) as source:
            if getattr(source,"n_frames",1)>1:
                def backdrop():
                    art=ImageOps.fit(source.convert("RGBA"),(WIDTH,HEIGHT))
                    mixed=Image.blend(_backdrop(key,theme),art,.19).convert("RGB")
                    return mixed.resize(image.size,Image.Resampling.LANCZOS)
                initial=backdrop()
                diff=ImageChops.difference(image.convert("RGB"),initial)
                a,b,c=diff.split()
                mask=ImageChops.lighter(ImageChops.lighter(a,b),c).point(lambda v:255 if v==0 else 0)
                mask=mask.filter(ImageFilter.MinFilter(5)).resize(base.size,Image.Resampling.NEAREST)
                if mask.getbbox():
                    for i in range(min(6,source.n_frames)):
                        source.seek(i)
                        other=backdrop().resize(base.size,Image.Resampling.LANCZOS)
                        frames.append(Image.composite(other,base,mask))
    if not frames:
        # A narrow transition border, leaving all public game information intact.
        for i in range(4):
            frame=base.copy()
            d=ImageDraw.Draw(frame)
            x=20+i*210
            d.line((x,7,min(880,x+190),7),fill=GOLD,width=3)
            frames.append(frame)
    frames=[frame.quantize(colors=128) for frame in frames]
    output=io.BytesIO()
    frames[0].save(output,"GIF",save_all=True,append_images=frames[1:],duration=220,
                   loop=0,disposal=2,optimize=True)
    data=output.getvalue()
    return data if len(data)<=max_bytes else None
