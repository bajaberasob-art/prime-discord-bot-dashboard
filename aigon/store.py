"""Server-authoritative pricing, persistent panel identity and purchase journal."""
import json
import logging
import re
import time
import secrets

import aiosqlite
import database

from . import COLORS

log = logging.getLogger(__name__)


class ShopError(ValueError):
    pass


async def initialize():
    from .treasury import SCHEMA as TREASURY_SCHEMA
    async with database.connect(aiosqlite.Row) as db:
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
        CREATE TABLE IF NOT EXISTS aigon_preferences(
            guild INTEGER NOT NULL, buyer INTEGER NOT NULL, product TEXT NOT NULL, kind TEXT NOT NULL
            CHECK(kind IN ('favorite','wishlist')), PRIMARY KEY(guild,buyer,product,kind));
        CREATE TABLE IF NOT EXISTS aigon_audit(
            guild INTEGER NOT NULL, editor INTEGER NOT NULL, revision INTEGER NOT NULL,
            action TEXT NOT NULL, created INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(guild,revision));
        CREATE INDEX IF NOT EXISTS aigon_owned ON aigon_orders(guild,buyer,product,state);
        """)
        await db.executescript(TREASURY_SCHEMA)
        columns = await db.execute_fetchall("PRAGMA table_info(aigon_orders)")
        if "days" not in {column[1] for column in columns}:
            await db.execute("ALTER TABLE aigon_orders ADD COLUMN days INTEGER NOT NULL DEFAULT 0")
        if "payer" not in {column[1] for column in columns}:
            await db.execute("ALTER TABLE aigon_orders ADD COLUMN payer INTEGER")
        # Store the exact latest catalog and panel identity in the existing
        # private audit journal, not in Discord or a free/default catalog.
        shop_columns = {row[1] for row in await db.execute_fetchall("PRAGMA table_info(aigon_shops)")}
        if "color_anchor" not in shop_columns:
            await db.execute("ALTER TABLE aigon_shops ADD COLUMN color_anchor INTEGER")
        if "color_ceiling" not in shop_columns:
            await db.execute("ALTER TABLE aigon_shops ADD COLUMN color_ceiling INTEGER")
        audit_columns = {row[1] for row in await db.execute_fetchall("PRAGMA table_info(aigon_audit)")}
        for name, kind in (("catalog", "TEXT"), ("channel", "INTEGER"), ("message", "INTEGER"), ("color_anchor", "INTEGER"), ("color_ceiling", "INTEGER")):
            if name not in audit_columns:
                await db.execute(f"ALTER TABLE aigon_audit ADD COLUMN {name} {kind}")
        await db.execute("""INSERT OR IGNORE INTO aigon_audit
            (guild,editor,revision,action,catalog,channel,message,color_anchor,color_ceiling)
            SELECT guild,editor,revision,'save',catalog,channel,message,color_anchor,color_ceiling
            FROM aigon_shops WHERE revision > 0""")
        # Backfill existing installations, but never replace a recorded checkpoint.
        await db.execute("""UPDATE aigon_audit AS a SET (catalog,channel,message,color_anchor,color_ceiling) =
            (SELECT s.catalog,s.channel,s.message,s.color_anchor,s.color_ceiling FROM aigon_shops s
             WHERE s.guild=a.guild AND s.revision=a.revision)
            WHERE a.catalog IS NULL AND EXISTS (SELECT 1 FROM aigon_shops s
             WHERE s.guild=a.guild AND s.revision=a.revision AND s.revision > 0)""")
        missing = await db.execute_fetchall("""SELECT DISTINCT a.guild FROM aigon_audit a
            WHERE a.catalog IS NOT NULL AND NOT EXISTS
            (SELECT 1 FROM aigon_shops s WHERE s.guild=a.guild)""")
        for row in missing:
            await _restore_missing_shop(db, row[0])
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
        if (not isinstance(rule, dict) or set(rule) - {"auto", "hex", "secondary_hex", "requires_role", "days", "name", "rarity", "stock", "sale_price", "sale_until", "coupon", "coupon_percent", "bundle", "bundle_percent", "loyalty_after", "loyalty_percent"} != {"enabled", "price", "level", "track", "waive"}
                or type(rule.get("auto", False)) is not bool
                or type(rule["enabled"]) is not bool or type(rule["waive"]) is not bool
                or type(rule["price"]) is not int or not 0 <= rule["price"] <= 1_000_000_000
                or type(rule["level"]) is not int or not 0 <= rule["level"] <= 10000
                or rule["track"] not in ("text", "voice", "either")
                or (rule["waive"] and not (rule["level"] and rule["price"]))):
            raise ShopError("راجع السعر والمستوى. الإعفاء يتطلب سعرًا ومستوى أكبر من صفر.")

        name = rule.get("name", "")
        if not isinstance(name, str) or len(name) > 60 or any(ord(c) < 32 for c in name):
            raise ShopError("اسم المنتج لا يتجاوز 60 حرفًا.")
        if rule.get("rarity", "common") not in ("common", "rare", "legendary"):
            raise ShopError("تصنيف المنتج غير صالح.")
        stock = rule.get("stock", 0)
        if type(stock) is not int or not 0 <= stock <= 1000000:
            raise ShopError("المخزون من صفر (غير محدود) إلى مليون.")
        sale, until = rule.get("sale_price", 0), rule.get("sale_until", 0)
        if (type(sale) is not int or not 0 <= sale <= rule["price"] or
                type(until) is not int or not 0 <= until <= 4102444800):
            raise ShopError("راجع سعر العرض وتاريخ انتهائه.")
        coupon, percent = rule.get("coupon", ""), rule.get("coupon_percent", 0)
        if (not isinstance(coupon, str) or not re.fullmatch(r"[A-Za-z0-9_-]{0,32}", coupon)
                or type(percent) is not int or not 0 <= percent <= 100):
            raise ShopError("الكوبون حروف وأرقام إنجليزية، والخصم من صفر إلى 100.")
        bundle, bundle_percent = rule.get("bundle", ""), rule.get("bundle_percent",0)
        if (not isinstance(bundle,str) or len(bundle)>40 or any(ord(c)<32 for c in bundle)
                or type(bundle_percent) is not int or not 0<=bundle_percent<=100
                or (bundle and not key.isdecimal())):
            raise ShopError("الباقات للألوان فقط، والاسم حتى 40 حرفًا والخصم حتى 100%.")
        loyalty_after, loyalty_percent = rule.get("loyalty_after",0), rule.get("loyalty_percent",0)
        if (type(loyalty_after) is not int or not 0<=loyalty_after<=10000
                or type(loyalty_percent) is not int or not 0<=loyalty_percent<=100):
            raise ShopError("راجع عدد مشتريات الولاء ونسبة الخصم.")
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
        return dict(revision=0, items=defaults(), channel="", message="", color_anchor="", color_ceiling="")
    return dict(revision=row["revision"], items=json.loads(row["catalog"]),
                channel=str(row["channel"] or ""), message=str(row["message"] or ""),
                color_anchor=str(row["color_anchor"] or ""), color_ceiling=str(row["color_ceiling"] or ""))


def validate_color_anchor(value):
    if value == "":
        return None
    if (not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{14,18}", value)
            or int(value) > 2**63-1):
        raise ShopError("معرّف رتبة أولوية الألوان غير صالح.")
    return int(value)


async def _latest_audit(db, gid):
    return await one(db, """SELECT * FROM aigon_audit WHERE guild=?
                           ORDER BY revision DESC LIMIT 1""", (gid,))


async def _restore_missing_shop(db, gid):
    """Only restore the exact latest checkpoint; never revive an older panel."""
    if await one(db, "SELECT 1 FROM aigon_shops WHERE guild=?", (gid,)):
        return False
    row = await _latest_audit(db, gid)
    if not row or not row["catalog"] or row["revision"] <= 0:
        return False
    try:
        validate(json.loads(row["catalog"]))
        channel, message = row["channel"], row["message"]
        if row["color_anchor"] is not None:
            validate_color_anchor(str(row["color_anchor"]))
        if row["color_ceiling"] is not None:
            validate_color_anchor(str(row["color_ceiling"]))
        if bool(channel) != bool(message) or (row["action"] == "stop" and message):
            raise ValueError("inconsistent checkpoint panel")
        if any(v is not None and (type(v) is not int or v <= 0) for v in (channel, message)):
            raise ValueError("invalid checkpoint snowflake")
    except (ValueError, TypeError, KeyError, AttributeError):
        log.warning("AIGON invalid catalog checkpoint guild=%s revision=%s", gid, row["revision"])
        return False
    await db.execute("""INSERT INTO aigon_shops(guild,revision,catalog,channel,message,editor,color_anchor,color_ceiling)
        VALUES(?,?,?,?,?,?,?,?)""", (gid, row["revision"], row["catalog"], channel, message, row["editor"], row["color_anchor"], row["color_ceiling"]))
    log.info("AIGON recovered exact catalog checkpoint guild=%s revision=%s", gid, row["revision"])
    return True


async def shop(gid):
    async with database.connect(aiosqlite.Row) as db:
        current = await _shop(db, gid)
        if current["revision"]:
            return current
        row = await _latest_audit(db, gid)
        if row and row["catalog"]:
            # Recheck under a writer lock; concurrent clicks cannot recreate twice.
            await db.execute("BEGIN IMMEDIATE")
            await _restore_missing_shop(db, gid)
            await db.commit()
            return await _shop(db, gid)
        return current


async def published_guilds():
    async with database.connect() as db:
        rows = await db.execute_fetchall("SELECT guild FROM aigon_shops WHERE channel > 0 AND message > 0")
    return [row[0] for row in rows]


async def save(gid, editor, revision, items, *, panel=None, color_anchor=None, color_ceiling=None):
    validate(items)
    if color_anchor is not None:
        validate_color_anchor(color_anchor)
    if color_ceiling is not None:
        validate_color_anchor(color_ceiling)
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _restore_missing_shop(db, gid)
        old = await _shop(db, gid)
        if type(revision) is not int or old["revision"] != revision:
            raise ShopError("تغيّرت الإعدادات. أعد تحميل اللوحة.")
        for key, rule in old["items"].items():
            if "hex" in rule and any(items.get(key, {}).get(field) != rule.get(field)
                                     for field in ("hex", "secondary_hex")):
                raise ShopError("رقم اللون المخصص ثابت بعد حفظه. عطّله وأضف رقمًا جديدًا.")
        channel, message = panel or (old["channel"] or None, old["message"] or None)
        last = await _latest_audit(db, gid)
        # An orphaned audit or a selective restore can have a higher revision
        # than the shop row. Never reuse a revision or overwrite its history.
        next_revision = max(revision, last["revision"] if last else 0) + 1
        catalog = json.dumps(items, ensure_ascii=False)
        anchor = validate_color_anchor(old["color_anchor"] if color_anchor is None else color_anchor)
        ceiling = validate_color_anchor(old["color_ceiling"] if color_ceiling is None else color_ceiling)
        if anchor and ceiling:
            raise ShopError("اختر حدًا أعلى أو أولوية فوق رتبة، وليس الاثنين معًا.")
        await db.execute("""INSERT INTO aigon_shops(guild,revision,catalog,channel,message,editor,color_anchor,color_ceiling)
            VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(guild) DO UPDATE SET revision=excluded.revision,
            catalog=excluded.catalog,channel=excluded.channel,message=excluded.message,editor=excluded.editor,color_anchor=excluded.color_anchor,color_ceiling=excluded.color_ceiling""",
            (gid, next_revision, catalog, channel, message, editor, anchor, ceiling))
        # Keep the latest exact checkpoint only, alongside the unchanged audit history.
        await db.execute("UPDATE aigon_audit SET catalog=NULL,channel=NULL,message=NULL,color_anchor=NULL,color_ceiling=NULL WHERE guild=? AND catalog IS NOT NULL", (gid,))
        await db.execute("""INSERT INTO aigon_audit(guild,editor,revision,action,catalog,channel,message,color_anchor,color_ceiling)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (gid, editor, next_revision, "save" if panel is None else "publish" if message else "stop",
             catalog, channel, message, anchor, ceiling))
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


def promotional_price(rule, base, coupon=None, now=None):
    now = int(time.time()) if now is None else now
    if rule.get("sale_until", 0) > now:
        base = min(base, rule.get("sale_price", base))
    if coupon:
        if not rule.get("coupon") or coupon.casefold() != rule["coupon"].casefold() or not rule.get("coupon_percent"):
            raise ShopError("كود الخصم غير صالح لهذا المنتج.")
        base = base * (100 - rule["coupon_percent"]) // 100
    return base


async def _offer(db, gid, uid, key, revision, role_ids, coupon=None):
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
    if not owned and rule.get("stock"):
        aggregate = "COUNT(*)" if days else "COUNT(DISTINCT buyer)"
        used = await one(db, f"""SELECT {aggregate} FROM aigon_orders WHERE guild=? AND product=?
                         AND state IN ('reserved','sending','complete')""", (gid,key))
        if used[0] >= rule["stock"]:
            raise ShopError("نفدت الكمية المتاحة لهذا المنتج.")
    cost = promotional_price(rule, price(rule, levels, bool(owned)), coupon)
    if cost and rule.get("loyalty_after") and rule.get("loyalty_percent"):
        bought = await one(db, """SELECT COUNT(DISTINCT product) FROM aigon_orders WHERE guild=?
            AND COALESCE(payer,buyer)=? AND state='complete' AND cost>0""",(gid,uid))
        if bought[0]>=rule["loyalty_after"]:
            cost=cost*(100-rule["loyalty_percent"])//100
    return cost, 0 if owned else days


async def quote(gid, uid, key, revision, role_ids=(), *, coupon=None):
    async with database.connect(aiosqlite.Row) as db:
        cost, _ = await _offer(db, gid, uid, key, revision, role_ids, coupon)
        return cost


async def reserve(oid, gid, uid, key, revision, cost, role_ids=(), *, payer=None, coupon=None):
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        current_price, days = await _offer(db, gid, uid, key, revision, role_ids, coupon)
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

 
async def preferences(gid, uid, kind):
    async with database.connect() as db:
        return {row[0] for row in await db.execute_fetchall(
            "SELECT product FROM aigon_preferences WHERE guild=? AND buyer=? AND kind=?", (gid,uid,kind))}


async def toggle_preference(gid, uid, key, kind):
    if kind not in ("favorite", "wishlist"):
        raise ShopError("القائمة غير صالحة.")
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        if key not in (await _shop(db,gid))["items"]:
            raise ShopError("المنتج غير موجود.")
        args = (gid,uid,key,kind)
        cur = await db.execute("DELETE FROM aigon_preferences WHERE guild=? AND buyer=? AND product=? AND kind=?", args)
        added = not cur.rowcount
        if added:
            await db.execute("INSERT INTO aigon_preferences VALUES(?,?,?,?)", args)
        await db.commit()
        return added


async def member_summary(gid, uid):
    async with database.connect(aiosqlite.Row) as db:
        wallet = await one(db,"SELECT balance FROM users WHERE guild_id=? AND user_id=?", (gid,uid))
        rows = await db.execute_fetchall("""SELECT product,cost,state,created FROM aigon_orders
            WHERE guild=? AND (buyer=? OR payer=?) ORDER BY created DESC,id DESC LIMIT 15""",(gid,uid,uid))
        return {"balance": int(wallet[0] or 0) if wallet else 0, "history": [dict(row) for row in rows]}


async def analytics(gid):
    async with database.connect(aiosqlite.Row) as db:
        totals = await db.execute_fetchall("""SELECT state,COUNT(*) AS orders,COALESCE(SUM(cost),0) AS amount
            FROM aigon_orders WHERE guild=? GROUP BY state""",(gid,))
        top = await db.execute_fetchall("""SELECT product,COUNT(DISTINCT buyer) AS buyers,SUM(cost) AS amount
            FROM aigon_orders WHERE guild=? AND state='complete' GROUP BY product
            ORDER BY buyers DESC,amount DESC LIMIT 10""",(gid,))
        audit = await db.execute_fetchall("""SELECT editor,revision,action,created FROM aigon_audit
            WHERE guild=? ORDER BY revision DESC LIMIT 20""",(gid,))
        return {"totals":[dict(row) for row in totals],"top":[dict(row) for row in top],
                "audit":[dict(row,editor=str(row["editor"])) for row in audit]}


async def _bundle_quote(db,gid,uid,group,revision,role_ids):
    data = await _shop(db,gid)
    if data["revision"] != revision or not data["message"]:
        raise ShopError("تغيّرت اللوحة. اختر مرة أخرى.")
    keys = [key for key,rule in data["items"].items() if key.isdecimal() and rule.get("bundle")==group and group]
    if len(keys)<2:
        raise ShopError("الباقة تحتاج لونين على الأقل.")
    owned = {row[0] for row in await db.execute_fetchall("""SELECT DISTINCT product FROM aigon_orders
        WHERE guild=? AND buyer=? AND state='complete' AND days=0""",(gid,uid))}
    result = []
    for key in keys:
        if key in owned:
            continue
        cost,_ = await _offer(db,gid,uid,key,revision,role_ids)
        cost = cost*(100-data["items"][key].get("bundle_percent",0))//100
        result.append((key,cost))
    if not result:
        raise ShopError("جميع ألوان الباقة ضمن مقتنياتك.")
    return result


async def bundle_quote(gid,uid,group,revision,role_ids):
    async with database.connect(aiosqlite.Row) as db:
        return await _bundle_quote(db,gid,uid,group,revision,role_ids)


async def buy_bundle(oid,gid,uid,group,revision,role_ids,expected):
    """Atomic inventory-only purchase: colors activate individually afterwards."""
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        if await one(db,"SELECT 1 FROM aigon_orders WHERE id=? OR (guild=? AND buyer=? AND state IN ('reserved','sending'))",
                     (oid,gid,uid)):
            raise ShopError("الطلب مكرر أو لديك عملية معلقة.")
        items = await _bundle_quote(db,gid,uid,group,revision,role_ids)
        if items != expected:
            raise ShopError("تغيّرت الباقة أو السعر. اختر مرة أخرى.")
        total = sum(cost for _,cost in items)
        if total:
            cur = await db.execute("UPDATE users SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",
                                   (total,gid,uid,total))
            if not cur.rowcount:
                raise ShopError("رصيدك لا يكفي.")
            await db.execute("INSERT INTO economy_transactions(guild_id,from_user_id,amount,kind) VALUES(?,?,?,'aigon_purchase')",
                             (gid,uid,total))
        for index,(key,cost) in enumerate(items):
            await db.execute("""INSERT INTO aigon_orders(id,guild,buyer,product,cost,state,days)
                VALUES(?,?,?,?,?,'complete',0)""",(oid if index==0 else secrets.randbits(62),gid,uid,key,cost))
        await db.commit()
        return len(items),total


async def stock_remaining(gid,key,rule):
    if not rule.get("stock"):
        return None
    aggregate = "COUNT(*)" if rule.get("days") else "COUNT(DISTINCT buyer)"
    async with database.connect(aiosqlite.Row) as db:
        row=await one(db,f"""SELECT {aggregate} FROM aigon_orders WHERE guild=? AND product=?
            AND state IN ('reserved','sending','complete')""",(gid,key))
        return max(0,rule["stock"]-row[0])



async def swap_personal(gid, uid, old, new):
    async with database.connect() as db:
        cursor = await db.execute(
            "UPDATE aigon_roles SET role=? WHERE guild=? AND slot=? AND role=?",
            (new, gid, f"p{uid}", old),
        )
        if cursor.rowcount != 1:
            await db.rollback()
            raise ShopError("تغيّرت رتبتك. أعد فتح المتجر.")
        await db.commit()
