"""Server-authoritative pricing, persistent panel identity and purchase journal."""
import json
import re

import aiosqlite
import database

from . import COLORS


class ShopError(ValueError):
    pass


async def initialize():
    from .treasury import SCHEMA as TREASURY_SCHEMA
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
        CREATE TABLE IF NOT EXISTS aigon_leases(
            guild INTEGER NOT NULL, buyer INTEGER NOT NULL, role INTEGER NOT NULL, expires INTEGER NOT NULL,
            PRIMARY KEY(guild,buyer,role));
        CREATE INDEX IF NOT EXISTS aigon_lease_expiry ON aigon_leases(expires);
        CREATE UNIQUE INDEX IF NOT EXISTS aigon_pending ON aigon_orders(guild,buyer)
            WHERE state IN ('reserved','sending');
        CREATE INDEX IF NOT EXISTS aigon_guild_history ON aigon_orders(guild,created DESC,id DESC);
        CREATE INDEX IF NOT EXISTS aigon_owned ON aigon_orders(guild,buyer,product,state);
        """)
        await db.executescript(TREASURY_SCHEMA)
        columns = await db.execute_fetchall("PRAGMA table_info(aigon_orders)")
        if "days" not in {column[1] for column in columns}:
            await db.execute("ALTER TABLE aigon_orders ADD COLUMN days INTEGER NOT NULL DEFAULT 0")
        if "payer" not in {column[1] for column in columns}:
            await db.execute("ALTER TABLE aigon_orders ADD COLUMN payer INTEGER")
        await db.commit()


def color_code(key, rule=None):
    number = int(key)
    if 1 <= number <= len(COLORS):
        return COLORS[number-1]
    if rule and rule.get("hex"):
        return rule["hex"]
    raise ShopError("رقم اللون غير متاح في هذا السيرفر.")


def eligible(rule, role_ids):
    return not rule.get("requires_role") or rule["requires_role"] in role_ids


def defaults():
    return {str(n): {"price": 0, "level": 0, "track": "text", "waive": False, "enabled": True}
            for n in range(1, len(COLORS)+1)}


def validate(items):
    if not isinstance(items, dict) or not defaults().keys() <= items.keys() or sum(k.startswith("r") for k in items) > 25:
        raise ShopError("يجب حفظ 90 لونًا مع 25 رتبة كحد أقصى ورتبة شخصية واحدة.")
    custom_count = 0
    for key, rule in items.items():
        custom = bool(re.fullmatch(r"[1-9][0-9]{2}|9[1-9]", key))
        custom_count += custom
        if not custom and key not in {"personal", *map(str, range(1, 91))}:
            if not key.startswith("r") or key[1:].startswith("0") or not key[1:].isascii() or not key[1:].isdigit() or not 15 <= len(key[1:]) <= 20:
                raise ShopError("معرّف رتبة غير صالح.")
        if (not isinstance(rule, dict) or set(rule) - {"auto", "hex", "secondary_hex", "requires_role", "days"} != {"enabled", "price", "level", "track", "waive"}
                or type(rule.get("auto", False)) is not bool
                or type(rule["enabled"]) is not bool or type(rule["waive"]) is not bool
                or type(rule["price"]) is not int or not 0 <= rule["price"] <= 1_000_000_000
                or type(rule["level"]) is not int or not 0 <= rule["level"] <= 10000
                or rule["track"] not in ("text", "voice", "either")
                or (rule["waive"] and not (rule["level"] and rule["price"]))):
            raise ShopError("راجع السعر والمستوى. الإعفاء يتطلب سعرًا ومستوى أكبر من صفر.")

        if custom != ("hex" in rule) or (custom and not (
                isinstance(rule["hex"], str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", rule["hex"]))):
            raise ShopError("اللون الإضافي يحتاج رمز HEX ورقمًا من 91 إلى 999.")
        secondary = rule.get("secondary_hex")
        if "secondary_hex" in rule and (not custom or not isinstance(secondary, str)
                or not re.fullmatch(r"#[0-9A-Fa-f]{6}", secondary)
                or secondary.casefold() == rule["hex"].casefold()):
            raise ShopError("اختر درجتين مختلفتين للتدرّج.")
        required_role = rule.get("requires_role", "")
        if not isinstance(required_role, str) or (required_role and not (
                key.isdecimal() and re.fullmatch(r"[1-9][0-9]{14,19}", required_role))):
            raise ShopError("حدد رتبة دخول صالحة للون.")
        days = rule.get("days", 0)
        if type(days) is not int or not 0 <= days <= 365 or (days and (not key.startswith("r") or rule.get("auto"))):
            raise ShopError("مدة الرتبة من صفر إلى 365 يومًا. المنح التلقائي خاص بالرتب الدائمة.")

        if rule.get("auto") and (not key.startswith("r") or not rule["level"]
                                  or (rule["price"] and not rule["waive"])):
            raise ShopError("التسليم التلقائي للرتب المجانية عند بلوغ المستوى فقط.")
    if custom_count > 40:
        raise ShopError("الحد 40 لونًا إضافيًا لكل سيرفر.")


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
        for key, rule in old["items"].items():
            if "hex" in rule and any(items.get(key, {}).get(field) != rule.get(field)
                                     for field in ("hex", "secondary_hex")):
                raise ShopError("رقم اللون المخصص ثابت بعد حفظه. عطّله وأضف رقمًا جديدًا.")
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


async def _offer(db, gid, uid, key, revision, role_ids):
    current = await _shop(db, gid)
    if current["revision"] != revision or not current["message"]:
        raise ShopError("تغيّرت اللوحة. اختر مرة أخرى.")
    rule = current["items"].get(key)
    if not rule or not rule["enabled"] or not eligible(rule, role_ids):
        raise ShopError("هذا المنتج غير متاح لك.")
    record = await one(db, "SELECT text_level,voice_level FROM user_levels WHERE guild_id=? AND user_id=?", (gid,uid))
    levels = tuple(int(v or 0) for v in record) if record else (0,0)
    owned = await one(db, """SELECT 1 FROM aigon_orders WHERE guild=? AND buyer=? AND product=?
                          AND state='complete' AND days=0 LIMIT 1""", (gid,uid,key))
    days = rule.get("days", 0)
    if key.startswith("r"):
        existing = await one(db, "SELECT 1 FROM aigon_leases WHERE guild=? AND buyer=? AND role=?",
                             (gid, uid, int(key[1:])))
        if existing and not days:
            raise ShopError("تنتهي المدة الحالية أولًا قبل اقتناء هذه الرتبة بشكل دائم.")
    return price(rule, levels, bool(owned)), 0 if owned else days


async def quote(gid, uid, key, revision, role_ids=()):
    async with database.connect(aiosqlite.Row) as db:
        cost, _ = await _offer(db, gid, uid, key, revision, role_ids)
        return cost


async def reserve(oid, gid, uid, key, revision, cost, role_ids=(), *, payer=None):
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        current_price, days = await _offer(db, gid, uid, key, revision, role_ids)
        if current_price != cost:
            raise ShopError("تغيّر السعر أو المستوى. اختر من جديد.")
        if payer is not None and not days:
            already_owned = await one(db, """SELECT 1 FROM aigon_orders WHERE guild=? AND buyer=? AND product=?
                                           AND state='complete' AND days=0""", (gid,uid,key))
            if already_owned:
                raise ShopError("العضو يملك هذا المنتج سابقًا.")
        cur = await db.execute("""INSERT OR IGNORE INTO aigon_orders(id,guild,buyer,product,cost,state,days,payer)
                                VALUES(?,?,?,?,?,'reserved',?,?)""", (oid,gid,uid,key,cost,days,payer))
        if not cur.rowcount:
            raise ShopError("الطلب مكرّر أو لديك عملية قيد التحقق.")
        if cost:
            cur = await db.execute("""UPDATE users SET balance=balance-?
                WHERE guild_id=? AND user_id=? AND balance>=?""", (cost,gid,payer or uid,cost))
            if not cur.rowcount:
                raise ShopError("رصيد المحفظة لا يكفي. تحقق من رصيدك عبر /wallet.")
            await db.execute("""INSERT INTO economy_transactions(guild_id,from_user_id,amount,kind)
                              VALUES(?,?,?,'aigon_purchase')""", (gid,payer or uid,cost))
        if payer is not None and key.isdecimal():
            # A gifted color enters inventory. Only the recipient can activate it.
            await db.execute("UPDATE aigon_orders SET state='complete' WHERE id=?", (oid,))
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
            gid, user, amount = row["guild"], row["payer"] or row["buyer"], row["cost"]
            await db.execute("""INSERT INTO users(guild_id,user_id,balance) VALUES(?,?,?)
                ON CONFLICT(user_id,guild_id) DO UPDATE SET balance=balance+excluded.balance""", (gid,user,amount))
            await db.execute("""INSERT INTO economy_transactions(guild_id,to_user_id,amount,kind)
                               VALUES(?,?,?,'aigon_refund')""", (gid,user,amount))
        expires = None
        if delivered and row["days"]:
            cursor = await db.execute("""
                INSERT INTO aigon_leases(guild,buyer,role,expires) VALUES(?,?,?,unixepoch()+?)
                ON CONFLICT(guild,buyer,role) DO UPDATE SET expires=max(expires,unixepoch())+?
                RETURNING expires
                """, (row["guild"], row["buyer"], row["role"], row["days"]*86400, row["days"]*86400))
            async with cursor:
                expires = (await cursor.fetchone())[0]
        await db.execute("UPDATE aigon_orders SET state=? WHERE id=?", ("complete" if delivered else "refunded",oid))
        await db.commit()
        return expires


async def lease(guild_id, member_id, role_id):
    async with database.connect() as db:
        row = await one(db, "SELECT expires FROM aigon_leases WHERE guild=? AND buyer=? AND role=?",
                        (guild_id, member_id, role_id))
        return row[0] if row else None


async def member_leases(guild_id, member_id):
    async with database.connect() as db:
        return await db.execute_fetchall("SELECT role,expires FROM aigon_leases WHERE guild=? AND buyer=? ORDER BY expires",
                                         (guild_id, member_id))


async def due_leases():
    async with database.connect(aiosqlite.Row) as db:
        return await db.execute_fetchall("""
            SELECT l.* FROM aigon_leases l WHERE l.expires<=unixepoch()
            AND NOT EXISTS (SELECT 1 FROM aigon_orders o WHERE o.guild=l.guild AND o.buyer=l.buyer
                            AND o.state IN ('reserved','sending')) ORDER BY l.expires LIMIT 100
            """)


async def finish_lease(row):
    async with database.connect() as db:
        await db.execute("DELETE FROM aigon_leases WHERE guild=? AND buyer=? AND role=? AND expires=?",
                         (row["guild"],row["buyer"],row["role"],row["expires"]))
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
                WHERE guild=? AND buyer=? AND state='complete' AND days=0""", (gid,uid))]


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
            "SELECT id,buyer,payer,product,cost,role,state,created,days FROM aigon_orders WHERE guild=?"
            + conditions[status] + " ORDER BY created DESC,id DESC LIMIT 50", (guild_id,),
        )
    return [
        dict(row, id=str(row["id"]), buyer=str(row["buyer"]), payer=str(row["payer"] or ""), role=str(row["role"] or ""))
        for row in rows
    ]
