"""Member studio persistence and entitlements in the profile store transaction."""
import json

import aiosqlite
import database
from folio_studio import clean, features, rules


async def one(db, sql, params):
    async with db.execute(sql, params) as cur:
        return await cur.fetchone()


def member_for(request, guild_id, uid):
    bot = request.app.get("bot") if hasattr(request, "app") else None
    guild = bot.get_guild(guild_id) if bot else None
    return guild.get_member(uid) if guild else None


async def require_access(db, item, guild_id, uid, member):
    from profile_store_public import StoreActionError
    from level_progression import text_progress
    policy = rules(json.loads(item["metadata_json"] or "{}"))
    if policy["role"] and policy["role"] not in {str(r.id) for r in getattr(member, "roles", ())}:
        raise StoreActionError(403, "role_required", "يتطلب هذا القالب رتبة خاصة.")
    if policy["minimum"]:
        row = await one(db, "SELECT text_xp,text_level FROM user_levels WHERE guild_id=? AND user_id=?", (guild_id, uid))
        level = int(row[1] or text_progress(int(row[0] or 0))["level"]) if row else 0
        if level < policy["minimum"]:
            raise StoreActionError(403, "level_required", f"يتطلب القالب المستوى {policy['minimum']}.")
    return policy


async def issue(db, guild_id, uid, item_id, limit):
    from profile_store_public import StoreActionError
    if not limit:
        return
    row = await one(db, "SELECT COALESCE(MAX(serial),0) FROM user_profile_editions WHERE item_id=?", (item_id,))
    serial = int(row[0]) + 1
    if serial > limit:
        raise StoreActionError(409, "out_of_stock", "نفدت النسخ المحدودة.")
    await db.execute("INSERT INTO user_profile_editions(guild_id,user_id,item_id,serial,total) VALUES(?,?,?,?,?)",
                     (guild_id, uid, item_id, serial, limit))


async def library(db, guild_id, uid):
    params = (guild_id, uid)
    async with db.execute("SELECT item_id, settings FROM user_profile_studio WHERE guild_id=? AND user_id=?", params) as cur:
        records = {str(r[0]): json.loads(r[1]) for r in await cur.fetchall()}
    async with db.execute("SELECT item_id,serial,total FROM user_profile_editions WHERE guild_id=? AND user_id=?", params) as cur:
        for item_id, serial, total in await cur.fetchall():
            records.setdefault(str(item_id), {})["edition"] = f"#{serial:03d}/{total}"
    async with db.execute("SELECT template_item_id,COUNT(*) FROM user_profile_card_settings WHERE guild_id=? "
                          "AND template_item_id IS NOT NULL GROUP BY template_item_id", (guild_id,)) as cur:
        popular = {str(r[0]): r[1] for r in await cur.fetchall()}
    return {"records": records, "popular": popular}


async def save(session, body, member):
    from profile_store_public import StoreActionError
    guild_id, uid = int(session["guild_id"]), int(session["user_id"])
    item_id = body.get("item_id")
    if type(item_id) is not int or not 0 < item_id < 2**63:
        raise ValueError("item")
    ids = (guild_id, uid, item_id)
    action = body.get("action")
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            item = await one(db, "SELECT metadata_json FROM profile_store_items WHERE item_id=? "
                             "AND item_type='card_template' AND is_active=1 AND deleted_at IS NULL", (item_id,))
            if not item:
                raise ValueError("template")
            row = await one(db, "SELECT settings FROM user_profile_studio WHERE guild_id=? AND user_id=? AND item_id=?", ids)
            record = json.loads(row[0]) if row else {}
            if action == "favorite":
                record["favorite"] = body.get("enabled") is True
            elif action == "reset":
                record.pop("active", None)
            elif action == "remove":
                record.get("slots", {}).pop(str(body.get("slot")), None)
            elif action == "apply":
                if not await one(db, "SELECT 1 FROM user_profile_inventory WHERE guild_id=? AND user_id=? AND item_id=?", ids):
                    raise StoreActionError(403, "item_not_owned", "احصل على القالب أولاً.")
                policy = await require_access(db, item, guild_id, uid, member)
                cfg = clean(body.get("config"))
                slot = str(body.get("slot"))
                if slot not in ("1", "2", "3", "4", "5"):
                    raise ValueError("slot")
                unlocked = set(record.get("unlocked", []))
                needed = features(cfg) - unlocked
                cost = sum(policy[k] for k in needed)
                if cost != body.get("confirm_cost"):
                    raise StoreActionError(409, "price_changed", "تغير السعر. حدّث المتجر قبل الحفظ.")
                if cost:
                    cur = await db.execute("UPDATE users SET balance=balance-? WHERE guild_id=? AND user_id=? AND balance>=?",
                                           (cost, guild_id, uid, cost))
                    if cur.rowcount != 1:
                        raise StoreActionError(402, "insufficient_coins", "رصيدك غير كافٍ.")
                    await db.execute(
                        "INSERT INTO profile_store_transactions (guild_id,user_id,item_id,transaction_type,currency,delta,balance_after,reason) "
                        "SELECT ?,?,?,'purchase','moon',?,balance,? FROM users WHERE guild_id=? AND user_id=?",
                        (*ids, -cost, "studio:"+",".join(sorted(needed)), guild_id, uid))
                record["unlocked"] = sorted(unlocked | {k for k in needed if policy[k]})
                record.setdefault("slots", {})[slot] = cfg
                record["active"] = cfg
                await db.execute("INSERT INTO user_profile_card_settings(guild_id,user_id,template_item_id) VALUES(?,?,?) "
                                 "ON CONFLICT(guild_id,user_id) DO UPDATE SET template_item_id=excluded.template_item_id,"
                                 "updated_at=CURRENT_TIMESTAMP", ids)
            else:
                raise ValueError("operation")
            await db.execute("INSERT INTO user_profile_studio(guild_id,user_id,item_id,settings) VALUES(?,?,?,?) "
                             "ON CONFLICT(guild_id,user_id,item_id) DO UPDATE SET settings=excluded.settings",
                             (*ids, json.dumps(record, ensure_ascii=False)))
            await db.commit()
        except BaseException:
            await db.rollback()
            raise
