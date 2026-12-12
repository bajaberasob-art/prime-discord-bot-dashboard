"""Eclipse IV: public multiplayer scenes. No access to unrevealed choices."""
from __future__ import annotations
import math
from PIL import Image, ImageDraw
from prime_games.visual_kit import scene,panel,pill,text,progress,mix,WHITE,MUTED,GOLD,GREEN
from prime_games.eclipse_multiplayer import _avatar,_tile,_bottom
from prime_games.studio import ACTIVE_PROFILE

RED="#F77D91"
DARK="#0B1220"


def mafia_setup(settings,roles,labels,player_count,host_name):
    im,t=scene("mafia",{"id":"SETUP"},subtitle="ROLE CONFIGURATION / PRIVATE GAME")
    d=ImageDraw.Draw(im)
    text(d,(600,153),f"{host_name} / {player_count} PLAYERS",20,WHITE,width=1000,bold=True)
    for i,role in enumerate(roles):
        x=42+(i%2)*570;y=182+(i//2)*82
        on=role in settings.enabled_roles
        c=t.accent if on else "#566077"
        panel(d,(x,y,x+550,y+71),t,edge=c,radius=13)
        text(d,(x+525,y+35),labels[role],24,WHITE,width=360,anchor="rm",bold=True)
        pill(d,(x+16,y+19,x+116,y+52),"ON" if on else "OFF",t,color=c,filled=on)
    for i,(label,on) in enumerate((("الطقس",settings.night_weather),("جريدة الفجر",settings.forensic_newspaper),("الصوت",settings.auto_mute))):
        x=42+i*380
        pill(d,(x,620,x+354,655),label+(" / ON" if on else " / OFF"),t,color=GREEN if on else MUTED)
    _bottom(im,t,"خصص الأدوار ثم ابدأ المباراة",t.accent)
    return im.resize((1200,850),Image.Resampling.LANCZOS)


def mafia(players,*,phase,headline="",candidate_id=None,avatars=None,labels=None):
    stage={"night":"MIDNIGHT","morning":"DAWN EDITION","day":"TOWN SQUARE","trial":"THE TRIBUNAL","reveal":"FINAL REVEAL"}.get(phase,"TOWN SQUARE")
    im,t=scene("mafia",{"id":"CITY"},subtitle=stage)
    d=ImageDraw.Draw(im)
    color=GOLD if phase=="reveal" else RED if phase=="trial" else "#B3A0FF" if phase=="night" else "#9DDDD8"
    panel(d,(32,150,1168,303),t,edge=color,fill="#111725")
    if phase=="night":
        d.ellipse((80,174,185,279),fill="#C6B9F6")
        d.ellipse((111,164,195,250),fill="#111725")
        for i in range(12):
            x=225+i*70;h=18+(i*37)%52
            d.rectangle((x,288-h,x+43,288),fill="#202D43")
            d.rectangle((x+9,278-h,x+14,284-h),fill="#77739E")
    elif phase=="trial":
        d.line((117,181,117,265),fill=GOLD,width=6)
        d.line((71,199,163,199),fill=GOLD,width=4)
        for x in (71,163):
            d.line((x,199,x-26,242,x+26,242,x,199),fill=GOLD,width=2)
        d.line((85,266,149,266),fill=GOLD,width=5)
    elif phase=="morning":
        d.rounded_rectangle((70,175,205,278),radius=5,fill="#E6DFC9")
        for i in range(5):d.line((83,195+i*15,191,195+i*15),fill="#68675E",width=2)
    else:
        d.polygon([(78,194),(104,218),(129,183),(152,218),(178,194),(167,265),(89,265)],fill=color)
    text(d,(674,190),stage,32,color,width=830,bold=True)
    text(d,(674,238),headline or stage,23,WHITE,width=830)
    text(d,(674,276),f"{sum(p.alive for p in players)} / {len(players)} ALIVE",17,MUTED,width=600)
    for i,p in enumerate(players[:15]):
        x=32+i%5*229;y=320+i//5*112
        active=p.user_id==candidate_id
        c=RED if active else GREEN if p.alive else "#545C70"
        # Do not read any secret role unless the match is in its reveal phase.
        detail=(labels or {}).get(p.role,p.role) if phase=="reveal" else ""
        _tile(im,t,(x,y,x+220,y+101),p.user_id,p.name,avatars,
              label="متهم" if active else "حي" if p.alive else "مقصى",detail=detail,color=c,active=active)
    _bottom(im,t,"كشف الأدوار" if phase=="reveal" else "الأدوار سرية حتى نهاية المباراة",color)
    return im.resize((1200,800),Image.Resampling.LANCZOS)


WHEEL_COLORS=("#7159A8","#286A74","#A74A67","#B18048","#405E9A","#7E527F","#3B887B","#9E5860","#786D49","#625A9D")


def roulette(players,*,alive_ids,round_number,target_id=None,spin_angle=0,event_text=None,avatars=None,obscure_wheel=False,winner_id=None):
    alive=set(alive_ids);living=[p for p in players.values() if p.user_id in alive]
    im,t=scene("roulette",{"id":round_number},subtitle=f"ROYAL WHEEL / ROUND {round_number}")
    d=ImageDraw.Draw(im);panel(d,(32,150,625,660),t,edge=GOLD)
    cx,cy,r=328,408,226
    d.ellipse((cx-r-12,cy-r-12,cx+r+12,cy+r+12),fill=DARK,outline=GOLD,width=5)
    if living and not obscure_wheel:
        step=360/len(living)
        for i,p in enumerate(living):
            start=-90+spin_angle+i*step
            c=WHEEL_COLORS[i%len(WHEEL_COLORS)]
            d.pieslice((cx-r,cy-r,cx+r,cy+r),start,start+step,fill=c,outline="#111626",width=2)
            a=math.radians(start+step/2)
            x=cx+157*math.cos(a);y=cy+157*math.sin(a)
            text(d,(x,y),p.name,15,WHITE,width=110,bold=True)
    else:
        d.ellipse((cx-r,cy-r,cx+r,cy+r),fill="#151A30",outline="#6E608C",width=3)
        text(d,(cx,cy-88),"BLIND STORM" if obscure_wheel else "NO PLAYERS",20,MUTED,width=260)
    for a in range(0,360,15):
        q=math.radians(a);x=cx+236*math.cos(q);y=cy+236*math.sin(q)
        d.ellipse((x-3,y-3,x+3,y+3),fill=GOLD)
    d.ellipse((cx-57,cy-57,cx+57,cy+57),fill=DARK,outline=GOLD,width=4)
    text(d,(cx,cy),"PRIME",19,GOLD,width=105,bold=True)
    d.polygon([(cx-18,163),(cx+18,163),(cx,205)],fill=GOLD,outline=WHITE)
    for i,p in enumerate(list(players.values())[:10]):
        x=644+i%2*262;y=150+i//2*100
        active=p.user_id==target_id
        c=GOLD if active else "#78D6C0" if p.user_id in alive else "#545C70"
        _tile(im,t,(x,y,x+250,y+90),p.user_id,p.name,avatars,
              label="المستهدف" if active else "حي" if p.user_id in alive else "مقصى",
              detail=("SHIELD" if p.shield else "NO SHIELD") if p.user_id in alive else "",color=c,active=active)
    target=players.get(target_id)
    _bottom(im,t,event_text or ("الدور: "+target.name if target else "العجلة الملكية"),GOLD)
    return im.resize((1240,760),Image.Resampling.LANCZOS)


def royal_victory(players,winner_id,round_number,avatars=None):
    im,t=scene("roulette",{"id":round_number},title="ROYAL CHAMPION",subtitle="THE LAST SURVIVOR")
    d=ImageDraw.Draw(im);panel(d,(270,150,930,655),t,edge=GOLD,active=True)
    for r in (210,180,150):
        d.ellipse((600-r,400-r,600+r,400+r),outline="#6E573D",width=2)
    d.polygon([(510,224),(540,260),(574,207),(600,252),(626,207),(660,260),(690,224),(678,291),(522,291)],fill=GOLD,outline=WHITE)
    name=players[winner_id].name if winner_id in players else "الفائز"
    _avatar(im,avatars,winner_id,name,(516,315),168,"winner")
    d=ImageDraw.Draw(im);text(d,(600,532),name,40,WHITE,width=570,bold=True)
    pill(d,(430,578,770,618),f"CHAMPION / {round_number} ROUNDS",t,color=GOLD,filled=True)
    _bottom(im,t,"ملك روليت الملوك",GOLD)
    return im.resize((1240,760),Image.Resampling.LANCZOS)


def heist(players,*,stage,loot,heat,phase="planning",last_event="",avatars=None):
    im,t=scene("heist",{"id":min(stage+1,4)},subtitle="TEAM STRATEGY / OPERATIONS BOARD")
    d=ImageDraw.Draw(im);c=RED if heat>=65 else t.accent
    panel(d,(32,150,1168,426),t,edge=c)
    # A fictional stage map, not a real-world plan.
    for i in range(4):
        x=74+i*278
        if i<3:d.line((x+186,210,x+278,210),fill="#48566D",width=3)
        done=i<stage;active=i==min(stage,3)
        pill(d,(x,185,x+186,235),f"STAGE {i+1}",t,color=GREEN if done else c if active else MUTED,filled=active)
    panel(d,(68,258,580,405),t,edge=GOLD,fill=DARK,radius=15)
    text(d,(324,281),"الغنيمة داخل اللعبة",19,MUTED,width=450)
    text(d,(324,338),f"${loot:,}",44,GOLD,width=450,bold=True)
    panel(d,(600,258,1132,405),t,edge=c,fill=DARK,radius=15)
    text(d,(866,281),"مستوى الإنذار",19,MUTED,width=440)
    text(d,(866,328),f"{heat}%",35,c,width=420,bold=True)
    progress(d,(636,365,1096,382),heat,100,c)
    statuses={"active":"في المنافسة","withdrawn":"انسحب","arrested":"مقصى","winner":"ناجٍ","betrayed":"الفائز"}
    for i,p in enumerate(players[:8]):
        x=32+i%4*287;y=445+i//4*111
        won=p.status in {"winner","betrayed"}
        _tile(im,t,(x,y,x+276,y+100),p.user_id,p.name,avatars,
              label=statuses.get(p.status,p.status),detail=f"${p.payout:,}" if p.status!="active" else "SECRET DECISION",
              color="#545C70" if p.status=="arrested" else t.accent,winner=won)
    _bottom(im,t,last_event or "كل قرار يغير مصير الفريق",c)
    return im.resize((1200,820),Image.Resampling.LANCZOS)


def vaults(players,*,round_number,current_bid,leader_id,seconds_left,result=None,avatars=None):
    im,t=scene("vaults",{"id":round_number},subtitle=f"AUCTION HALL / ROUND {round_number}")
    d=ImageDraw.Draw(im)
    result=result or {}
    for i in range(3):
        x=32+i*382;v=i+1
        opened=result.get("vault")==v
        kind=result.get("content") if opened else None
        c=RED if kind=="trap" else GOLD if kind=="legendary" else GREEN if kind=="normal" else t.accent
        panel(d,(x,150,x+372,450),t,edge=c,active=opened)
        cx=x+186;cy=297
        for r in (98,78,55):
            d.ellipse((cx-r,cy-r,cx+r,cy+r),fill=mix(c,DARK,.89),outline=c,width=3)
        for a in range(0,360,45):
            q=math.radians(a);xx=cx+85*math.cos(q);yy=cy+85*math.sin(q)
            d.ellipse((xx-4,yy-4,xx+4,yy+4),fill=c)
        text(d,(cx,cy),{"trap":"TRAP","legendary":"RARE","normal":"SAFE"}.get(kind,"LOCK"),24,c,width=105,bold=True)
        pill(d,(x+74,401,x+298,432),f"VAULT 0{v}",t,color=c)
    panel(d,(32,469,1168,658),t,edge="#7C6C8D")
    leader=next((p for p in players if p.user_id==leader_id),None)
    if leader:_avatar(im,avatars,leader.user_id,leader.name,(52,498),68,"target")
    d=ImageDraw.Draw(im)
    text(d,(139,508),leader.name if leader else "لا يوجد متصدر",21,WHITE,width=330,anchor="lm",bold=True)
    text(d,(139,544),"CURRENT LEADER",14,MUTED,width=310,anchor="lm")
    text(d,(600,515),f"${current_bid:,}",38,GOLD,width=300,bold=True)
    text(d,(600,551),"HIGHEST BID",15,MUTED,width=300)
    c=RED if seconds_left<=3 else t.secondary
    text(d,(990,517),f"{max(0,seconds_left):.1f}s",35,c,width=270,bold=True)
    progress(d,(70,597,1130,614),seconds_left,(ACTIVE_PROFILE.get() or {}).get("rules",{}).get("bid_seconds",10),c)
    _bottom(im,t,{"legendary":"كنز أسطوري","normal":"مكسب عادي","trap":"فخ","": "الخزائن مغلقة حتى نهاية الجولة"}.get(result.get("content",""),"نتيجة المزاد"),c)
    return im.resize((1200,790),Image.Resampling.LANCZOS)


def connect_power(players,state,avatars=None):
    im,t=scene("connect4_power",{"id":"DUEL"},subtitle="POWER ARENA / FOUR SPECIAL ABILITIES")
    d=ImageDraw.Draw(im)
    colors={1:t.accent,2:t.secondary};power_labels={"heavy_anvil":"ANVIL","freeze_column":"FREEZE","disk_bomb":"BOMB","gravity_shift":"GRAVITY"}
    for p in players:
        i=p.player_no;x=32 if i==1 else 928;c=colors[i]
        active=state.current_player==i and not state.winner and not state.draw
        panel(d,(x,150,x+240,658),t,edge=GOLD if state.winner==i else c if active else "#46556C",active=active or state.winner==i)
        _avatar(im,avatars,i,p.name,(x+76,182),88,"winner" if state.winner==i else "target" if active else "alive")
        d=ImageDraw.Draw(im)
        text(d,(x+120,298),p.name,23,WHITE,width=210,bold=True)
        pill(d,(x+28,324,x+212,357),"YOUR TURN" if active else f"PLAYER {i}",t,color=c,filled=active)
        for j,(key,label) in enumerate(power_labels.items()):
            enabled=(ACTIVE_PROFILE.get() or {}).get("rules",{}).get(key,True)
            used=key in p.used_powers
            pill(d,(x+22,380+j*53,x+218,421+j*53),label+(" / OFF" if not enabled else " / USED" if used else " / READY"),t,color=MUTED if used or not enabled else c)
    panel(d,(286,150,914,658),t,edge="#546681")
    pill(d,(460,166,740,202),"GRAVITY UP" if state.gravity=="up" else "GRAVITY DOWN",t,color=t.secondary)
    step=65;x0=600-7*step//2;y0=232
    wins=set(state.winning_cells)
    for col in range(7):
        text(d,(x0+col*step+step//2,217),col+1,16,MUTED,width=50)
        if col==state.frozen_column:
            d.rounded_rectangle((x0+col*step,y0-2,x0+(col+1)*step-3,y0+6*step),radius=8,fill="#223E57",outline="#9AE6FF",width=2)
    for row in range(6):
        for col in range(7):
            cx=x0+col*step+step//2;cy=y0+row*step+step//2
            mark=state.board[row][col];c=colors.get(mark,"#44536D");won=(row,col) in wins
            d.ellipse((cx-29,cy-29,cx+29,cy+29),fill=DARK,outline=GREEN if won else c,width=4 if won else 2)
            if mark:
                d.ellipse((cx-24,cy-24,cx+24,cy+24),fill=mix(c,DARK,.35),outline=c,width=3)
                avatar=(avatars or {}).get(mark)
                if avatar is not None:
                    _avatar(im,{mark:avatar},mark,"",(cx-19,cy-19),38,"winner" if won else "alive")
                    d=ImageDraw.Draw(im)
                else:d.ellipse((cx-7,cy-7,cx+7,cy+7),fill=c)
    _bottom(im,t,state.last_action,GOLD if state.winner else t.accent)
    return im.resize((1200,850),Image.Resampling.LANCZOS)
