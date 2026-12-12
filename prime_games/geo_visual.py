"""Calm PRIME visual identity: avatar map and cumulative scoreboard."""
import math
from PIL import Image,ImageDraw,ImageOps
from game_engine import _font,draw_arabic_text,image_to_file
from prime_games.party_data import COUNTRIES

COLORS=("#8CAAD1","#D4AE7A","#88B9A5","#B9A3CF","#CF8F91","#A1BBC6","#C8C18E","#A1A9D4")


def frame_for(location,rows):
    lat,lon=location[2:4]
    points=[(lat,lon)]+[(r[4],r[5]) for r in rows]
    # Choose shortest circular longitude interval (including across dateline).
    angles=sorted(p[1]%360 for p in points)
    gaps=[((angles[(i+1)%len(angles)]-angles[i])%360,i) for i in range(len(angles))]
    _,idx=max(gaps)
    start=angles[(idx+1)%len(angles)]
    wrapped=[start+(a-start)%360 for a in angles]
    center=(min(wrapped)+max(wrapped))/2
    cy=(min(p[0] for p in points)+max(p[0] for p in points))/2
    span=max(12,(max(wrapped)-min(wrapped))*1.35,(max(p[0] for p in points)-min(p[0] for p in points))*2.05)
    return center,cy,min(360,span)


def avatar_at(image,avatar,x,y,color,size=50):
    x,y=int(x),int(y)
    draw=ImageDraw.Draw(image)
    r=size//2
    draw.ellipse((x-r-3,y-r-3,x+r+3,y+r+3),fill=color,outline="#FFFFFF",width=1)
    if avatar is not None:
        pic=ImageOps.fit(avatar.convert("RGB"),(size,size))
        mask=Image.new("L",(size,size));ImageDraw.Draw(mask).ellipse((0,0,size-1,size-1),fill=255)
        image.paste(pic,(x-r,y-r),mask)


def map_art(location,rows,features,avatars):
    image=Image.new("RGB",(1200,760),"#15212D")
    draw=ImageDraw.Draw(image)
    code,place,lat,lon,_=location
    draw_arabic_text(draw,(600,44),COUNTRIES[code][0]+" · الموقع الحقيقي",font=_font(33,True),fill="#F3D5A1",anchor="mm")
    pane=Image.new("RGB",(1140,570),"#B6D0DE");d=ImageDraw.Draw(pane)
    cx,cy,span=frame_for(location,rows)
    def wrap(lon):return cx+((lon-cx+180)%360)-180
    def xy(lat,lon):return 570+(wrap(lon)-cx)*1140/span,285-(lat-cy)*1140/span
    for feature in features or []:
        g=feature.get("geometry") or {}
        polys=[g.get("coordinates",[])] if g.get("type")=="Polygon" else g.get("coordinates",[]) if g.get("type")=="MultiPolygon" else []
        for poly in polys:
            if not poly:continue
            ring=poly[0]
            xs=[wrap(p[0]) for p in ring]
            if any(abs(a-b)>180 for a,b in zip(xs,xs[1:])):continue
            d.polygon([xy(p[1],p[0]) for p in ring],fill="#D8DFCB",outline="#A6B4A9")
    if not features:
        for i in range(0,1140,95):d.line((i,0,i,570),fill="#96B5C5")
        for i in range(0,570,95):d.line((0,i,1140,i),fill="#96B5C5")
    tx,ty=xy(lat,lon)
    # Label nearby countries without crowding the target or guess markers.
    if features:
        labels=[]
        reserved=[(tx,ty)]+[xy(row[4],row[5]) for row in rows]
        for _,country,clat,clon in COUNTRIES.values():
            px,py=xy(clat,clon)
            if not (65<px<1075 and 20<py<550):continue
            if any(math.hypot(px-x,py-y)<65 for x,y in reserved):continue
            if any(abs(px-x)<110 and abs(py-y)<28 for x,y in labels):continue
            d.text((px,py),country,font=_font(15,True),fill="#4B6264",stroke_width=1,stroke_fill="#E5E8D8",anchor="mm")
            labels.append((px,py))
    coords=[]
    for i,row in enumerate(rows):
        gx,gy=xy(row[4],row[5]);color=COLORS[i%8]
        length=math.hypot(gx-tx,gy-ty)
        if length:
            for j in range(0,int(length),16):
                a=j/length;z=min(1,(j+8)/length)
                d.line((tx+(gx-tx)*a,ty+(gy-ty)*a,tx+(gx-tx)*z,ty+(gy-ty)*z),fill=color,width=4)
        # Offset colliding markers but keep a leader to actual guess.
        mx,my=max(30,min(1110,gx)),max(30,min(540,gy))
        for attempt in range(24):
            if all(math.hypot(mx-x,my-y)>=58 for x,y in coords) and math.hypot(mx-tx,my-ty)>=40:break
            angle=attempt*2.4
            r=58+attempt*5
            mx=max(30,min(1110,gx+math.cos(angle)*r));my=max(30,min(540,gy+math.sin(angle)*r))
        coords.append((mx,my))
        d.line((gx,gy,mx,my),fill=color,width=2)
        avatar_at(pane,avatars.get(row[0]),mx,my,color,48)
        d.text((mx+24,my-24),str(i+1),font=_font(17,True),fill="#17212D",stroke_width=2,stroke_fill="#FFFFFF",anchor="mm")
    d.ellipse((tx-12,ty-12,tx+12,ty+12),fill="#CFA05A",outline="#FFFFFF",width=3)
    image.paste(pane,(30,90))
    draw.text((600,690),"GEO HUNT  /  PRIME ARCADE",font=_font(23,True),fill="#D7E1EC",anchor="mm")
    draw.text((600,730),"Natural Earth boundaries" if features else "Coordinate grid • map data unavailable",font=_font(16),fill="#A9B9C9",anchor="mm")
    return image_to_file(image,"prime-geo-map.png")


def score_art(players,totals,gains,names,avatars,index,count,*,unanswered=()):
    image=Image.new("RGB",(1200,760),"#15212D");d=ImageDraw.Draw(image)
    d.text((600,45),f"GEO HUNT  /  ROUND {index:02d} OF {count:02d}",font=_font(29,True),fill="#D9E5F1",anchor="mm")
    for i,uid in enumerate(sorted(players,key=lambda u:(-totals[u],u))):
        x=34+(i%4)*285;y=110+(i//4)*295
        color=COLORS[i%8]
        d.rounded_rectangle((x,y,x+270,y+270),radius=23,fill="#233345",outline=color,width=2)
        avatar_at(image,avatars.get(uid),x+135,y+75,color,92)
        draw_arabic_text(d,(x+135,y+145),names.get(uid,"Player")[:15],font=_font(22,True),fill="#F0F5FA",anchor="mm")
        d.text((x+135,y+195),f"{totals[uid]:,}",font=_font(40,True),fill="#F0F5FA",anchor="mm")
        if uid in unanswered:
            draw_arabic_text(d,(x+135,y+240),"+0 · لم يجب",font=_font(20,True),fill="#A9B9C9",anchor="mm")
        else:
            d.text((x+135,y+240),f"+{gains.get(uid,0):,}",font=_font(23,True),fill=color,anchor="mm")
    d.text((600,727),"TOTAL SCORE  /  ROUND GAIN",font=_font(19),fill="#A9B9C9",anchor="mm")
    return image_to_file(image,"prime-geo-scores.png")
