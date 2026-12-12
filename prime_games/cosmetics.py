"""Arcade cosmetics use the existing PRIME wallet, never a second balance."""
from database import connect

CATALOG={
    "neon":{"name":"NEON LEGEND","price":80,"color":0x31D6FF},
    "royal":{"name":"ROYAL CHAMPION","price":150,"color":0xF1BE55},
    "phantom":{"name":"PHANTOM ACE","price":250,"color":0xB58BFF},
}


async def ensure_cosmetics_schema(db):
    await db.execute("""
    CREATE TABLE IF NOT EXISTS prime_arcade_cosmetics (
      guild_id INTEGER NOT NULL,user_id INTEGER NOT NULL,sku TEXT NOT NULL,
      bought_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(guild_id,user_id,sku)
    )""")
    await db.execute("""
    CREATE TABLE IF NOT EXISTS prime_arcade_equipped (
      guild_id INTEGER NOT NULL,user_id INTEGER NOT NULL,sku TEXT NOT NULL,
      PRIMARY KEY(guild_id,user_id)
    )""")
    await db.execute("""
    CREATE TABLE IF NOT EXISTS prime_arcade_cosmetic_settings (
      guild_id INTEGER NOT NULL,sku TEXT NOT NULL,price INTEGER NOT NULL,enabled INTEGER NOT NULL,
      PRIMARY KEY(guild_id,sku)
    )""")


async def _catalog(db,guild_id):
    async with db.execute("SELECT sku,price,enabled FROM prime_arcade_cosmetic_settings WHERE guild_id=?",(guild_id,)) as cur:
        overrides={row[0]:(row[1],bool(row[2])) for row in await cur.fetchall()}
    return [{"sku":sku,**item,"price":overrides.get(sku,(item["price"],True))[0],"enabled":overrides.get(sku,(item["price"],True))[1]} for sku,item in CATALOG.items()]


async def shop_catalog(guild_id):
    async with connect() as db:
        return await _catalog(db,guild_id)


async def set_cosmetic(guild_id,sku,price,enabled):
    if sku not in CATALOG or type(price) is not int or not 0<=price<=10000 or type(enabled) is not bool:
        raise ValueError("invalid_cosmetic")
    async with connect() as db:
        await db.execute("INSERT INTO prime_arcade_cosmetic_settings(guild_id,sku,price,enabled) VALUES(?,?,?,?) ON CONFLICT(guild_id,sku) DO UPDATE SET price=excluded.price,enabled=excluded.enabled",(guild_id,sku,price,int(enabled)))
        await db.commit()


async def owned_cosmetics(guild_id,user_id):
    async with connect() as db:
        async with db.execute("SELECT sku FROM prime_arcade_cosmetics WHERE guild_id=? AND user_id=?",(guild_id,user_id)) as cur:
            return {row[0] for row in await cur.fetchall()}


async def equipped_cosmetic(guild_id,user_id):
    async with connect() as db:
        async with db.execute("SELECT sku FROM prime_arcade_equipped WHERE guild_id=? AND user_id=?",(guild_id,user_id)) as cur:
            row=await cur.fetchone()
    return CATALOG.get(row[0]) if row else None


async def buy_cosmetic(guild_id,user_id,sku,expected_price):
    if sku not in CATALOG or type(expected_price) is not int:
        raise ValueError("invalid_cosmetic")
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT 1 FROM prime_arcade_cosmetics WHERE guild_id=? AND user_id=? AND sku=?",(guild_id,user_id,sku)) as cur:
            if await cur.fetchone():
                raise ValueError("already_owned")
        item=next(x for x in await _catalog(db,guild_id) if x["sku"]==sku)
        if not item["enabled"]:
            raise ValueError("unavailable")
        price=item["price"]
        if price!=expected_price:
            raise ValueError("price_changed")
        await db.execute("INSERT OR IGNORE INTO users(user_id,guild_id) VALUES(?,?)",(user_id,guild_id))
        cur=await db.execute("UPDATE users SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",(price,guild_id,user_id,price))
        if cur.rowcount!=1:
            raise ValueError("insufficient_funds")
        await db.execute("INSERT INTO prime_arcade_cosmetics(guild_id,user_id,sku) VALUES(?,?,?)",(guild_id,user_id,sku))
        if price:
            await db.execute("INSERT INTO economy_transactions(guild_id,from_user_id,to_user_id,amount,kind) VALUES(?,?,NULL,?,'arcade_cosmetic')",(guild_id,user_id,price))
        await db.commit()
        return price


async def equip_cosmetic(guild_id,user_id,sku):
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        if sku is None:
            await db.execute("DELETE FROM prime_arcade_equipped WHERE guild_id=? AND user_id=?",(guild_id,user_id))
        else:
            if sku not in CATALOG:
                raise ValueError("invalid_cosmetic")
            async with db.execute("SELECT 1 FROM prime_arcade_cosmetics WHERE guild_id=? AND user_id=? AND sku=?",(guild_id,user_id,sku)) as cur:
                if not await cur.fetchone():
                    raise ValueError("not_owned")
            await db.execute("INSERT INTO prime_arcade_equipped(guild_id,user_id,sku) VALUES(?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET sku=excluded.sku",(guild_id,user_id,sku))
        await db.commit()
