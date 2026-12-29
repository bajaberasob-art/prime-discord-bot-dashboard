"""Review and atomically apply one price change against the shared PRIME catalog."""
from datetime import datetime, timezone
import json
import re

import aiosqlite

import database
from profile_store_db import normalize_sale_datetime

ACTIONS = {"price", "sale", "sale_end", "undo_price"}
AMOUNTS = ("price", "sale_price", "sale_starts_at", "sale_ends_at")


def parse(text):
    from .agent_services import Request, Notice
    text = text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩أإى", "0123456789ااي"))
    item = r"#?([1-9][0-9]{0,10})"
    if m := re.fullmatch(r"(?:عدل|غير) سعر المنتج " + item + r" (?:الي|الى) ([0-9]{1,10})", text):
        return Request("price", (int(m[1]), int(m[2])))
    if m := re.fullmatch(r"عرض للمنتج " + item + r" بسعر ([0-9]{1,10}) من (\d{4}-\d\d-\d\d \d\d:\d\d) الي (\d{4}-\d\d-\d\d \d\d:\d\d)", text):
        try:
            times = tuple(normalize_sale_datetime(v+"+03:00", "sale") for v in m.groups()[2:])
        except ValueError as exc:
            raise Notice("تحقق من تاريخ العرض ووقته بتوقيت الرياض وعدن.") from exc
        return Request("sale", (int(m[1]), int(m[2]), *times))
    if m := re.fullmatch(r"(الغ عرض|تراجع عن تسعير) المنتج " + item, text):
        return Request("sale_end" if m[1] == "الغ عرض" else "undo_price", (int(m[2]),))


def preview(state):
    def describe(values):
        amount = str(values["price"])
        if values["sale_price"] is not None:
            amount += f" · العرض {values['sale_price']} من {values['sale_starts_at'] or 'البداية'} إلى {values['sale_ends_at'] or 'دون نهاية'}"
        return amount
    status = "منشور" if state["active"] else "غير منشور"
    return (f"تغيير في كل السيرفرات · {status} · #{state['id']} {state['name']} · {state['currency']} · UTC\n"
            f"الحالي {describe(state['before'])}\nالمقترح {describe(state['after'])}\nلا تتغير المشتريات السابقة.")


async def review(guild_id, actor_id, req, *, expected=None):
    from .agent_services import Notice
    from profile_store_admin import _record_catalog_audit, validate_catalog_item_payload
    item_id = req.args[0]
    async with database.connect(aiosqlite.Row) as db:
        if expected is not None:
            await db.execute("BEGIN IMMEDIATE")
        cur = await db.execute("""SELECT * FROM profile_store_items WHERE item_id=?
                               AND deleted_at IS NULL""", (item_id,))
        item = await cur.fetchone()
        if not item:
            raise Notice("اختر منتجًا موجودًا في المتجر.")
        cur = await db.execute("""SELECT * FROM profile_store_catalog_audit WHERE entity_id=?
                               AND entity_type='item' ORDER BY audit_id DESC LIMIT 1""", (item_id,))
        last = await cur.fetchone()
        before = {k: item[k] for k in AMOUNTS}
        after = dict(before)
        if req.kind == "price":
            after["price"] = req.args[1]
        elif req.kind == "sale":
            _, amount, start, end = req.args
            if amount >= before["price"] or start >= end or end <= datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"):
                raise Notice("حدّد سعرًا أقل من الأساسي وفترة صحيحة تنتهي في المستقبل.")
            after.update(sale_price=amount, sale_starts_at=start, sale_ends_at=end)
        elif req.kind == "sale_end":
            after.update(sale_price=None, sale_starts_at=None, sale_ends_at=None)
        elif req.kind == "undo_price":
            if (not last or last["guild_id"] != guild_id or last["actor_user_id"] != actor_id
                    or last["action"] != "p1_price" or json.loads(last["after_json"]) != before):
                raise Notice("تقدر تعكس فقط آخر تسعير أجريته هنا عبر A1 إذا ما تغيّر المنتج.")
            after = json.loads(last["before_json"])
        else:
            raise ValueError("unknown_price_action")
        if before == after:
            raise Notice("السعر والعرض مطابقان للمطلوب بالفعل.")
        validate_catalog_item_payload({**after, **{k: item[k] for k in ("slug", "name", "item_type", "currency")}})
        state = dict(id=item_id, active=bool(item["is_active"]), name=item["name"], currency=item["currency"], before=before,
                     after=after, revision=last["audit_id"] if last else 0, updated=item["updated_at"])
        if expected is None:
            return state
        if state != expected:
            raise Notice("تغيّر المنتج منذ المعاينة. راجع السعر مجددًا.")
        await db.execute("""UPDATE profile_store_items SET price=?, sale_price=?, sale_starts_at=?,
                         sale_ends_at=?, updated_at=CURRENT_TIMESTAMP WHERE item_id=?""",
                         (*[after[k] for k in AMOUNTS], item_id))
        await _record_catalog_audit(db, guild_id=guild_id, actor_id=actor_id, entity_id=item_id,
                                    action="p1_undo_price" if req.kind == "undo_price" else "p1_price",
                                    entity_type="item", before=before, after=after)
        await db.commit()
