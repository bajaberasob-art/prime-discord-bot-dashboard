"""Validated per-guild gameplay policy. Rules are snapshotted into new matches."""
import json

# (default, min, max, step) for numbers; bool for switches.
FIELDS={
    "xo":{"freeze":True,"move_cap":(0,0,160,10)},
    "connect4":{"flip":True},
    "memory":{"boost":True,"trap":True},
    "dice":{"heal":True,"double":True,"shield":True,"reroll":True,"critical":True,"health":(4,2,6,1),"round_cap":(20,4,40,1)},
    "rps":{"heal":True,"double":True,"shield":True,"health":(4,2,6,1),"round_cap":(20,4,40,1)},
    "quiz":{"fifty":True,"rounds":(8,2,8,2)},
    "word":{"hint":True,"reveal":True,"rounds":(6,2,6,2)},
    "mafia":{"night_seconds":(90,30,180,5),"day_seconds":(60,20,120,5),"trial_seconds":(20,10,60,5)},
    "roulette_royale":{"turn_seconds":(15,10,60,1)},
    "bank_heist":{"turn_seconds":(35,15,90,5)},
    "blind_vaults":{"bid_seconds":(10,5,30,1),"rounds":(3,1,8,1)},
    "connect4_power":{"heavy_anvil":True,"freeze_column":True,"disk_bomb":True,"gravity_shift":True},
    "uno_visual":{"swap":True,"idle_seconds":(450,120,900,30)},
    "musical_chairs":{"music_min_seconds":(4,2,15,1),"music_max_seconds":(8,3,25,1),"seating_seconds":(9,3,25,1)},
    "buckshot":{"turn_seconds":(20,10,60,1)},
}

def defaults(key):
    return {k:v if type(v) is bool else v[0] for k,v in FIELDS.get(key,{}).items()}

def describe(key):
    return {k:{"type":"bool","default":v} if type(v) is bool else
            {"type":"int","default":v[0],"min":v[1],"max":v[2],"step":v[3]}
            for k,v in FIELDS.get(key,{}).items()}

def validate(key,values):
    if key not in FIELDS or not isinstance(values,dict) or set(values)-set(FIELDS[key]):
        raise ValueError("invalid_game_rules")
    result=defaults(key)
    for k,value in values.items():
        spec=FIELDS[key][k]
        if type(spec) is bool:
            if type(value) is not bool:raise ValueError("invalid_game_rule")
        elif type(value) is not int or not spec[1]<=value<=spec[2] or (value-spec[1])%spec[3]:
            raise ValueError("invalid_game_rule")
        result[k]=value
    if key=="musical_chairs" and result["music_min_seconds"]>result["music_max_seconds"]:
        raise ValueError("invalid_music_range")
    if key=="xo" and 0<result["move_cap"]<10:
        raise ValueError("invalid_move_cap")
    return result

async def ensure_rules_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_rules(
        guild_id INTEGER NOT NULL,game_key TEXT NOT NULL,rules_json TEXT NOT NULL,
        PRIMARY KEY(guild_id,game_key))""")

async def rules_in(db,guild_id,key):
    async with db.execute("SELECT rules_json FROM prime_arcade_rules WHERE guild_id=? AND game_key=?",(guild_id,key)) as cur:
        row=await cur.fetchone()
    if row:
        try:return validate(key,json.loads(row[0]))
        except (ValueError,TypeError):pass
    return defaults(key)

async def save_in(db,guild_id,key,values):
    rules=validate(key,values)
    await db.execute("""INSERT INTO prime_arcade_rules(guild_id,game_key,rules_json) VALUES(?,?,?)
        ON CONFLICT(guild_id,game_key) DO UPDATE SET rules_json=excluded.rules_json""",
        (guild_id,key,json.dumps(rules)))

def setting(game,key,default):
    return (getattr(game,"studio_profile",None) or {}).get("rules",{}).get(key,default)

def snapshot(key,state,rules):
    state={**state,"studio_rules":dict(rules)}
    if state.get("arena_v2"):
        if key in {"dice","rps"}:
            state["hp"]={uid:rules["health"] for uid in state["hp"]}
            state["max_hp"]=rules["health"]
        if key in {"quiz","word"}:
            name="questions" if key=="quiz" else "puzzles"
            state[name]=state[name][:rules["rounds"]]
    return state

def check_action(state,action):
    rules=state.get("studio_rules",{})
    power=action.get("arena_power") or action.get("ability")
    if not power:
        power=next((k for k in ("trap","hint","reroll") if action.get(k)),None)
    if power and rules.get(power) is False:
        raise ValueError("ability_disabled")
