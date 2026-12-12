"""Per-guild presentation and shortcut overrides, isolated by engine family."""
import json
import unicodedata
from database import connect
from prime_games.shortcuts import GROUPS,normalize_alias,resolve_shortcut
from prime_games.registry import registry
from prime_games.legacy_library import LEGACY_GAMES
from prime_games.party_data import GAMES

FAMILIES=("live","room","party")
LABELS={"live":"الألعاب الجماعية","room":"غرف المنافسات","party":"ألعاب الروم"}


def storage_key(family,key):
    if not isinstance(family,str) or not isinstance(key,str) or family not in FAMILIES or key not in GROUPS[family]:
        raise ValueError("invalid_game")
    # Keep existing durable and realtime enabled flags; party keys can overlap.
    return "party:"+key if family=="party" else key


def default_name(family,key):
    return LEGACY_GAMES[key][0] if family=="live" else registry.get(key).name if family=="room" else GAMES[key]


async def ensure_catalog_schema(db):
    await db.execute("""CREATE TABLE IF NOT EXISTS prime_arcade_catalog(
        guild_id INTEGER NOT NULL,family TEXT NOT NULL,game_key TEXT NOT NULL,
        display_name TEXT NOT NULL,aliases_json TEXT NOT NULL,
        PRIMARY KEY(guild_id,family,game_key))""")


async def catalog_in(db,guild_id):
    async with db.execute("SELECT family,game_key,display_name,aliases_json FROM prime_arcade_catalog WHERE guild_id=?",(guild_id,)) as cur:
        overrides={(r[0],r[1]):(r[2],json.loads(r[3])) for r in await cur.fetchall()}
    async with db.execute("SELECT game_key,enabled FROM prime_arcade_game_settings WHERE guild_id=?",(guild_id,)) as cur:
        enabled={r[0]:bool(r[1]) for r in await cur.fetchall()}
    rows=[]
    for family in FAMILIES:
        for key,aliases in GROUPS[family].items():
            name=default_name(family,key)
            custom,shortcuts=overrides.get((family,key),(name,list(aliases)))
            rows.append({"family":family,"key":key,"name":custom,"default_name":name,
                         "aliases":shortcuts,"default_aliases":list(aliases),
                         "enabled":enabled.get(storage_key(family,key),True)})
    return rows


async def catalog(guild_id):
    async with connect() as db:
        return await catalog_in(db,guild_id)


async def game_entry(guild_id,family,key):
    storage_key(family,key)
    async with connect() as db:
        from prime_games.arcade_settings import is_enabled
        enabled=await is_enabled(db,guild_id,storage_key(family,key))
        async with db.execute("SELECT display_name,aliases_json FROM prime_arcade_catalog WHERE guild_id=? AND family=? AND game_key=?",(guild_id,family,key)) as cur:
            row=await cur.fetchone()
    return {"name":row[0] if row else default_name(family,key),
            "aliases":json.loads(row[1]) if row else list(GROUPS[family][key]),"enabled":enabled}


def clean_aliases(values):
    if not isinstance(values,list) or len(values)>8:
        raise ValueError("invalid_aliases")
    result=[];seen=set()
    for raw in values:
        if not isinstance(raw,str):raise ValueError("invalid_aliases")
        value=raw.strip().removeprefix(".")
        norm=normalize_alias(value)
        if not 1<=len(value)<=32 or not norm or not all(c.isalnum() or c in "_-" for c in norm):
            raise ValueError("invalid_aliases")
        if norm not in seen:result.append(value);seen.add(norm)
    return result


async def save_entry(guild_id,family,key,name,aliases,enabled,*,reserved=()):
    stored=storage_key(family,key)
    if not isinstance(name,str) or not 1<=len(name.strip())<=64 or any(unicodedata.category(c).startswith("C") for c in name):
        raise ValueError("invalid_name")
    if type(enabled) is not bool:raise ValueError("invalid_enabled")
    aliases=clean_aliases(aliases)
    wanted={normalize_alias(x) for x in aliases}
    protected={normalize_alias(x) for values in GROUPS["utility"].values() for x in values}
    protected.update(normalize_alias(x) for x in reserved)
    if wanted & protected:raise ValueError("reserved_alias")
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        for row in await catalog_in(db,guild_id):
            if (row["family"],row["key"])!=(family,key) and wanted & {normalize_alias(x) for x in row["aliases"]}:
                raise ValueError("alias_conflict")
        await db.execute("""INSERT INTO prime_arcade_catalog(guild_id,family,game_key,display_name,aliases_json)
            VALUES(?,?,?,?,?) ON CONFLICT(guild_id,family,game_key) DO UPDATE SET display_name=excluded.display_name,aliases_json=excluded.aliases_json""",
            (guild_id,family,key,name.strip(),json.dumps(aliases,ensure_ascii=False)))
        await db.execute("""INSERT INTO prime_arcade_game_settings(guild_id,game_key,enabled)
            VALUES(?,?,?) ON CONFLICT(guild_id,game_key) DO UPDATE SET enabled=excluded.enabled""",
            (guild_id,stored,int(enabled)))
        await db.commit()


async def resolve_guild_shortcut(guild_id,content):
    if not isinstance(content,str) or len(content)>100:return None
    value=content.strip()
    if not value.startswith(".") or len(value)<2 or any(c.isspace() for c in value[1:]):return None
    default=resolve_shortcut(value)
    if default and default[0]=="utility":return default
    norm=normalize_alias(value[1:])
    for row in await catalog(guild_id):
        if norm in {normalize_alias(a) for a in row["aliases"]}:
            return row["family"],row["key"]
    return None


async def guild_shortcut_sections(guild_id):
    rows=await catalog(guild_id)
    for family in FAMILIES:
        lines=[]
        for row in rows:
            if row["family"]!=family or not row["enabled"] or not row["aliases"]:continue
            commands=" · ".join(f"`.{a}`" for a in row["aliases"][:2])
            lines.append(commands+" — "+row["name"])
        # Discord field length limit. Break at complete lines.
        chunk=""
        for line in lines:
            if len(chunk)+len(line)+1>1000:
                yield LABELS[family],chunk
                chunk=""
            chunk=(chunk+"\n"+line).strip()
        if chunk:yield LABELS[family],chunk
    yield "التحكم","`.ألعاب` · `.games` — القائمة\n`.ايقاف_اللعبة` — إيقاف فعالية الروم"
