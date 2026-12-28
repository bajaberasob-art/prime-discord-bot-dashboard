"""Server-authoritative pricing, persistent panel identity and purchase journal."""
import json

import aiosqlite
import database

from . import COLORS


class ShopError(ValueError):
    pass


async def initialize():
    async with database.connect() as db:
        await db.executescript("""
        CREATE TABLE IF NOT EXISTS aigon_shops(
            guild INTEGER PRIMARY KEY, revision INTEGER NOT NULL, catalog TEXT NOT NULL,
            channel INTEGER, message INTEGER, editor INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS aigon_roles(
            guild INTEGER, slot TEXT, role INTEGER NOT NULL, PRIMARY KEY(guild,slot), UNIQUE(guild,role));
        CREATE TABLE IF NOT EXISTS aigon_orders(
            id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, buyer INTEGER NOT NULL, product TEXT NOT NULL,
            cost INTEGER NOT NULL CHECK(cost>=0), role INTEGER,
            state TEXT NOT NULL CHECK(state IN ('reserved','sending','complete','refunded')),
            created INTEGER NOT NULL DEFAULT (unixepoch()));
        CREATE UNIQUE INDEX IF NOT EXISTS aigon_pending ON aigon_orders(guild,buyer)
            WHERE state IN ('reserved','sending');
        CREATE INDEX IF NOT EXISTS aigon_guild_history ON aigon_orders(guild,created DESC,id DESC);
        CREATE INDEX IF NOT EXISTS aigon_owned ON aigon_orders(guild,buyer,product,state);
        """)
        await db.commit()


def defaults():
    return {str(n): {"price": 0, "level": 0, "track": "text", "waive": False, "enabled": True}
            for n in range(1, len(COLORS)+1)}


def validate(items):
    if not isinstance(items, dict) or not defaults().keys() <= items.keys() or sum(k.startswith("r") for k in items) > 25:
        raise ShopError("يجب حفظ 90 لونًا مع 25 رتبة كحد أقصى ورتبة شخصية واحدة.")
    for key, rule in items.items():
        if key not in {"personal", *map(str, range(1, 91))}:
            if not key.startswith("r") or key[1:].startswith("0") or not key[1:].isascii() or not key[1:].isdigit() or not 15 <= len(key[1:]) <= 20:
                raise ShopError("معرّف رتبة غير صالح.")
        if (not isinstance(rule, dict) or set(rule) - {"auto"} != {"enabled", "price", "level", "track", "waive"}
                or type(rule.get("auto", False)) is not bool
                or type(rule["enabled"]) is not bool or type(rule["waive"]) is not bool
                or type(rule["price"]) is not int or not 0 <= rule["price"] <= 1_000_000_000
                or type(rule["level"]) is not int or not 0 <= rule["level"] <= 10000
                or rule["track"] not in ("text", "voice", "either")
                or (rule["waive"] and not (rule["level"] and rule["price"]))):
            raise ShopError("راجع السعر والمستوى. الإعفاء يتطلب سعرًا ومستوى أكبر من صفر.")

        if rule.get("auto") and (not key.startswith("r") or not rule["level"]
                                  or (rule["price"] and not rule["waive"])):
            raise ShopError("التسليم التلقائي للرتب المجانية عند بلوغ المستوى فقط.")


async def one(db, sql, args):
    async with db.execute(sql, args) as cur:
        return await cur.fetchone()


async def _shop(db, gid):
    row = await one(db, "SELECT * FROM aigon_shops WHERE guild=?", (gid,))
    if not row:
        return dict(revision=0, items=defaults(), channel="", message="")
    return dict(revision=row["revision"], items=json.loads(row["catalog"]),
                channel=str(row["channel"] or ""), message=str(row["message"] or ""))


async def shop(gid):
    async with database.connect(aiosqlite.Row) as db:
        return await _shop(db, gid)


async def save(gid, editor, revision, items, *, panel=None):
    validate(items)
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        old = await _shop(db, gid)
        if type(revision) is not int or old["revision"] != revision:
            raise ShopError("تغيّرت الإعدادات. أعد تحميل اللوحة.")
        channel, message = panel or (old["channel"] or None, old["message"] or None)
        await db.execute("""INSERT INTO aigon_shops(guild,revision,catalog,channel,message,editor)
            VALUES(?,?,?,?,?,?) ON CONFLICT(guild) DO UPDATE SET revision=excluded.revision,
            catalog=excluded.catalog,channel=excluded.channel,message=excluded.message,editor=excluded.editor""",
            (gid, revision+1, json.dumps(items), channel, message, editor))
        await db.commit()


def price(rule, levels, owned=False):
    if not rule or not rule["enabled"]:
        raise ShopError("هذا المنتج غير متاح حاليًا.")
    if owned:
        return 0
    text, voice = levels
    value, name = {"text": (text, "الكتابي"), "voice": (voice, "الصوتي"),
                   "either": (max(levels), "الكتابي أو الصوتي")}[rule["track"]]
    if value >= rule["level"]:
        return 0 if rule["waive"] else rule["price"]
    if not rule["waive"]:
        raise ShopError(f"يفتح عند المستوى {name} {rule['level']}. مستواك الحالي {value}.")
    return rule["price"]


async def _quote(db, gid, uid, key, revision):
    current = await _shop(db, gid)
    if current["revision"] != revision or not current["message"]:
        raise ShopError("تغيّرت اللوحة. اختر مرة أخرى.")
    record = await one(db, "SELECT text_level,voice_level FROM user_levels WHERE guild_id=? AND user_id=?", (gid,uid))
    levels = tuple(int(v or 0) for v in record) if record else (0,0)
    owned = await one(db, """SELECT 1 FROM aigon_orders WHERE guild=? AND buyer=? AND product=?
                          AND state='complete' LIMIT 1""", (gid,uid,key))
    return price(current["items"].get(key), levels, bool(owned))


async def quote(gid, uid, key, revision):
    async with database.connect(aiosqlite.Row) as db:
        return await _quote(db, gid, uid, key, revision)


async def reserve(oid, gid, uid, key, revision, cost):
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        if await _quote(db, gid, uid, key, revision) != cost:
            raise ShopError("تغيّر السعر أو المستوى. اختر من جديد.")
        cur = await db.execute("""INSERT OR IGNORE INTO aigon_orders(id,guild,buyer,product,cost,state)
                                VALUES(?,?,?,?,?,'reserved')""", (oid,gid,uid,key,cost))
        if not cur.rowcount:
            raise ShopError("الطلب مكرّر أو لديك عملية قيد التحقق.")
        if cost:
            cur = await db.execute("""UPDATE users SET balance=balance-?
                WHERE guild_id=? AND user_id=? AND balance>=?""", (cost,gid,uid,cost))
            if not cur.rowcount:
                raise ShopError("رصيد المحفظة لا يكفي. تحقق من رصيدك عبر /wallet.")
            await db.execute("""INSERT INTO economy_transactions(guild_id,from_user_id,amount,kind)
                              VALUES(?,?,?,'aigon_purchase')""", (gid,uid,cost))
        await db.commit()


async def sending(oid, role, revision):
    async with database.connect() as db:
        cur = await db.execute("""UPDATE aigon_orders SET state='sending',role=? WHERE id=? AND state='reserved'
            AND EXISTS(SELECT 1 FROM aigon_shops s WHERE s.guild=aigon_orders.guild AND s.revision=?)""",
            (role,oid,revision))
        if not cur.rowcount:
            raise ShopError("تغيّر الطلب قبل التسليم.")
        await db.commit()


async def settle(oid, delivered):
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        row = await one(db, "SELECT * FROM aigon_orders WHERE id=? AND state IN ('reserved','sending')", (oid,))
        if not row:
            return
        if delivered and row["state"] != "sending":
            raise ShopError("لم يبدأ التسليم.")
        if not delivered and row["cost"]:
            gid, user, amount = row["guild"], row["buyer"], row["cost"]
            await db.execute("""INSERT INTO users(guild_id,user_id,balance) VALUES(?,?,?)
                ON CONFLICT(user_id,guild_id) DO UPDATE SET balance=balance+excluded.balance""", (gid,user,amount))
            await db.execute("""INSERT INTO economy_transactions(guild_id,to_user_id,amount,kind)
                               VALUES(?,?,?,'aigon_refund')""", (gid,user,amount))
        await db.execute("UPDATE aigon_orders SET state=? WHERE id=?", ("complete" if delivered else "refunded",oid))
        await db.commit()


async def pending():
    async with database.connect(aiosqlite.Row) as db:
        return await db.execute_fetchall("""SELECT * FROM aigon_orders WHERE state IN ('reserved','sending')
                                         AND created < unixepoch()-120 ORDER BY created LIMIT 100""")


async def roles(gid):
    async with database.connect() as db:
        return dict(await db.execute_fetchall("SELECT slot,role FROM aigon_roles WHERE guild=?", (gid,)))


async def bind(gid, slot, rid):
    async with database.connect() as db:
        await db.execute("""INSERT INTO aigon_roles VALUES(?,?,?)
                          ON CONFLICT(guild,slot) DO UPDATE SET role=excluded.role""", (gid,slot,rid))
        await db.commit()


async def inventory(gid, uid):
    async with database.connect() as db:
        return [key for key, in await db.execute_fetchall("""SELECT DISTINCT product FROM aigon_orders
                WHERE guild=? AND buyer=? AND state='complete'""", (gid,uid))]


async def history(guild_id, status):
    """Latest 50 orders in a single guild, including in-flight reservations."""
    conditions = {
        "all": "",
        "pending": " AND state IN ('reserved','sending')",
        "complete": " AND state='complete'",
        "refunded": " AND state='refunded'",
    }
    if status not in conditions:
        raise ShopError("حالة الطلب غير صالحة.")
    async with database.connect(aiosqlite.Row) as db:
        rows = await db.execute_fetchall(
            "SELECT id,buyer,product,cost,role,state,created FROM aigon_orders WHERE guild=?"
            + conditions[status] + " ORDER BY created DESC,id DESC LIMIT 50", (guild_id,),
        )
    return [
        dict(row, id=str(row["id"]), buyer=str(row["buyer"]), role=str(row["role"] or ""))
        for row in rows
    ]
