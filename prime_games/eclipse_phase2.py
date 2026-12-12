"""Eclipse phase II: combat arena, game show and cipher vault.
Rendering is read-only. Never expose unresolved RPS choices or answer keys.
"""
from __future__ import annotations

import math
from PIL import ImageDraw
from prime_games.visual_kit import (
    scene, panel, pill, text, player_card, footer, progress, mix,
    WHITE, MUTED, GOLD, GREEN,
)

RED = "#FA7A91"
DARK = "#0B1221"


def _player_ids(session):
    players = list(session.get("players", []))
    return [str(players[i]) if i < len(players) else "" for i in range(2)]


def _combat_players(image,t,session,names,avatars,key):
    s = session["state"]
    maximum = s.get("max_hp",4) if s.get("arena_v2") else 3
    for i,uid in enumerate(_player_ids(session)):
        hp = max(0,min(maximum,int(s.get("hp",{}).get(uid,maximum))))
        wins = s.get("scores",{}).get(uid,0)
        used = s.get("abilities_used",{}).get(uid,[])
        heal_used = "heal" in s.get("arena_used",{}).get(uid,[])
        available = [label for power,label in (("double","2X"),("shield","SHIELD"),("reroll","REROLL")) if power not in used and s.get("studio_rules",{}).get(power,True) and (key=="dice" or power!="reroll")]
        if s.get("arena_v2") and not heal_used and s.get("studio_rules",{}).get("heal",True):
            available.append("HEAL")
        player_card(image,t,session,names,avatars,i,symbol=f"{hp}/{maximum}",
                    metric=f"{wins} ROUND WINS",detail="HEALTH",charge=(hp,maximum))
        d = ImageDraw.Draw(image)
        x = 32 if i==0 else 928
        for j,label in enumerate(available[:4]):
            left=x+18+(j%2)*104;top=539+(j//2)*23
            pill(d,(left,top,left+98,top+20),label,t,color=t.accent if i==0 else t.secondary)


def _arena(image,t):
    d=ImageDraw.Draw(image)
    panel(d,(286,156,914,628),t,edge="#5C5876")
    for radius in (155,125,95):
        d.ellipse((600-radius,390-radius,600+radius,390+radius),outline="#3C4058",width=1)
    for angle in range(0,360,30):
        a=math.radians(angle)
        d.line((600+143*math.cos(a),390+143*math.sin(a),
                600+153*math.cos(a),390+153*math.sin(a)),fill="#55596E",width=2)
    return d


PIPS={1:[(0,0)],2:[(-1,-1),(1,1)],3:[(-1,-1),(0,0),(1,1)],
      4:[(-1,-1),(1,-1),(-1,1),(1,1)],
      5:[(-1,-1),(1,-1),(0,0),(-1,1),(1,1)],
      6:[(-1,-1),(1,-1),(-1,0),(1,0),(-1,1),(1,1)]}


def _die(d,cx,cy,value,color):
    d.rounded_rectangle((cx-65,cy-61,cx+72,cy+76),radius=24,fill="#060911")
    d.polygon([(cx+65,cy-66),(cx+79,cy-53),(cx+79,cy+60),(cx+65,cy+68)],fill=mix(color,DARK,.65))
    d.rounded_rectangle((cx-65,cy-68,cx+65,cy+65),radius=23,
                        fill=mix(color,DARK,.76),outline=color,width=4)
    d.rounded_rectangle((cx-56,cy-59,cx+56,cy+56),radius=17,outline=mix(color,WHITE,.2),width=1)
    if type(value) is int and value in PIPS:
        for x,y in PIPS[value]:
            px=cx+x*34;py=cy+y*34
            d.ellipse((px-8,py-8,px+8,py+8),fill=color)
            d.ellipse((px-4,py-5,px+2,py+1),fill=WHITE)
    else:
        text(d,(cx,cy),"?",49,MUTED,width=60,bold=True)


def dice(session,names,avatars):
    s=session["state"];image,t=scene("dice",session,subtitle="TACTICAL DUEL / ROLL • LOCK • SURVIVE")
    _combat_players(image,t,session,names,avatars,"dice")
    d=_arena(image,t)
    last=s.get("last_round") or {}
    current=s.get("round_rolls") or {}
    finished=session.get("status")=="finished"
    rolls=last.get("rolls",{}) if finished or not current and last else current
    showing_last=bool(last and (finished or not current))
    round_no=last.get("number",s.get("round",1)) if showing_last else s.get("round",1)
    pill(d,(453,170,747,203),f"{'LAST ROUND' if showing_last else 'ROUND'} {round_no}",t)
    for i,uid in enumerate(_player_ids(session)):
        cx=440 if i==0 else 760;color=t.accent if i==0 else t.secondary
        _die(d,cx,350,rolls.get(uid),color)
        locked=uid in s.get("committed",[])
        label="RESULT" if showing_last else "LOCKED" if locked else "ROLLED" if uid in rolls else "WAITING"
        pill(d,(cx-78,438,cx+78,468),label,t,color=color)
        if not showing_last and uid in s.get("active_abilities",{}):
            text(d,(cx,497)," + ".join(a.upper() for a in s["active_abilities"][uid]),15,color,width=220)
    text(d,(600,350),"VS",35,WHITE,width=76,bold=True)
    if showing_last:
        damage=int(last.get("damage",0))
        label="تعادل الجولة" if last.get("draw") else f"الضرر: {damage}"
        text(d,(600,560),label,23,GOLD if damage else MUTED,width=510,bold=True)
    else:
        text(d,(600,560),"ارم النرد ثم ثبّت الرمية",24,WHITE,width=540,bold=True)
    return footer(image,t,session,names,s.get("arena_event") or "اختر قدرتك قبل تثبيت الرمية")


ELEMENTS={"rock":("حجر","#D5AD89"),"paper":("ورقة","#8BE5BA"),
          "scissors":("مقص","#A5C5FF"),"lizard":("سحلية","#C0DE78"),
          "spock":("سبوك","#D3A5FF")}


def _element(d,cx,cy,choice,color):
    d.ellipse((cx-68,cy-68,cx+68,cy+68),fill=DARK,outline=color,width=3)
    d.ellipse((cx-58,cy-58,cx+58,cy+58),outline=mix(color,DARK,.4),width=1)
    if choice=="rock":
        d.polygon([(cx-39,cy+20),(cx-47,cy-8),(cx-20,cy-43),(cx+17,cy-40),
                   (cx+43,cy-9),(cx+32,cy+31),(cx-12,cy+37)],fill=color)
        d.line((cx-20,cy-43,cx-11,cy-8,cx+43,cy-9),fill=WHITE,width=2)
        d.line((cx-11,cy-8,cx-12,cy+37),fill=mix(color,DARK,.4),width=3)
    elif choice=="paper":
        d.polygon([(cx-30,cy-41),(cx+12,cy-41),(cx+33,cy-20),(cx+33,cy+41),(cx-30,cy+41)],fill=color)
        d.line((cx+12,cy-41,cx+12,cy-20,cx+33,cy-20),fill=DARK,width=3)
        for y in (-9,4,17):d.line((cx-18,cy+y,cx+20,cy+y),fill=DARK,width=2)
    elif choice=="scissors":
        for dx in (-21,21):
            d.ellipse((cx+dx-13,cy+13,cx+dx+13,cy+39),outline=color,width=7)
        d.line((cx-21,cy+13,cx+28,cy-41),fill=color,width=7)
        d.line((cx+21,cy+13,cx-28,cy-41),fill=color,width=7)
        d.ellipse((cx-4,cy-4,cx+4,cy+4),fill=WHITE)
    elif choice=="lizard":
        d.ellipse((cx-17,cy-28,cx+17,cy+17),fill=color)
        d.ellipse((cx-11,cy-41,cx+11,cy-19),fill=color)
        for dx,dy in ((-1,-1),(1,-1),(-1,1),(1,1)):
            d.line((cx,cy+dy*12,cx+dx*30,cy+dy*22,cx+dx*39,cy+dy*10),fill=color,width=7)
        d.arc((cx-3,cy+5,cx+40,cy+48),15,200,fill=color,width=6)
    elif choice=="spock":
        d.rounded_rectangle((cx-23,cy-4,cx+24,cy+34),radius=12,fill=color)
        for a,b in ((-21,-33),(-10,-23),(9,23),(21,36)):
            d.line((cx+a,cy+1,cx+b,cy-40),fill=color,width=9)
        d.line((cx-19,cy+12,cx-38,cy-1),fill=color,width=9)
    else:
        d.rounded_rectangle((cx-23,cy-4,cx+23,cy+31),radius=7,outline=color,width=4)
        d.arc((cx-15,cy-29,cx+15,cy+12),180,360,fill=color,width=4)
        d.ellipse((cx-4,cy+8,cx+4,cy+16),fill=color)


def rps(session,names,avatars):
    s=session["state"];image,t=scene("rps",session,subtitle="ELEMENTAL DUEL / SECRET CHOICES")
    _combat_players(image,t,session,names,avatars,"rps")
    d=_arena(image,t)
    last=s.get("last_round") or {}
    pending=s.get("choices") or {}
    # Only completed round choices are read. Pending values are never accessed.
    reveal=bool(last and (session.get("status")=="finished" or not pending))
    public=last.get("choices",{}) if reveal else {}
    pill(d,(442,170,758,203),f"{'LAST ROUND' if reveal else 'ROUND'} {max(1,s.get('round',1)-(1 if reveal else 0))}",t)
    for i,uid in enumerate(_player_ids(session)):
        cx=440 if i==0 else 760
        choice=public.get(uid)
        label,color=ELEMENTS.get(choice,("اختيار مخفي",t.accent if i==0 else t.secondary))
        _element(d,cx,354,choice,color)
        text(d,(cx,455),label,24,color,width=216,bold=True)
        if not reveal:
            text(d,(cx,493),"تم الاختيار" if uid in pending else "بانتظار الاختيار",16,MUTED,width=220)
    text(d,(600,354),"VS",35,WHITE,width=76,bold=True)
    if reveal:
        text(d,(600,555),f"ضرر الجولة: {last.get('damage',0)}",24,GOLD,width=520,bold=True)
    else:
        text(d,(600,555),"لن يظهر اختيارك قبل اكتمال الجولة",21,MUTED,width=540)
    return footer(image,t,session,names,s.get("arena_event") or "اختر العنصر سرًا")


def _score_players(image,t,session,names,avatars,key):
    s=session["state"]
    for i,uid in enumerate(_player_ids(session)):
        score=s.get("scores",{}).get(uid,0)
        power="fifty" if key=="quiz" else "reveal"
        ready=power not in s.get("arena_used",{}).get(uid,[]) and s.get("studio_rules",{}).get(power,True)
        if key=="quiz":
            detail=("50/50 READY" if ready else "50/50 USED") if s.get("arena_v2") else "CONTESTANT"
            symbol="Q"
        else:
            detail=("REVEAL READY" if ready else "REVEAL USED") if s.get("arena_v2") else "CODE BREAKER"
            symbol=f"x{s.get('streaks',{}).get(uid,0)}"
        player_card(image,t,session,names,avatars,i,symbol=symbol,metric=f"{score} PTS",detail=detail)


def quiz(session,names,avatars):
    s=session["state"];image,t=scene("quiz",session,subtitle="PRIME GAME SHOW / KNOWLEDGE LADDER")
    _score_players(image,t,session,names,avatars,"quiz")
    d=ImageDraw.Draw(image);panel(d,(286,156,914,628),t,edge="#877451")
    questions=s.get("questions") or [];idx=int(s.get("question_index",0))
    progress(d,(322,177,878,189),idx,len(questions),t.accent)
    if 0<=idx<len(questions) and session.get("status")=="active":
        q=questions[idx]
        pill(d,(327,204,535,237),f"QUESTION {idx+1}/{len(questions)}",t)
        pill(d,(665,204,873,237),f"+{q.get('value',1)} POINTS",t,filled=True)
        panel(d,(322,253,878,347),t,edge="#B29B67",fill="#111A2C",radius=15)
        text(d,(600,300),q.get("question",""),29,WHITE,width=516,bold=True)
        removed=set(s.get("removed_options",{}).get(str(idx),[]))
        for i,option in enumerate(q.get("options",[])[:4]):
            x=322+(i%2)*282;y=365+(i//2)*83
            eliminated=i in removed
            panel(d,(x,y,x+274,y+70),t,edge="#46516B" if eliminated else "#6781B3",fill="#101724",radius=12)
            pill(d,(x+10,y+19,x+45,y+51),chr(65+i),t,color=MUTED if eliminated else t.secondary)
            text(d,(x+155,y+35),"مستبعد" if eliminated else option,23,MUTED if eliminated else WHITE,width=210,bold=not eliminated)
        last=s.get("last_answer")
        if last:
            text(d,(600,573),"الإجابة السابقة صحيحة" if last.get("correct") else "الإجابة السابقة غير صحيحة",19,GREEN if last.get("correct") else RED,width=530)
    else:
        text(d,(600,365),"انتهت المسابقة",39,GOLD,width=550,bold=True)
        text(d,(600,425),f"{min(idx,len(questions))} / {len(questions)} QUESTIONS",21,MUTED,width=520)
    return footer(image,t,session,names,s.get("arena_event") or "اختر الإجابة الصحيحة من أزرار Discord")


def word(session,names,avatars):
    s=session["state"];image,t=scene("word",session,subtitle="CIPHER VAULT / SECRET ENTRY")
    _score_players(image,t,session,names,avatars,"word")
    d=ImageDraw.Draw(image);panel(d,(286,156,914,628),t,edge="#7D785C")
    puzzles=s.get("puzzles") or [];idx=int(s.get("round_index",0))
    progress(d,(335,177,865,189),idx,len(puzzles),t.accent)
    for radius in (145,133,115):
        d.ellipse((600-radius,395-radius,600+radius,395+radius),outline="#4F514F",width=2)
    for angle in range(0,360,45):
        a=math.radians(angle);cx=600+133*math.cos(a);cy=395+133*math.sin(a)
        d.ellipse((cx-4,cy-4,cx+4,cy+4),fill=t.accent)
    pill(d,(441,204,759,236),f"VAULT {min(idx+1,len(puzzles))}/{len(puzzles)}",t)
    if 0<=idx<len(puzzles) and session.get("status")=="active":
        # Scrambled text and already-purchased hints are public. Never read options or correct.
        letters=[c for c in str(puzzles[idx].get("scrambled","")) if not c.isspace()][:16]
        count=len(letters)
        step=min(76,520//max(count,1))
        for i,letter in enumerate(letters):
            x=600+(count-1)*step//2-i*step
            panel(d,(x-step//2+3,330,x+step//2-3,410),t,edge=t.accent,fill=DARK,radius=10)
            text(d,(x,369),letter,39,t.accent,width=max(15,step-13),bold=True)
        hint=s.get("hints",{}).get(str(idx))
        pill(d,(424,450,776,486),f"التلميح: {hint}" if hint else "التلميح لم يُكشف",t,color=t.secondary)
        last=s.get("last_answer")
        if last:
            text(d,(600,551),"تم فتح الخزنة السابقة" if last.get("correct") else "لم تُفتح الخزنة السابقة",21,GREEN if last.get("correct") else RED,width=530,bold=True)
        else:
            text(d,(600,551),"رتّب الحروف وأدخل الكلمة",22,WHITE,width=530,bold=True)
    else:
        text(d,(600,385),"انتهى التحدي",36,GOLD,width=540,bold=True)
        text(d,(600,445),"VAULT / CLOSED",18,MUTED,width=400)
    return footer(image,t,session,names,s.get("arena_event") or "الشفرة تُرسل سرًا عبر النموذج")


RENDERERS={"dice":dice,"rps":rps,"quiz":quiz,"word":word}
