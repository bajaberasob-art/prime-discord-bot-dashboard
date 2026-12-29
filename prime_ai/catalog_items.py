"""One reviewed change at a time to the shared profile catalog."""
import re

import aiosqlite
import database

from .agent_commands import safe_text

ACTIONS = {"product_publish": "نشر", "product_hide": "إخفاء", "product_feature": "تمييز",
           "product_unfeature": "إلغاء تمييز", "product_name": "تسمية", "product_description": "وصف",
           "product_stock": "مخزون", "product_info": "تفاصيل"}
FLAGS = {"product_publish": ("is_active", True), "product_hide": ("is_active", False),
         "product_feature": ("is_featured", True), "product_unfeature": ("is_featured", False)}


def parse(prompt):
    from .agent_services import Request, Notice, norm
    text = norm(prompt)
    item = r"(?:ال)?منتج (?:رقم )?#?([1-9][0-9]{0,10})"
    m = re.fullmatch(r"(انشر|اظهر|اخف|اخفي|ميز|الغ تمييز|تفاصيل|اعرض|اعرض تفاصيل|مخزون|كم مخزون) " + item, text)
    if m:
        kind = {"انشر": "product_publish", "اظهر": "product_publish", "اخف": "product_hide",
                "اخفي": "product_hide", "ميز": "product_feature", "الغ تمييز": "product_unfeature"}
        return Request(kind.get(m[1], "product_info"), (int(m[2]),))
    m = re.fullmatch(r"(?:اضبط|حدد|عدل|غير) (?:مخزون|كمية) " + item + r" (?:الي )?([0-9]{1,10}|غير محدود)", text)
    if m:
        count = None if m[2] == "غير محدود" else int(m[2])
        if count is not None and count > 1_000_000_000:
            raise Notice("الحد الأعلى مليار وحدة.")
        return Request("product_stock", (int(m[1]), count))
    literal = re.fullmatch(r"([^«»]+) «([^«»]+)»", prompt)
    if literal and (m := re.fullmatch(r"(?:غير|عدل) (اسم|وصف) " + item + r"(?: الي)?", norm(literal[1]))):
        name = m[1] == "اسم"
        value = safe_text(literal[2], 100 if name else 500)
        if not value:
            raise Notice("اكتب نصًا غير فارغ.")
        return Request("product_name" if name else "product_description", (int(m[2]), value))


def preview(req, state):
    item = state["item"]
    stock = item["stock_remaining"]
    lines = [f"المتجر المشترك بين كل السيرفرات · #{item['item_id']} {item['name']}",
             f"{'منشور' if item['is_active'] else 'مخفي'} · {'مميز' if item['is_featured'] else 'عادي'}"
             f" · السعر {item['price']} {item['currency']} · المتبقي {stock if stock is not None else 'غير محدود'}"]
    if req.kind == "product_info":
        lines.append(f"النوع {item['item_type']} · الوصف {item['description'][:500] or 'بلا وصف'}")
    else:
        action = ACTIONS[req.kind]
        if len(req.args) > 1:
            action += " · " + ("غير محدود" if req.args[1] is None else str(req.args[1]))
        lines.append("المقترح · " + action)
        if req.kind == "product_stock":
            lines.append("هذه الكمية المتبقية للبيع وجوائز الفعاليات. صفر يوقف الاقتناء ويحفظ مقتنيات الأعضاء.")
        if req.kind == "product_hide":
            lines.append("يختفي المنتج من الكتالوج ويتوقف تجهيزه. تبقى سجلات الملكية محفوظة.")
    return "\n".join(lines)


async def review(guild_id, actor_id, req, *, expected=None):
    from profile_store_admin import (_public_item, _record_catalog_audit,
                                     requires_catalog_asset, validate_catalog_item_payload)
    from .agent_services import Notice
    ident = req.args[0]
    async with database.connect(aiosqlite.Row) as db:
        if expected is not None:
            await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""SELECT i.*, (SELECT MAX(audit_id) FROM profile_store_catalog_audit
                WHERE entity_type='item' AND entity_id=i.item_id) AS revision
                FROM profile_store_items i WHERE item_id=? AND deleted_at IS NULL""", (ident,)) as cur:
            row = await cur.fetchone()
        if row is None:
            raise Notice("المنتج غير موجود أو محذوف.")
        item = _public_item(row)
        state = {"item": item, "updated": row["updated_at"], "asset": row["asset_path"]}
        if expected is not None and state != expected:
            raise Notice("تغيّر المنتج أو المخزون. أعد المراجعة.")
        if req.kind == "product_info":
            return state
        if req.kind in FLAGS:
            field, value = FLAGS[req.kind]
        else:
            field = {"product_name": "name", "product_description": "description",
                     "product_stock": "stock_remaining"}[req.kind]
            value = req.args[1]
        if item[field] == value:
            raise Notice("المنتج مطابق للمطلوب بالفعل.")
        if field == "stock_remaining":
            if value is not None and (type(value) is not int or not 0 <= value <= 1_000_000_000):
                raise ValueError("stock_remaining")
        else:
            candidate = validate_catalog_item_payload({**item, "is_active": bool(item["is_active"]),
                                                       "is_featured": bool(item["is_featured"]), field: value})
            if requires_catalog_asset(candidate, item["has_asset"]):
                raise Notice("ارفع ملف المنتج من إدارة المتجر قبل نشره.")
            value = candidate[field]
        if expected is None:
            return state
        # field comes exclusively from the closed dictionaries above.
        await db.execute(f"UPDATE profile_store_items SET {field}=?, updated_at=CURRENT_TIMESTAMP WHERE item_id=?",
                         (value, ident))
        await _record_catalog_audit(db, guild_id=guild_id, actor_id=actor_id, entity_id=ident,
                                    action="a1_" + req.kind, entity_type="item",
                                    before={field: item[field]}, after={field: value})
        await db.commit()
