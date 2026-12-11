"""Local simulated participants: never Discord members or economy identities."""
from __future__ import annotations
import random
from dataclasses import dataclass
from PIL import Image,ImageDraw

PERSONAS=(
    ("PHANTOM","cautious","#A68CF6"),
    ("TITAN","aggressive","#FA777E"),
    ("NOVA","strategic","#70E4F4"),
    ("LUNA","cautious","#C1A5F6"),
    ("JOKER","random","#75D8A1"),
    ("ZERO","strategic","#729EFF"),
)
LEVELS=("easy","medium","hard","mixed")


@dataclass(frozen=True)
class ComputerSeat:
    id:int
    name:str
    style:str
    difficulty:str
    accent:str
    bot:bool=True
    prime_simulated:bool=True
    voice:object=None
    @property
    def display_name(self):return self.name


def seat(index,level="medium"):
    if type(index) is not int or not 1<=index<=24 or level not in LEVELS:raise ValueError("invalid_computer_seat")
    name,style,color=PERSONAS[(index-1)%len(PERSONAS)]
    difficulty=("easy","medium","hard")[(index-1)%3] if level=="mixed" else level
    return ComputerSeat(-index,f"AI {name} {index}",style,difficulty,color)


def is_ai(member):
    return isinstance(member,ComputerSeat)


def ai_avatar(member,size):
    from game_engine import _font
    im=Image.new("RGBA",(size,size),"#0B1324")
    d=ImageDraw.Draw(im);s=size/100;c=member.accent
    def box(a):return tuple(round(v*s) for v in a)
    d.ellipse(box((3,3,97,97)),outline=c,width=max(1,round(3*s)))
    d.rounded_rectangle(box((21,24,79,70)),radius=max(2,round(13*s)),fill="#263248",outline=c,width=max(1,round(2*s)))
    for x in (35,58):d.rounded_rectangle(box((x,40,x+10,48)),radius=max(1,round(3*s)),fill=c)
    d.line(box((50,24,50,14)),fill=c,width=max(1,round(2*s)))
    d.ellipse(box((46,10,54,18)),fill=c)
    d.text((size//2,int(size*.81)),"AI",font=_font(max(9,int(size*.16)),True),fill="#F2F6FF",anchor="mm")
    return im


def actor_label(uid):
    return seat(-uid).name if type(uid) is int and -24<=uid<0 else f"<@{uid}>"


def choose(member,values,*,preferred=None,rng=None):
    rng=rng or random
    values=list(values)
    if not values: return None
    if preferred in values and member.difficulty!="easy" and member.style!="random" and rng.random()<(.9 if member.difficulty=="hard" else .65):
        return preferred
    return rng.choice(values)


def response_delay(member,rng=None):
    rng=rng or random
    base={"easy":2.6,"medium":1.5,"hard":.85}[member.difficulty]
    return base+rng.uniform(.1,.7)+(0.35 if member.style=="cautious" else 0)


def heist_decision(member,stage,heat):
    choices=["cooperate","support","withdraw"]+(["betray"] if stage==3 else [])
    preferred="support" if heat>=55 or member.style=="cautious" else "betray" if stage==3 and member.style=="aggressive" else "cooperate"
    return choose(member,choices,preferred=preferred)


def nomination(member,actor,public_ids,known_allies=()):
    candidates=[uid for uid in public_ids if uid!=actor and uid not in known_allies]
    return choose(member,candidates) if candidates else 0
