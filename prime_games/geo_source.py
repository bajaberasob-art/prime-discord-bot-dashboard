"""Optional Mapillary street photography, with licensed Commons fallback."""
import asyncio
import json
import math
import os
import random
from urllib.parse import urlsplit,quote
from prime_games.party_data import COUNTRIES,LOCATIONS,Puzzle
from prime_games.party_media import fetch,clean_image,load_puzzle_image

# Inland seed locations; small bounding boxes prevent cross-border ambiguity.
SEEDS=(
    ("co",6.251,-75.563),("br",-22.905,-43.195),("ar",-31.42,-64.18),
    ("pe",-13.52,-71.97),("cl",-33.045,-71.62),("mx",20.67,-103.35),
    ("ca",45.50,-73.57),("us",35.59,-82.55),("fr",43.61,3.88),
    ("gb",53.96,-1.08),("de",48.78,9.18),("it",43.77,11.25),
    ("es",37.39,-5.99),("pt",41.15,-8.61),("no",60.39,5.32),
    ("se",57.71,11.97),("fi",61.50,23.76),("ch",46.95,7.45),
    ("tr",38.42,27.14),("ma",31.63,-7.98),("eg",30.04,31.24),
    ("sa",21.54,39.17),("om",23.59,58.41),("jp",34.69,135.50),
    ("kr",35.18,129.08),("th",18.79,98.98),("id",-7.80,110.36),
    ("au",-37.81,144.96),("nz",-43.53,172.63),("ke",-1.29,36.82),
    ("za",-33.92,18.42),("et",9.03,38.74),("bi",-3.38,29.36),
)


def hint_region(code):
    for group,label in (
        ("co br ar pe cl","أمريكا الجنوبية"),("mx us ca","أمريكا الشمالية"),
        ("fr gb de it es pt gr nl no se fi ch ru","أوروبا أو غرب أوراسيا"),
        ("eg ma dz tn ke za ng et bi","أفريقيا"),("au nz","أوقيانوسيا"),
        ("sa ye ae om qa kw jo iq tr","غرب آسيا"),
    ):
        if code in group.split():return label
    return "آسيا"


async def street_photo(seed,token,seen):
    code,lat,lon=seed
    d=.018
    params={"access_token":token,"bbox":f"{lon-d},{lat-d},{lon+d},{lat+d}",
            "fields":"id,computed_geometry,geometry,thumb_1024_url,creator","limit":30}
    result=json.loads(await fetch("https://graph.mapillary.com/images",{"graph.mapillary.com"},params))
    candidates=list(result.get("data",[]));random.shuffle(candidates)
    for entry in candidates:
        image_id=str(entry.get("id",""))
        creator=entry.get("creator") or {}
        user=str(creator.get("username",""))
        url=entry.get("thumb_1024_url")
        geom=entry.get("computed_geometry") or entry.get("geometry") or {}
        coords=geom.get("coordinates",[])
        if not image_id.isdecimal() or image_id in seen or not user or not url or len(coords)!=2:continue
        glon,glat=map(float,coords)
        if not (math.isfinite(glat) and math.isfinite(glon) and abs(glat-lat)<=d and abs(glon-lon)<=d):continue
        host=urlsplit(url).hostname or ""
        if not (host.endswith(".fbcdn.net") or host.endswith(".mapillary.com")):continue
        data=await fetch(url,{host})
        photo=await asyncio.to_thread(clean_image,data)
        seen.add(image_id)
        credit=f"Mapillary image {image_id} by {user[:80]} | CC BY-SA 4.0 | <https://www.mapillary.com/app/?pKey={image_id}> | <https://www.mapillary.com/app/user/{quote(user,safe='')}> | <https://creativecommons.org/licenses/by-sa/4.0/> | resized"
        return Puzzle("خمن الدولة",(),location=(code,"موقع تصوير",glat,glon,"")),photo,credit
    return None


class GeoSource:
    def __init__(self,source):
        self.token=os.getenv("MAPILLARY_ACCESS_TOKEN","").strip() if source=="auto" else ""
        self.seeds=list(SEEDS);random.shuffle(self.seeds)
        self.commons=list(LOCATIONS);random.shuffle(self.commons)
        self.seen=set()

    async def next(self):
        # Bound each round's network retries. Never log token-bearing URLs.
        if self.token:
            for _ in range(min(2,len(self.seeds))):
                try:
                    result=await street_photo(self.seeds.pop(),self.token,self.seen)
                    if result:return result
                except Exception:
                    continue
        while self.commons:
            code,place,lat,lon,title=self.commons.pop()
            puzzle=Puzzle("خمن الدولة",(),location=(code,place,lat,lon,title))
            try:
                photo,credit=await load_puzzle_image(puzzle)
                return puzzle,photo,credit
            except Exception:
                continue
        return None
