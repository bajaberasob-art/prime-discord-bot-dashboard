"""Guild-level opt-in AI limits. Match settings are copied at launch."""
from database import connect
from prime_games.computer_seats import LEVELS,seat,is_ai
from prime_games.legacy_library import LEGACY_GAMES
from prime_games.registry import registry
from prime_games.party_data import GAMES

def max_bots(family,key):
    if not isinstance(family,str) or not isinstance(key,str):raise ValueError("invalid_game")
    if family=="live" and key in LEGACY_GAMES:return LEGACY_GAMES[key][3]-1
    if family=="room":return registry.get(key).max_players-1
    if family=="party" and key in GAMES:return 7
    raise ValueError("invalid_game")

async def ensure_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_ai_policy(
        guild_id INTEGER NOT NULL,family TEXT NOT NULL,game_key TEXT NOT NULL,
        enabled INTEGER NOT NULL,max_bots INTEGER NOT NULL,default_bots INTEGER NOT NULL,level TEXT NOT NULL,
        PRIMARY KEY(guild_id,family,game_key))""")

async def policy_in(db,guild_id,family,key):
    limit=max_bots(family,key)
    async with db.execute("SELECT enabled,max_bots,default_bots,level FROM prime_arcade_ai_policy WHERE guild_id=? AND family=? AND game_key=?",(guild_id,family,key)) as cur:row=await cur.fetchone()
    return {"enabled":bool(row[0]),"max_bots":row[1],"default_bots":row[2],"level":row[3]} if row else {"enabled":True,"max_bots":limit,"default_bots":0,"level":"mixed"}

async def policy(guild_id,family,key):
    async with connect() as db:return await policy_in(db,guild_id,family,key)

async def all_policies(guild_id):
    result=[]
    async with connect() as db:
        for family,keys in (("live",LEGACY_GAMES),("room",[g.key for g in registry.all()]),("party",GAMES)):
            for key in keys:
                result.append({"family":family,"key":key,"capacity":max_bots(family,key),**await policy_in(db,guild_id,family,key)})
    return result

async def save(guild_id,family,key,body):
    limit=max_bots(family,key)
    enabled=body.get("enabled");maximum=body.get("max_bots");default=body.get("default_bots");level=body.get("level")
    if type(enabled) is not bool or type(maximum) is not int or type(default) is not int or not 0<=default<=maximum<=limit or level not in LEVELS:raise ValueError("invalid_ai_policy")
    async with connect() as db:
        await db.execute("""INSERT INTO prime_arcade_ai_policy VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(guild_id,family,game_key) DO UPDATE SET enabled=excluded.enabled,max_bots=excluded.max_bots,default_bots=excluded.default_bots,level=excluded.level""",(guild_id,family,key,int(enabled),maximum,default,level))
        await db.commit()
    return await policy(guild_id,family,key)

def configure_lobby(lobby,settings):
    """Host-only adjustments; never alter real members or exceed capacity."""
    import discord
    if not settings["enabled"]:return
    lobby.ai_policy=dict(settings)
    lobby.ai_level=settings["level"]
    def resize(n):
        humans={uid:m for uid,m in lobby.players.items() if not is_ai(m)}
        count=max(0,min(n,settings["max_bots"],lobby.max_players-len(humans)))
        lobby.players={**humans,**{m.id:m for m in (seat(i,lobby.ai_level) for i in range(1,count+1))}}
    resize(settings["default_bots"])
    for delta,title in ((1,"+ AI"),(-1,"− AI"),(99,"ملء المقاعد"),(-99,"إزالة AI")):
        b=discord.ui.Button(label=title,style=discord.ButtonStyle.secondary,row=3)
        async def adjust(i,d=delta):
            if i.user.id!=lobby.host.id:return await i.response.send_message("للمضيف فقط.",ephemeral=True)
            await i.response.defer()
            async with lobby._state_lock:
                if lobby.closed:return
                resize(sum(is_ai(m) for m in lobby.players.values())+d)
                lobby._set_button_labels()
            await lobby._refresh_message()
        b.callback=adjust;lobby.add_item(b)
    sel=discord.ui.Select(row=4,placeholder="صعوبة الكمبيوتر",options=[discord.SelectOption(label=label,value=k,default=k==lobby.ai_level) for k,label in (("easy","سهل"),("medium","متوسط"),("hard","صعب"),("mixed","مختلط"))])
    async def level(i):
        if i.user.id!=lobby.host.id:return await i.response.send_message("للمضيف فقط.",ephemeral=True)
        await i.response.defer()
        async with lobby._state_lock:
            if lobby.closed:return
            lobby.ai_level=sel.values[0]
            resize(sum(is_ai(m) for m in lobby.players.values()))
        await lobby._refresh_message()
    sel.callback=level;lobby.add_item(sel)
    lobby._set_button_labels()
