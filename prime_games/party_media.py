"""Allowlisted, bounded public media retrieval with attribution and a map renderer."""
import asyncio
import html
import io
import json
import re
from functools import lru_cache
from urllib.parse import urlsplit,quote
import aiohttp
from PIL import Image,ImageDraw,ImageOps
from game_engine import _font,draw_arabic_text,image_to_file

UA="PRIME-ARCADE/1.0 (https://github.com/bajaberasob-art/prime-discord-bot-dashboard)"
MAP_URL="https://raw.githubusercontent.com/datasets/geo-boundaries-world-110m/main/countries.geojson"
MAX_BYTES=8*1024*1024


async def fetch(url,hosts,params=None):
    parsed=urlsplit(url)
    if parsed.scheme!="https" or parsed.hostname not in hosts or parsed.username or parsed.password:
        raise ValueError("invalid_media_host")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12),headers={"User-Agent":UA},trust_env=False) as session:
        async with session.get(url,params=params,allow_redirects=False) as response:
            response.raise_for_status()
            if response.status!=200:raise ValueError("media_unavailable")
            data=bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data)>MAX_BYTES:raise ValueError("media_too_large")
            return bytes(data)


def clean_image(data):
    with Image.open(io.BytesIO(data)) as source:
        if source.width*source.height>25_000_000:raise ValueError("media_dimensions")
        source=ImageOps.exif_transpose(source).convert("RGB")
        source.thumbnail((1100,720))
        result=Image.new("RGB",source.size)
        result.paste(source)
        return result


def plain(value):
    return html.unescape(re.sub(r"<[^>]+>","",value)).strip()


async def load_puzzle_image(puzzle):
    if puzzle.visual:
        return await asyncio.to_thread(visual_art,puzzle.visual),""
    if puzzle.image_key:
        data=await fetch("https://flagcdn.com/w640/"+puzzle.image_key+".png",{"flagcdn.com"})
        return await asyncio.to_thread(clean_image,data),"Flagpedia — https://flagpedia.net"
    if puzzle.location:
        title=puzzle.location[4]
        params={"action":"query","format":"json","titles":"File:"+title,"prop":"imageinfo","iiprop":"url|extmetadata","iiurlwidth":960}
        response=json.loads(await fetch("https://commons.wikimedia.org/w/api.php",{"commons.wikimedia.org"},params))
        page=next(iter(response["query"]["pages"].values()))
        info=page["imageinfo"][0]
        meta=info.get("extmetadata",{})
        license_name=plain(meta.get("LicenseShortName",{}).get("value",""))
        author=plain(meta.get("Artist",{}).get("value",""))
        if not (license_name.startswith(("CC BY","CC0")) or license_name=="Public domain"):
            raise ValueError("unsupported_license")
        if license_name.startswith("CC BY") and not author:raise ValueError("missing_author")
        data=await fetch(info["thumburl"],{"upload.wikimedia.org"})
        url="https://commons.wikimedia.org/wiki/File:"+quote(title.replace(" ","_"))
        credit=f"{author[:160]} | {license_name[:80]} | <{url}> | resized"
        return await asyncio.to_thread(clean_image,data),credit
    return None,""


def visual_art(visual):
    mode,grid,other=visual
    image=Image.new("RGB",(1100,600),"#172334")
    draw=ImageDraw.Draw(image)
    colors=("#91AFC4","#D6B882","#B4A3CD","#89B6AC")
    def shape(value,x,y,size):
        color=colors[value]
        r=size//2
        if value==0:draw.ellipse((x-r,y-r,x+r,y+r),fill=color)
        elif value==1:draw.rounded_rectangle((x-r,y-r,x+r,y+r),radius=5,fill=color)
        elif value==2:draw.polygon([(x,y-r),(x-r,y+r),(x+r,y+r)],fill=color)
        else:draw.polygon([(x,y-r),(x+r,y),(x,y+r),(x-r,y)],fill=color)
    def board(values,cols,x0,y0,cell,numbered=True):
        for i,value in enumerate(values):
            x=x0+i%cols*cell;y=y0+i//cols*cell
            draw.rounded_rectangle((x+4,y+4,x+cell-4,y+cell-4),radius=10,fill="#253549",outline="#42556C",width=1)
            shape(value,x+cell//2,y+cell//2,cell//3)
            if numbered:draw.text((x+9,y+7),str(i+1),font=_font(15),fill="#DCE4EF")
    if mode=="spot":
        draw.text((285,38),"A",font=_font(26,True),fill="#DCE4EF",anchor="mm")
        draw.text((815,38),"B",font=_font(26,True),fill="#DCE4EF",anchor="mm")
        board(grid,4,65,76,110);board(other,4,595,76,110)
    elif mode=="count":
        board(grid,6,310,58,80,False)
    else:
        board(grid,5,300,48,100)
    return image


def prompt_art(title,prompt,photo=None):
    from prime_games.visual_kit import scene,panel,pill,text,WHITE,MUTED
    image,t=scene("party",{"id":"LIVE"},title=title,subtitle="ECLIPSE / LIVE COMMUNITY CHALLENGE")
    draw=ImageDraw.Draw(image)
    panel(draw,(35,150,1165,660),t,edge=t.accent)
    if photo:
        fit=ImageOps.contain(photo.convert("RGB"),(1080,476))
        image.paste(fit,((1200-fit.width)//2,166+(476-fit.height)//2))
    else:
        words=prompt.split();lines=[];line=""
        for word in words:
            if len(line)+len(word)>42 and line:lines.append(line);line=word
            else:line=(line+" "+word).strip()
        if line:lines.append(line)
        shown=lines[:8]
        for i,line in enumerate(shown):
            text(draw,(600,390+(i-(len(shown)-1)/2)*49),line,32,WHITE,width=1040,bold=True)
    pill(draw,(375,682,825,722),"PRIME PARTY / LIVE ROUND",t,color=t.secondary)
    return image_to_file(image,"prime-party.png")


_MAP_CACHE=None
_MAP_LOCK=asyncio.Lock()


async def world_geometry():
    global _MAP_CACHE
    async with _MAP_LOCK:
        if _MAP_CACHE is None:
            try:
                data=await fetch(MAP_URL,{"raw.githubusercontent.com"})
                obj=json.loads(data)
                if obj.get("type")!="FeatureCollection":raise ValueError("invalid_map")
                _MAP_CACHE=obj["features"]
            except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,KeyError):
                return None
        return _MAP_CACHE


def reveal_map(location,rows,features):
    image=Image.new("RGB",(1200,760),"#111827")
    draw=ImageDraw.Draw(image)
    draw.text((600,42),"GEO HUNT / ROUND REVEAL",font=_font(28,True),fill="#E2E8F0",anchor="mm")
    def xy(lat,lon):return 50+(lon+180)/360*1100,90+(90-lat)/180*550
    draw.rectangle((50,90,1150,640),fill="#182C40",outline="#61758B")
    for lat in range(-60,90,30):
        draw.line((xy(lat,-180),xy(lat,180)),fill="#30495E")
    for lon in range(-150,180,30):
        draw.line((xy(-90,lon),xy(90,lon)),fill="#30495E")
    if features:
        for feature in features:
            g=feature.get("geometry") or {}
            polys=[g["coordinates"]] if g.get("type")=="Polygon" else g.get("coordinates",[]) if g.get("type")=="MultiPolygon" else []
            for poly in polys:
                if not poly:continue
                ring=poly[0]
                # Skip discontinuities across the dateline instead of drawing a false land bridge.
                if any(abs(a[0]-b[0])>180 for a,b in zip(ring,ring[1:])):continue
                draw.polygon([xy(p[1],p[0]) for p in ring],fill="#566A6D",outline="#8A9B99")
    _,_,lat,lon,_=location
    x,y=xy(lat,lon)
    # All valid guesses are plotted; labels for the top 15 remain legible.
    for i,row in enumerate(rows):
        gx,gy=xy(row[4],row[5])
        if abs(gx-x)<550:draw.line((gx,gy,x,y),fill="#7D91A6",width=1)
        draw.ellipse((gx-5,gy-5,gx+5,gy+5),fill="#93C5FD")
        if i<15:draw.text((gx+7,gy-12),str(i+1),font=_font(16,True),fill="#FFFFFF",stroke_width=2,stroke_fill="#172033")
    draw.ellipse((x-11,y-11,x+11,y+11),fill="#F7D58C",outline="#FFFFFF",width=2)
    draw.text((x+14,y-17),"TARGET",font=_font(16,True),fill="#F7D58C",stroke_width=2,stroke_fill="#172033")
    draw.text((600,680),"Gold: actual location  /  Blue: player guesses",font=_font(22,True),fill="#D0D9E6",anchor="mm")
    draw.text((600,720),"Natural Earth / illustrative world map" if features else "Coordinate grid / map source unavailable",font=_font(17),fill="#A0AEC0",anchor="mm")
    return image_to_file(image,"prime-geo-result.png")
