"""Game-specific puzzle board with full multiplayer scores."""
from PIL import ImageDraw
from game_engine import create_luxury_canvas, draw_status_avatar,draw_arabic_text,_font

THEMES={"math":("MATH DUEL","#FFB45E"),"sequence":("SEQUENCE RUSH","#81A8FF"),"color":("COLOR CIPHER","#A78BFA")}


def render_challenge(session,names,avatars):
    key=session["game_key"]
    title,accent=THEMES[key]
    state=session["state"]
    players=session["players"]
    image=create_luxury_canvas(1200,760,title,"PRIME ARCADE / SKILL CHALLENGE",accent=accent)
    draw=ImageDraw.Draw(image)
    index=state["round"]
    for i,uid in enumerate(players):
        x=60+(i%2)*930
        y=170+(i//2)*132
        draw.rounded_rectangle((x,y,x+210,y+112),radius=18,fill="#111B30",outline=accent if uid==session.get("current_player_id") else "#3E5271",width=3)
        draw_status_avatar(image,avatars[i],(x+12,y+17),56,status="winner" if session.get("winner_id")==uid else "alive")
        draw_arabic_text(draw,(x+78,y+22),names[i][:12],font=_font(17,True),fill="#F0F6FF")
        draw.text((x+78,y+58),f"{state['scores'][str(uid)]} PTS",font=_font(23,True),fill=accent)
    draw.rounded_rectangle((300,170,900,610),radius=26,fill="#101B30",outline=accent,width=3)
    if index<len(state["puzzles"]):
        puzzle=state["puzzles"][index]
        draw.text((600,205),f"ROUND {index+1:02d} / {len(state['puzzles']):02d}",font=_font(23,True),fill=accent,anchor="mm")
        draw_arabic_text(draw,(600,275),puzzle["prompt"],font=_font(32,True),fill="#F4F6FF",anchor="mm")
        if key=="color":
            for i,item in enumerate(puzzle["legend"]):
                x=340+i*132
                draw.rounded_rectangle((x,330,x+115,405),radius=12,fill=item["color"])
                draw.text((x+57,365),item["code"],font=_font(24,True),fill="#101421",anchor="mm")
                draw_arabic_text(draw,(x+57,430),item["name"],font=_font(18,True),fill="#F4F6FF",anchor="mm")
        for i,option in enumerate(puzzle["options"]):
            x=345+i*130
            y=490
            draw.rounded_rectangle((x,y,x+120,y+70),radius=14,fill="#1C2C48",outline=accent,width=2)
            draw.text((x+60,y+35),option,font=_font(27,True),fill="#FFFFFF",anchor="mm")
    else:
        winner=session.get("winner_id")
        draw.text((600,315),"VICTORY" if winner else "DRAW",font=_font(56,True),fill=accent,anchor="mm")
        if winner in players:
            draw_arabic_text(draw,(600,405),names[players.index(winner)],font=_font(38,True),fill="#FFFFFF",anchor="mm")
    if state.get("last"):
        last=state["last"]
        draw.text((600,660),"CORRECT" if last["correct"] else "MISSED",font=_font(26,True),fill="#48D8A1" if last["correct"] else "#F78194",anchor="mm")
    return image
