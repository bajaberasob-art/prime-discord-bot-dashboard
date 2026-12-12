"""Distinct Eclipse layouts for XO, Gravity Wars and Mind Arena."""
from __future__ import annotations

import math
from PIL import Image, ImageDraw
from prime_games.visual_kit import (scene,panel,pill,text,player_card,footer,progress,
                                    WHITE,MUTED,GOLD,GREEN,mix)


def _grid_mark(d,cx,cy,mark,color,r):
    # Draw the symbols rather than relying on emoji/font availability.
    if mark=="X":
        for width,shade in ((12,mix(color,"#101D32",.65)),(7,color),(2,WHITE)):
            d.line((cx-r,cy-r,cx+r,cy+r),fill=shade,width=width)
            d.line((cx-r,cy+r,cx+r,cy-r),fill=shade,width=width)
    else:
        d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=color,width=9)
        d.ellipse((cx-r+4,cy-r+4,cx+r-4,cy+r-4),outline=WHITE,width=2)


def xo(session,names,avatars):
    s=session["state"]
    board=s.get("board") or [None]*9
    size=5 if len(board)==25 else 3
    target=4 if size==5 else 3
    tactical=bool(s.get("xo_mode"))
    title="GRAND ARENA" if size==5 else "NEON BATTLE" if tactical else "INFINITE CLASSIC"
    image,t=scene("xo",session,title=title,subtitle=f"{size} × {size} / CONNECT {target} / MOVE {s.get('moves',0)}" if tactical else "ROLLING GRID / CLASSIC")
    used=s.get("freeze_used",[])
    pieces=s.get("pieces") or {m:[i for i,v in enumerate(board) if v==m] for m in ("X","O")}
    for i,mark in enumerate(("X","O")):
        player_card(image,t,session,names,avatars,i,symbol=mark,
                    metric=f"{board.count(mark)}/{target} PIECES",detail=("FREEZE OFF" if not s.get("studio_rules",{}).get("freeze",True) else "FREEZE USED" if mark in used else "FREEZE READY") if tactical else "CLASSIC RULES",
                    charge=(board.count(mark),target))
    d=ImageDraw.Draw(image)
    panel(d,(286,156,914,628),t,edge="#53667F")
    cell=130 if size==3 else 78
    x0=600-size*cell//2
    y0=190
    oldest={p[0] for p in pieces.values() if len(p)>=target}
    for i,mark in enumerate(board):
        x=x0+(i%size)*cell;y=y0+(i//size)*cell
        box=(x,y,x+cell-7,y+cell-7)
        frozen=i==s.get("blocked")
        won=i in s.get("winning_line",[])
        last=i==s.get("last_move")
        color=t.accent if mark=="X" else t.secondary if mark=="O" else "#425674"
        edge=GREEN if won else "#C2EEFF" if frozen else color
        d.rounded_rectangle(box,radius=14 if size==3 else 9,fill="#24465C" if frozen else "#0C1525",
                            outline=edge,width=4 if won or last or frozen else 2)
        cx=(box[0]+box[2])//2;cy=(box[1]+box[3])//2
        if mark:
            _grid_mark(d,cx,cy-3,mark,color,cell//4)
            if i in oldest and not won:
                d.line((x+10,box[3]-7,box[2]-10,box[3]-7),fill=GOLD,width=3)
        else:
            text(d,(cx,cy),"ICE" if frozen else i+1,20,edge,width=cell-12,bold=frozen)
    text(d,(600,609),"GOLD MARK = NEXT OUT" if oldest else "PLACE YOUR SYMBOL",14,MUTED,width=540)
    return footer(image,t,session,names,"صل الرموز • الخانة الذهبية هي القطعة القادمة للإزالة")


def connect4(session,names,avatars):
    s=session["state"];board=s.get("board") or [None]*42
    image,t=scene("connect4",session,subtitle="ORBITAL GRID / 7 × 6 / CONNECT FOUR")
    players=session.get("players",[])
    for i,mark in enumerate(("R","Y")):
        uid=str(players[i]) if i<len(players) else ""
        available="flip" not in s.get("arena_used",{}).get(uid,[]) and s.get("studio_rules",{}).get("flip",True)
        player_card(image,t,session,names,avatars,i,symbol="RED" if i==0 else "GOLD",
                    metric=f"{board.count(mark)} DISCS",detail=("FLIP READY" if available else "FLIP USED") if s.get("arena_v2") else "CLASSIC RULES")
    d=ImageDraw.Draw(image)
    panel(d,(286,156,914,628),t,edge="#5A526D",fill="#151D31")
    up=s.get("gravity")=="up"
    pill(d,(460,168,740,199),"GRAVITY UP" if up else "GRAVITY DOWN",t,color=t.secondary)
    step=59;x0=600-(7*step)//2;y0=228
    for col in range(7):
        text(d,(x0+col*step+step//2,213),col+1,15,MUTED,width=45)
    last=s.get("last_move") or {}
    for i,mark in enumerate(board):
        row,col=divmod(i,7)
        cx=x0+col*step+step//2;cy=y0+row*step+step//2
        color=t.accent if mark=="R" else t.secondary
        won=i in s.get("winning_line",[])
        recent=last.get("row")==row and last.get("column")==col
        d.ellipse((cx-26,cy-26,cx+26,cy+26),fill="#070C17",outline=GREEN if won else "#42506A",width=4 if won else 2)
        if mark:
            d.ellipse((cx-22,cy-22,cx+22,cy+22),fill=mix(color,"#151D31",.35),outline=color,width=3)
            d.arc((cx-17,cy-17,cx+17,cy+17),205,330,fill=WHITE,width=2)
            d.ellipse((cx-7,cy-7,cx+7,cy+7),fill=color)
        if recent:
            d.ellipse((cx-28,cy-28,cx+28,cy+28),outline=WHITE,width=2)
    text(d,(600,606),"FLIP THE FIELD" if s.get("arena_v2") else "FOUR IN A LINE",15,MUTED,width=500)
    return footer(image,t,session,names,"الجاذبية للأعلى" if up else "الجاذبية للأسفل")


# Vector glyphs for the existing ten memory symbols, independent of font support.
GLYPHS={"🍎":"APPLE","⭐":"STAR","🔷":"DIAMOND","🌙":"MOON","🔥":"FLAME",
        "🎈":"BALLOON","🍀":"CLOVER","💎":"GEM","🎯":"TARGET","🦋":"WINGS"}
COLORS={"APPLE":"#F98B99","STAR":"#FDD67B","DIAMOND":"#67D9FF","MOON":"#C6B5FF",
        "FLAME":"#FFB275","BALLOON":"#F8A2E3","CLOVER":"#75E7A5","GEM":"#6AE7C8",
        "TARGET":"#FA9097","WINGS":"#D5A5FF"}


def _star(cx,cy,r):
    return [(cx+math.cos(-math.pi/2+i*math.pi/5)*(r if i%2==0 else r*.45),
             cy+math.sin(-math.pi/2+i*math.pi/5)*(r if i%2==0 else r*.45)) for i in range(10)]


def glyph(d,cx,cy,name,background):
    c=COLORS.get(name,"#A99AFF")
    if name=="STAR":d.polygon(_star(cx,cy,23),fill=c)
    elif name in {"DIAMOND","GEM"}:
        d.polygon([(cx,cy-23),(cx+24,cy),(cx,cy+23),(cx-24,cy)],fill=c)
        if name=="GEM":
            d.line((cx,cy-23,cx-10,cy,cx,cy+23,cx+10,cy,cx,cy-23),fill=WHITE,width=2)
    elif name=="MOON":
        d.ellipse((cx-23,cy-23,cx+23,cy+23),fill=c)
        d.ellipse((cx-5,cy-26,cx+28,cy+11),fill=background)
    elif name=="APPLE":
        d.ellipse((cx-23,cy-13,cx+2,cy+22),fill=c);d.ellipse((cx-2,cy-13,cx+23,cy+22),fill=c)
        d.line((cx,cy-9,cx+4,cy-26),fill=GOLD,width=4)
        d.ellipse((cx+4,cy-27,cx+19,cy-17),fill=GREEN)
    elif name=="FLAME":
        d.polygon([(cx,cy-28),(cx+23,cy+7),(cx+17,cy+21),(cx-16,cy+21),(cx-22,cy+6),(cx-4,cy-13)],fill=c)
        d.polygon([(cx,cy-2),(cx+8,cy+20),(cx-8,cy+20)],fill=GOLD)
    elif name=="BALLOON":
        d.ellipse((cx-19,cy-26,cx+19,cy+12),fill=c);d.line((cx,cy+12,cx-5,cy+26,cx+5,cy+29),fill=c,width=2)
    elif name=="CLOVER":
        for dx,dy in ((-10,-10),(10,-10),(-10,10),(10,10)):
            d.ellipse((cx+dx-10,cy+dy-10,cx+dx+10,cy+dy+10),fill=c)
        d.line((cx,cy,cx+9,cy+25),fill=c,width=3)
    elif name=="TARGET":
        for r in (23,15,7):d.ellipse((cx-r,cy-r,cx+r,cy+r),outline=c,width=3)
    elif name=="WINGS":
        d.ellipse((cx-26,cy-21,cx-2,cy+13),fill=c);d.ellipse((cx+2,cy-21,cx+26,cy+13),fill=c)
        d.line((cx,cy-20,cx,cy+22),fill=GOLD,width=3)
    else:
        text(d,(cx,cy),"?",27,c,width=45,bold=True)


def memory(session,names,avatars):
    s=session["state"];cards=s.get("cards",[]);matched=set(s.get("matched",[]));revealed=set(s.get("revealed",[]))
    image,t=scene("memory",session,subtitle="RELIC COLLECTION / 4 × 4 / COMBO SYSTEM")
    players=session.get("players",[])
    for i in range(2):
        uid=str(players[i]) if i<len(players) else ""
        score=s.get("scores",{}).get(uid,0);combo=s.get("combo",{}).get(uid,0)
        ready="boost" not in s.get("arena_used",{}).get(uid,[]) and s.get("studio_rules",{}).get("boost",True)
        detail="BOOST ACTIVE" if s.get("boost_for")==uid else ("BOOST READY" if ready else "BOOST USED") if s.get("arena_v2") else "RELIC HUNTER"
        player_card(image,t,session,names,avatars,i,symbol=f"x{min(3,combo)}",metric=f"{score} PTS",detail=detail,charge=(min(3,combo),3))
    d=ImageDraw.Draw(image)
    panel(d,(286,156,914,628),t,edge="#625A86")
    progress(d,(428,177,772,188),len(matched),max(1,len(cards)),t.accent)
    text(d,(600,207),f"{len(matched)//2} / {len(cards)//2} PAIRS",15,MUTED,width=400,bold=True)
    x0,y0,cw,ch=376,226,112,91
    for i in range(min(16,len(cards))):
        x=x0+i%4*cw;y=y0+i//4*ch
        shown=i in revealed or i in matched
        edge=GREEN if i in matched else t.accent if shown else "#4F4B72"
        fill="#18373A" if i in matched else "#292343" if shown else "#16182F"
        d.rounded_rectangle((x,y,x+cw-8,y+ch-8),radius=12,fill=fill,outline=edge,width=3 if shown else 1)
        cx=x+(cw-8)//2;cy=y+(ch-8)//2
        if shown:
            glyph(d,cx,cy-4,GLYPHS.get(cards[i],""),fill)
        else:
            # A closed card draws no information from its hidden symbol.
            d.polygon([(cx,cy-19),(cx+18,cy),(cx,cy+19),(cx-18,cy)],outline="#8075C0",width=2)
            text(d,(cx,cy),"?",22,MUTED,width=40,bold=True)
        text(d,(x+12,y+ch-21),i+1,11,edge,width=22,anchor="lm")
    text(d,(600,609),"TRAP / SHUFFLED" if s.get("trap_event") else "MATCH • BUILD COMBO • OUTPLAY",14,MUTED,width=520)
    return footer(image,t,session,names,s.get("arena_event") or "اكشف الأزواج واجمع نقاط الكومبو")


from prime_games.eclipse_phase2 import RENDERERS as PHASE_TWO_RENDERERS

RENDERERS={"xo":xo,"connect4":connect4,"memory":memory,**PHASE_TWO_RENDERERS}
