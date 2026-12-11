"""Crystal Clash's distinct visual identity and scalable roster."""
from PIL import ImageDraw
from game_engine import create_luxury_canvas, draw_status_avatar, draw_arabic_text, _font

PALETTE = ("#31D6FF","#D46DFF","#FFB74A","#46E3A1","#FF6594","#F3E65C")


def render_crystal_clash(session,names,avatars):
    state=session["state"]
    players=session["players"]
    image=create_luxury_canvas(1200,760,"CRYSTAL CLASH","PRIME ARCADE / TERRITORY CONTROL",accent="#31D6FF")
    draw=ImageDraw.Draw(image)
    for i in range(16):
        x=420+i%4*95
        y=200+i//4*95
        owner=state["owners"][i]
        accent=PALETTE[players.index(owner)] if owner in players else "#35445F"
        draw.rounded_rectangle((x,y,x+86,y+86),radius=16,fill="#15243C",outline=accent,width=4)
        if owner is None:
            draw.polygon([(x+43,y+12),(x+69,y+43),(x+43,y+74),(x+17,y+43)],fill="#264C6A",outline="#31D6FF",width=3)
            draw.text((x+43,y+43),str(state["values"][i]),font=_font(24,True),fill="#FFFFFF",anchor="mm")
        else:
            draw.ellipse((x+20,y+20,x+66,y+66),fill=accent)
            draw.text((x+43,y+43),str(state["values"][i]),font=_font(23,True),fill="#0B1428",anchor="mm")
    for i,uid in enumerate(players):
        x=60 if i<3 else 850
        y=207+(i%3)*132
        accent=PALETTE[i]
        draw.rounded_rectangle((x,y,x+290,y+108),radius=18,fill="#101B30",outline=accent,width=3)
        draw_status_avatar(image,avatars[i],(x+14,y+17),64,status="winner" if uid==session.get("winner_id") else "alive")
        draw_arabic_text(draw,(x+95,y+29),names[i][:13],font=_font(18,True))
        draw.text((x+95,y+65),f"{state['scores'][str(uid)]:02d} PTS",font=_font(26,True),fill=accent)
    turn=session.get("current_player_id")
    footer="DRAW" if session.get("status")=="finished" and not session.get("winner_id") else (
        f"WINNER / {names[players.index(session['winner_id'])]}" if session.get("winner_id") in players else (
        f"TURN / {names[players.index(turn)]}" if turn in players else "ROOM CLOSED"))
    draw_arabic_text(draw,(600,640),footer,font=_font(24,True),fill="#E5F4FF",anchor="mm")
    draw.text((600,685),f"MOVE {state['moves']:02d} / {state['max_moves']:02d}",font=_font(20,True),fill="#8CC8EA",anchor="mm")
    return image
