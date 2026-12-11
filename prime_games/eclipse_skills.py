"""Eclipse layouts for the remaining four registered room games."""
from PIL import ImageDraw
from prime_games.visual_kit import scene,panel,pill,text,progress,footer,WHITE,MUTED,GOLD,GREEN
from prime_games.eclipse_multiplayer import _avatar
PALETTE=("#55D7FF","#DA9AFF","#FFBE70","#79E5B3","#FA90B4","#E6DB79")

def roster(image,t,session,names,avatars):
    d=ImageDraw.Draw(image)
    for i,uid in enumerate(session["players"]):
        x=32 if i<3 else 928
        y=158+(i%3)*160
        c=PALETTE[i%len(PALETTE)]
        active=uid==session.get("current_player_id") and session.get("status")=="active"
        winner=uid==session.get("winner_id")
        panel(d,(x,y,x+240,y+147),t,edge=GOLD if winner else c if active else "#4B566F",active=active or winner,radius=16)
        name=names[i]
        _avatar(image,{uid:avatars[i]} if i<len(avatars) else {},uid,name,(x+14,y+18),60,"winner" if winner else "target" if active else "alive")
        d=ImageDraw.Draw(image)
        text(d,(x+85,y+36),name,19,WHITE,width=142,anchor="lm",bold=True)
        text(d,(x+85,y+64),f"{session['state']['scores'].get(str(uid),0)} PTS",22,c,width=142,anchor="lm",bold=True)
        pill(d,(x+17,y+103,x+223,y+135),"WINNER" if winner else "YOUR TURN" if active else f"PLAYER {i+1}",t,color=GOLD if winner else c,filled=active or winner)

def challenge(session,names,avatars):
    key=session["game_key"];s=session["state"]
    image,t=scene(key,session)
    roster(image,t,session,names,avatars)
    d=ImageDraw.Draw(image);panel(d,(286,156,914,638),t,edge=t.accent)
    idx=s["round"];puzzles=s["puzzles"]
    progress(d,(328,180,872,192),idx,len(puzzles),t.accent)
    text(d,(600,222),f"ROUND {min(idx+1,len(puzzles))}/{len(puzzles)}",17,MUTED,width=500,bold=True)
    if idx<len(puzzles):
        p=puzzles[idx]
        panel(d,(322,250,878,347),t,edge=t.secondary,fill="#101927",radius=14)
        text(d,(600,298),p["prompt"],35,WHITE,width=530,bold=True)
        if key=="color":
            for i,item in enumerate(p["legend"]):
                x=333+i*135
                d.rounded_rectangle((x,372,x+124,447),radius=12,fill=item["color"],outline=WHITE,width=2)
                text(d,(x+62,410),item["code"],24,"#101927",width=100,bold=True)
                text(d,(x+62,465),item["name"],17,WHITE,width=125)
        elif key=="math":
            text(d,(600,417),"CALCULATE / CHOOSE",20,t.accent,width=480,bold=True)
        else:
            for i in range(5):
                x=440+i*80
                d.ellipse((x-16,395,x+16,427),fill=t.accent if i<4 else "#28354E",outline=t.secondary,width=2)
        for i,option in enumerate(p["options"]):
            x=330+i*135
            panel(d,(x,498,x+125,570),t,edge=t.accent,radius=12)
            text(d,(x+62,534),option,27,WHITE,width=112,bold=True)
    else:text(d,(600,392),"MATCH COMPLETE",36,GOLD,width=540,bold=True)
    if s.get("last"):text(d,(600,605),"CORRECT" if s["last"]["correct"] else "MISSED",19,GREEN if s["last"]["correct"] else "#FA8098",width=440,bold=True)
    return footer(image,t,session,names,"اختر الإجابة الصحيحة")

def crystal(session,names,avatars):
    s=session["state"];image,t=scene("crystal",session)
    roster(image,t,session,names,avatars)
    d=ImageDraw.Draw(image);panel(d,(286,156,914,638),t,edge=t.accent)
    progress(d,(338,177,862,190),s["moves"],s["max_moves"],t.accent)
    text(d,(600,210),f"TURN {s['moves']}/{s['max_moves']}",16,MUTED,width=480,bold=True)
    for i,(v,owner) in enumerate(zip(s["values"],s["owners"])):
        x=410+i%4*97;y=234+i//4*94;cx=x+43;cy=y+43
        c=PALETTE[session["players"].index(owner)] if owner in session["players"] else t.accent
        d.rounded_rectangle((x,y,x+86,y+86),radius=13,fill="#102034",outline=c if owner else "#4A5773",width=3 if owner else 1)
        d.polygon([(cx,cy-28),(cx+27,cy),(cx,cy+28),(cx-27,cy)],fill=c if owner else "#264B67",outline=c,width=2)
        text(d,(cx,cy),v,25,"#0A1521" if owner else WHITE,width=50,bold=True)
        text(d,(x+8,y+12),i+1,12,MUTED,width=22,anchor="lm")
    return footer(image,t,session,names,"البلورات المتجاورة تمنحك نقاطًا إضافية")
