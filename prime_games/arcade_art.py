"""Game-specific original visual covers, rendered locally with no remote assets."""
from __future__ import annotations
from PIL import Image,ImageDraw,ImageFilter
from game_engine import _font,draw_arabic_text,image_to_file
from prime_games.registry import registry
from prime_games.banner_assets import banner_file

STYLE={
    "math":("MATH DUEL","#FFB45E"),
    "sequence":("SEQUENCE RUSH","#81A8FF"),
    "color":("COLOR CIPHER","#A78BFA"),
    "xo":("INFINITE XO","#36E4D6"),
    "connect4":("CONNECT FOUR","#F6C453"),
    "rps":("TACTICAL DUEL","#FF7A99"),
    "quiz":("KNOWLEDGE ARENA","#7FB7FF"),
    "memory":("MEMORY ROYALE","#B58BFF"),
    "dice":("DICE DUEL","#F78A60"),
    "word":("WORD VAULT","#62E5A9"),
    "crystal":("CRYSTAL CLASH","#31D6FF"),
}


def render_game_cover(key):
    approved = banner_file(key, "prime-arcade-portal.png")
    if approved is not None:
        return approved
    title,accent=STYLE.get(key,("PRIME GAME","#A78BFA"))
    game=registry.get(key)
    image=Image.new("RGBA",(1200,520),"#090E1D")
    glow=Image.new("RGBA",image.size,(0,0,0,0))
    gd=ImageDraw.Draw(glow)
    gd.ellipse((575,-200,1375,630),fill=accent+"68")
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(100)))
    draw=ImageDraw.Draw(image)
    for x in range(640,1200,65):
        draw.line((x,0,x-190,520),fill="#FFFFFF12",width=1)
    draw.rounded_rectangle((35,35,1165,485),radius=32,outline="#475877",width=2)
    draw.rounded_rectangle((70,66,570,454),radius=25,fill="#10192C",outline="#25374E",width=2)
    draw.rounded_rectangle((99,99,282,137),radius=18,fill=accent)
    draw.text((190,118),"PRIME ARCADE",font=_font(16,True),fill="#09111E",anchor="mm")
    # Fit the longest titles within the panel.
    size=46
    while draw.textlength(title,font=_font(size,True))>435 and size>20:
        size-=2
    draw.text((99,186),title,font=_font(size,True),fill="#F0F6FF")
    draw_arabic_text(draw,(535,265),game.name,font=_font(28,True),fill=accent,anchor="ra")
    draw.line((100,320,535,320),fill="#35445F",width=2)
    draw.text((100,348),f"{game.min_players}-{game.max_players} PLAYERS",font=_font(20,True),fill="#C9D5ED")
    draw.text((100,392),f"{game.reward_coins} COINS / WIN",font=_font(20,True),fill=accent)
    # Game-specific geometrical artwork.
    if key in {"xo","connect4","memory","crystal"}:
        n=3 if key=="xo" else 4
        step=90 if n==3 else 75
        x0=850-n*step//2;y0=260-n*step//2
        for i in range(n*n):
            x=x0+i%n*step;y=y0+i//n*step
            draw.rounded_rectangle((x,y,x+step-9,y+step-9),radius=14,fill="#1B2A45",outline=accent,width=3)
            cx=x+(step-9)//2;cy=y+(step-9)//2
            if key=="xo" and i%3==0:
                draw.line((cx-18,cy-18,cx+18,cy+18),fill=accent,width=7);draw.line((cx+18,cy-18,cx-18,cy+18),fill=accent,width=7)
            elif key=="crystal":
                draw.polygon([(cx,cy-24),(cx+20,cy),(cx,cy+24),(cx-20,cy)],fill=accent)
            elif key=="memory":
                draw.text((cx,cy),"?",font=_font(30,True),fill=accent,anchor="mm")
            else:
                draw.ellipse((cx-21,cy-21,cx+21,cy+21),outline=accent,width=5)
    elif key in {"math","sequence","color"}:
        for i,token in enumerate({"math":["+","−","×","="],"sequence":["2","4","8","?"],"color":["A1","B2","C3","D4"]}[key]):
            x=710+(i%2)*145;y=115+(i//2)*145
            tone=["#FF6482","#5B9BFF","#47D8A1","#FFD365"][i] if key=="color" else accent
            draw.rounded_rectangle((x,y,x+125,y+125),radius=24,fill="#18263B",outline=tone,width=5)
            draw.text((x+62,y+62),token,font=_font(45,True),fill=tone,anchor="mm")
    elif key=="dice":
        for x,y in [(720,160),(865,260)]:
            draw.rounded_rectangle((x,y,x+140,y+140),radius=27,fill="#17233C",outline=accent,width=5)
            for dx,dy in [(36,36),(104,36),(70,70),(36,104),(104,104)]:
                draw.ellipse((x+dx-8,y+dy-8,x+dx+8,y+dy+8),fill=accent)
    elif key=="word":
        draw.rounded_rectangle((680,128,1045,392),radius=34,fill="#17243D",outline=accent,width=6)
        draw.ellipse((782,170,942,330),outline=accent,width=8)
        for dx,dy in [(0,65),(0,-65),(65,0),(-65,0)]:
            draw.line((862,250,862+dx,250+dy),fill=accent,width=7)
    else:
        draw.ellipse((710,120,990,400),fill="#1C2C48",outline=accent,width=7)
        draw.text((850,260),"?" if key=="quiz" else "VS",font=_font(100,True),fill=accent,anchor="mm")
    return image_to_file(image,"prime-arcade-portal.png")
