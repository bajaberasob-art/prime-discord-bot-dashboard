"""Per-guild control for games sharing the durable Arcade engine."""
from database import connect
from prime_games.registry import registry
from prime_games.legacy_library import LEGACY_GAMES,catalog_rows
from prime_games.rewards import reward_for


async def ensure_settings_table(db):
    await db.execute("""
        CREATE TABLE IF NOT EXISTS prime_arcade_game_settings (
            guild_id INTEGER NOT NULL, game_key TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY(guild_id,game_key)
        )""")
    from prime_games.game_catalog import ensure_catalog_schema
    await ensure_catalog_schema(db)
    from prime_games.studio import ensure_studio_schema
    await ensure_studio_schema(db)
    from prime_games.ai_policy import ensure_schema as ensure_ai_schema
    await ensure_ai_schema(db)


async def is_enabled(db,guild_id,game_key):
    async with db.execute("SELECT enabled FROM prime_arcade_game_settings WHERE guild_id=? AND game_key=?",(guild_id,game_key)) as cur:
        row=await cur.fetchone()
    return row is None or bool(row[0])


async def game_settings(guild_id):
    from prime_games.game_catalog import catalog
    profiles={(r["family"],r["key"]):r for r in await catalog(guild_id)}
    async with connect() as db:
        async with db.execute("SELECT game_key,enabled FROM prime_arcade_game_settings WHERE guild_id=?",(guild_id,)) as cur:
            overrides={row[0]:bool(row[1]) for row in await cur.fetchall()}
        durable=[{"key":game.key,"name":game.name,"enabled":overrides.get(game.key,True),
             "min_players":game.min_players,"max_players":game.max_players,"reward_coins":await reward_for(db,guild_id,game.key),"runtime":"durable"}
            for game in registry.all()]
    return [{**row,**profiles[("room" if row["runtime"]=="durable" else "live",row["key"])]}
            for row in durable+catalog_rows()]


async def set_game_enabled(guild_id,game_key,enabled):
    key=str(game_key).strip().lower()
    if key.startswith("party:"):
        from prime_games.game_catalog import storage_key
        key=storage_key("party",key.split(":",1)[1])
    elif key not in LEGACY_GAMES:
        key=registry.get(key).key
    if type(enabled) is not bool:
        raise ValueError("invalid_enabled")
    async with connect() as db:
        await db.execute("INSERT INTO prime_arcade_game_settings(guild_id,game_key,enabled) VALUES(?,?,?) ON CONFLICT(guild_id,game_key) DO UPDATE SET enabled=excluded.enabled",(guild_id,key,int(enabled)))
        await db.commit()
