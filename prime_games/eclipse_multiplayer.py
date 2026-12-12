"""PRIME Eclipse phase III. Public-only multiplayer scene rendering."""
from __future__ import annotations

import math
import io
from types import SimpleNamespace
from PIL import Image, ImageDraw
import discord
from game_engine import draw_status_avatar, image_to_file
from prime_games.visual_kit import scene, panel, pill, text, progress, mix, victory_gif, WHITE, MUTED, GOLD, GREEN

RED="#FF758C"
DARK="#090F1C"
UNO_COLORS={"red":"#F05C73","blue":"#61ADFF","green":"#59D9A0","yellow":"#F9CF65"}


def frame_file(image, filename, *, victory=False):
    """Optional bounded animation; keep original PNG on encoding failure."""
    if victory:
        try:
            data= victory_gif(image)
            if data:
                return discord.File(io.BytesIO(data),filename=filename.rsplit(".",1)[0]+".gif")
        except (ValueError,OSError,MemoryError):
            pass
    if not victory:
        try:
            from prime_games.visual_kit import round_gif
            data=round_gif(image)
            if data:return discord.File(io.BytesIO(data),filename=filename.rsplit('.',1)[0]+'.gif')
        except (ValueError,OSError,MemoryError):
            pass
    return image_to_file(image,filename)


def _member_name(member):
    return str(getattr(member,"display_name",getattr(member,"name","Player")))


def _avatar(image,avatars,uid,name,xy,size,status):
    avatar=(avatars or {}).get(uid)
    if avatar is None:
        avatar=Image.new("RGBA",(size,size),"#2A3650")
        text(ImageDraw.Draw(avatar),(size//2,size//2),name[:1] or "?",max(16,size//2),WHITE,width=size-8,bold=True)
    draw_status_avatar(image,avatar,xy,size,status=status)


def _tile(image,t,box,uid,name,avatars,*,label,detail,color=None,active=False,winner=False):
    x,y,x2,y2=box
    color=GOLD if winner else color or "#4B5872"
    d=ImageDraw.Draw(image)
    panel(d,box,t,edge=color,active=active or winner,radius=14)
    size=min(48,y2-y-22)
    _avatar(image,avatars,uid,name,(x+12,y+(y2-y-size)//2),size,"winner" if winner else "target" if active else "eliminated" if color=="#545C70" else "alive")
    d=ImageDraw.Draw(image)
    left=x+size+23
    text(d,(left,y+22),name,19,WHITE,width=x2-left-10,anchor="lm",bold=True)
    text(d,(left,y+47),label,15,color,width=x2-left-10,anchor="lm",bold=True)
    if detail:
        text(d,(left,y+70),detail,13,MUTED,width=x2-left-10,anchor="lm")


def _bottom(image,t,label,color=None):
    d=ImageDraw.Draw(image)
    panel(d,(32,676,1168,730),t,edge="#47536A",radius=15)
    text(d,(600,703),label,21,color or WHITE,width=1080,bold=True)


def uno_snapshot(state):
    """Copy only public fields; never retain card faces from private hands."""
    return SimpleNamespace(
        players=tuple(SimpleNamespace(user_id=p.user_id,name=p.name,count=len(p.hand),uno_called=p.uno_called) for p in state.players),
        current_color=state.current_color,current_index=state.current_index,direction=state.direction,
        finished=state.finished,winner_id=state.winner_id,last_action=state.last_action,
        top_card=SimpleNamespace(color=state.top_card.color,value=state.top_card.value),
        pile_count=len(state.draw_pile),swap_used=frozenset(state.swap_used),
    )


def _uno_card(d,cx,cy,card):
    color=UNO_COLORS.get(card.color,"#283248")
    d.rounded_rectangle((cx-70,cy-93,cx+78,cy+102),radius=20,fill="#03060C")
    d.rounded_rectangle((cx-74,cy-100,cx+74,cy+100),radius=20,fill=color,outline="#F8EACB",width=4)
    d.ellipse((cx-51,cy-72,cx+51,cy+72),fill="#F1F4FC",outline=DARK,width=2)
    label={"skip":"SKIP","reverse":"REV","draw2":"+2","wild":"W","wild4":"+4"}.get(card.value,card.value)
    if card.value in {"wild","wild4"}:
        for i,c in enumerate(UNO_COLORS.values()):
            d.pieslice((cx-42,cy-42,cx+42,cy+42),i*90,(i+1)*90,fill=c)
        d.ellipse((cx-28,cy-28,cx+28,cy+28),fill=DARK)
        text(d,(cx,cy),label,26,WHITE,width=50,bold=True)
    else:
        text(d,(cx,cy),label,49 if len(label)==1 else 29,DARK,width=94,bold=True)
    text(d,(cx-50,cy-79),label,14,DARK if card.color else WHITE,width=35,bold=True)
    text(d,(cx+50,cy+79),label,14,DARK if card.color else WHITE,width=35,bold=True)


def render_uno(public,avatars=None):
    image,t=scene("uno",{"id":"TABLE"},subtitle=f"TACTICAL TABLE / {len(public.players)} PLAYERS")
    d=ImageDraw.Draw(image)
    color=UNO_COLORS.get(public.current_color,t.accent)
    panel(d,(278,151,922,654),t,edge="#B39C66",fill="#102C2C")
    d.ellipse((298,169,902,637),fill="#0C3731",outline="#907B51",width=4)
    d.ellipse((314,186,886,620),outline="#446D5F",width=2)
    for a in range(0,360,15):
        q=math.radians(a)
        x=600+282*math.cos(q);y=403+212*math.sin(q)
        d.ellipse((x-2,y-2,x+2,y+2),fill="#759588")
    pill(d,(434,180,766,214),"CLOCKWISE" if public.direction==1 else "COUNTERCLOCKWISE",t,color=color)
    d.arc((415,236,785,567),20 if public.direction==1 else 200,310 if public.direction==1 else 490,fill=color,width=5)
    # Draw a separate card stack and the single public top card.
    for n in (3,2,1,0):
        x,y=399+n*3,310-n*3
        d.rounded_rectangle((x,y,x+93,y+138),radius=12,fill="#152333",outline="#9A8358",width=2)
    text(d,(447,379),"UNO",23,GOLD,width=80,bold=True)
    text(d,(447,477),f"{public.pile_count} LEFT",16,MUTED,width=120)
    _uno_card(d,661,381,public.top_card)
    pill(d,(454,536,746,573),f"ACTIVE COLOR / {public.current_color.upper()}",t,color=color,filled=True)
    for i,c in enumerate(UNO_COLORS.values()):
        x=540+i*40
        d.ellipse((x-11,599-11,x+11,599+11),fill=c,outline=WHITE if c==color else DARK,width=3)
    for i,p in enumerate(public.players[:8]):
        side=i//4;row=i%4;x=32 if side==0 else 942;y=151+row*125
        active=i==public.current_index and not public.finished
        winner=public.finished and p.user_id==public.winner_id
        label=f"{p.count} CARDS" if p.count!=1 else "UNO / 1 CARD"
        detail=("UNO CALLED" if p.uno_called else "UNO NOT CALLED") if p.count==1 else ("SWAP USED" if p.user_id in public.swap_used else "SWAP READY")
        _tile(image,t,(x,y,x+226,y+106),p.user_id,p.name,avatars,label=label,detail=detail,
              color=color if active else RED if p.count==1 else "#87907D",active=active,winner=winner)
    winner=next((p for p in public.players if p.user_id==public.winner_id),None)
    _bottom(image,t,"الفائز: "+winner.name if public.finished and winner else public.last_action,GOLD if public.finished and winner else color)
    return image.resize((1240,820),Image.Resampling.LANCZOS)


def render_chairs(players,*,alive_ids,seated_ids=(),eliminated_ids=(),round_number=1,phase="music",
                  chair_count=0,winner_id=None,avatars=None,chair_assignments=None,active_chair_indices=None,decoy_indices=None):
    members=[(int(getattr(p,"id",0)),_member_name(p)) for p in players]
    alive=set(alive_ids);seated=set(seated_ids);eliminated=set(eliminated_ids)
    assignments=chair_assignments or {};active=set(active_chair_indices or ())
    decoys=set(decoy_indices or ()) if phase=="seating" else set()
    scene_label={"music":"MUSIC ON","seating":"FIND A SEAT","resolving":"LOCKED","result":"ROUND RESULT","finished":"FINISHED"}.get(phase,"PREPARE")
    image,t=scene("chairs",{"id":round_number},subtitle=f"ROUND {round_number} / {scene_label}")
    d=ImageDraw.Draw(image)
    stage_color=GREEN if phase=="seating" else GOLD if phase in {"result","finished"} else t.accent
    panel(d,(32,151,456,510),t,edge=stage_color)
    for i in range(7):
        x=58+i*54
        for j in range(4):
            y=190+j*48
            d.polygon([(x+24,y),(x+48,y+20),(x+24,y+42),(x,y+20)],fill=mix(stage_color,DARK,.74+((i+j)%3)*.06),outline="#36445F")
    d.rounded_rectangle((77,255,411,383),radius=26,fill="#0B1525",outline=stage_color,width=3)
    text(d,(244,287),scene_label,30,stage_color,width=310,bold=True)
    text(d,(244,335),f"{len(alive)} PLAYERS / {chair_count} SEATS",18,WHITE,width=315,bold=True)
    text(d,(244,432),"انتظر توقف الموسيقى" if phase=="music" else "الأخضر متاح • الأحمر وهمي" if phase=="seating" else "نتيجة الجولة",19,stage_color,width=380,bold=True)
    panel(d,(474,151,1168,510),t,edge=stage_color)
    for i in range(25):
        x=491+(i%5)*133;y=170+(i//5)*65
        owner=assignments.get(i)
        available=phase=="seating" and i in active and owner is None
        fake=i in decoys and owner is None
        edge=GREEN if available else RED if fake else t.secondary if owner is not None else "#475169"
        fill="#143C31" if available else "#432134" if fake else "#193B50" if owner is not None else DARK
        d.rounded_rectangle((x,y,x+120,y+55),radius=10,fill=fill,outline=edge,width=3 if available or fake or owner is not None else 1)
        d.rounded_rectangle((x+9,y+9,x+36,y+31),radius=4,outline=edge,width=2)
        d.line((x+9,y+36,x+36,y+36),fill=edge,width=3)
        text(d,(x+78,y+16),f"{i+1:02d}",18,edge,width=69,bold=True)
        owner_name=next((n for u,n in members if u==owner),"")
        label=owner_name if owner is not None else "DECOY" if fake else "OPEN" if available else "LOCK"
        text(d,(x+78,y+38),label,12,edge,width=70)
    for i,(uid,name) in enumerate(members[:10]):
        col,row=i%5,i//5;x=32+col*229;y=526+row*72
        status="الفائز" if uid==winner_id else "خرج" if uid not in alive or uid in eliminated else "حجز كرسيًا" if uid in seated else "في المنافسة"
        c=GOLD if uid==winner_id else "#545C70" if uid not in alive else GREEN if uid in seated else t.accent
        d=ImageDraw.Draw(image);panel(d,(x,y,x+220,y+64),t,edge=c,radius=12)
        _avatar(image,avatars,uid,name,(x+10,y+12),39,"winner" if uid==winner_id else "eliminated" if uid not in alive else "alive")
        d=ImageDraw.Draw(image)
        text(d,(x+60,y+19),name,16,WHITE,width=150,anchor="lm",bold=True)
        text(d,(x+60,y+43),status,14,c,width=150,anchor="lm")
    _bottom(image,t,"الجولة "+str(round_number)+" • اختر الكرسي الأخضر قبل انتهاء الوقت" if phase=="seating" else scene_label,stage_color)
    height=max(820,620+max(1,(len(members)+3)//4)*108)
    return image.resize((1200,height),Image.Resampling.LANCZOS)


def chairs_victory(players,winner_id,round_number,avatars=None):
    image,t=scene("chairs",{"id":round_number},title="DANCE FLOOR CHAMPION",subtitle="PRIME / ECLIPSE / FINAL")
    d=ImageDraw.Draw(image);panel(d,(285,151,915,650),t,edge=GOLD,active=True)
    name=next((_member_name(p) for p in players if int(getattr(p,"id",0))==winner_id),"الفائز")
    for r in (180,155,130):
        d.ellipse((600-r,393-r,600+r,393+r),outline="#665239",width=2)
    d.polygon([(525,228),(548,259),(574,218),(600,255),(626,218),(652,259),(675,228),(665,282),(535,282)],fill=GOLD)
    _avatar(image,avatars,winner_id,name,(521,310),158,"winner")
    d=ImageDraw.Draw(image);text(d,(600,514),name,37,WHITE,width=540,bold=True)
    pill(d,(445,558,755,598),f"CHAMPION / {round_number} ROUNDS",t,color=GOLD,filled=True)
    _bottom(image,t,"ملك الكراسي",GOLD)
    return image.resize((1240,760),Image.Resampling.LANCZOS)


def buckshot_snapshot(players):
    return tuple(SimpleNamespace(user_id=p.user_id,name=p.name,hp=p.hp,alive=p.alive,
                                 handcuffed=p.handcuffed,inventory=frozenset(p.inventory or ())) for p in players)


ITEM_NAMES={"magnifier":"كشف","saw":"مضاعفة","handcuffs":"تقييد","cigarettes":"علاج"}


def render_buckshot(players,*,shells_left,live_left,round_number,current_id,last_event,avatars=None):
    image,t=scene("buckshot",{"id":round_number},subtitle=f"SURVIVAL ARENA / ROUND {round_number}")
    d=ImageDraw.Draw(image)
    panel(d,(32,151,1168,350),t,edge="#A45766",fill="#1D1827")
    count=max(0,int(shells_left));live=max(0,min(count,int(live_left)))
    pill(d,(64,171,290,205),f"ROUND {round_number}",t,color=t.accent)
    pill(d,(910,171,1136,205),f"{sum(p.alive for p in players)} ALIVE",t,color=t.secondary)
    text(d,(600,181),"ROUND STATUS",23,WHITE,width=500,bold=True)
    text(d,(600,232),f"{count:02d}",48,WHITE,width=220,bold=True)
    text(d,(600,270),"REMAINING",14,MUTED,width=250)
    # Aggregate counts only, not hidden order or physical weapon imagery.
    for x,value,label,c in ((320,live,"LIVE",RED),(880,count-live,"BLANK",t.secondary)):
        text(d,(x,230),f"{value:02d}",39,c,width=220,bold=True)
        text(d,(x,267),label,15,MUTED,width=200)
        progress(d,(x-105,291,x+105,302),value,max(1,count),c)
    for i,p in enumerate(players[:6]):
        x=32+i%3*382;y=370+i//3*144
        active=p.alive and p.user_id==current_id
        edge=RED if active else "#545C70" if not p.alive else "#657F83"
        d=ImageDraw.Draw(image)
        panel(d,(x,y,x+372,y+133),t,edge=edge,active=active,radius=16)
        _avatar(image,avatars,p.user_id,p.name,(x+15,y+20),70,"target" if active else "alive" if p.alive else "eliminated")
        d=ImageDraw.Draw(image)
        text(d,(x+99,y+24),p.name,22,WHITE,width=258,anchor="lm",bold=True)
        text(d,(x+99,y+53),f"HP {p.hp}/3",17,edge if active else WHITE,width=180,anchor="lm")
        for j in range(3):
            d.rounded_rectangle((x+99+j*60,y+70,x+149+j*60,y+82),radius=5,fill=RED if j<p.hp else DARK,outline="#6A4559")
        detail="مقصى" if not p.alive else "مقيّد" if p.handcuffed else "دورك" if active else "بانتظار الدور"
        items=" / ".join(ITEM_NAMES.get(v,v) for v in sorted(p.inventory)) if p.alive else ""
        text(d,(x+99,y+106),detail+(" • "+items if items else ""),15,MUTED,width=258,anchor="lm")
    _bottom(image,t,last_event,t.accent)
    return image
