"""Persistent multi-guild application forms and submissions for PRIME."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Any

import aiosqlite

from database import connect

logger = logging.getLogger(__name__)


class ApplicationStoreError(ValueError):
    """A safe, user-facing application validation or state error."""


def normalize_questions(raw_questions: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_questions, list) or not 1 <= len(raw_questions) <= 25:
        raise ApplicationStoreError("يجب أن يحتوي النموذج على سؤال واحد إلى 25 سؤالاً.")
    questions: list[dict[str, Any]] = []
    used_keys: set[str] = set()
    for index, raw in enumerate(raw_questions, start=1):
        if not isinstance(raw, dict):
            raise ApplicationStoreError("صيغة أحد الأسئلة غير صحيحة.")
        label = str(raw.get("label") or "").strip()
        if not label or len(label) > 45:
            raise ApplicationStoreError("يجب أن يكون نص كل سؤال بين حرف واحد و45 حرفاً.")
        style = str(raw.get("style") or "paragraph").strip().lower()
        if style not in {"short", "paragraph", "choice", "yes_no", "attachment_url"}:
            raise ApplicationStoreError("نوع السؤال يجب أن يكون short أو paragraph أو choice أو yes_no أو attachment_url.")
        key = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw.get("key") or f"q{index}")).strip("_")
        key = key[:40] or f"q{index}"
        base_key, suffix = key, 2
        while key in used_keys:
            key = f"{base_key[:34]}_{suffix}"
            suffix += 1
        used_keys.add(key)
        try:
            max_length = int(raw.get("max_length", 1000 if style == "paragraph" else 500 if style == "attachment_url" else 200))
        except (TypeError, ValueError):
            raise ApplicationStoreError("الحد الأقصى لطول الإجابة غير صالح.") from None
        if not 1 <= max_length <= 4000:
            raise ApplicationStoreError("طول الإجابة يجب أن يكون بين 1 و4000 حرف.")
        depends_on = str(raw.get("depends_on") or "").strip()
        depends_value = str(raw.get("depends_value") or "").strip()[:100]
        if depends_on and (depends_on not in used_keys or depends_on == key):
            raise ApplicationStoreError(f"الشرط في السؤال «{label}» يجب أن يعتمد على سؤال سابق.")
        if depends_on and not depends_value:
            raise ApplicationStoreError(f"حدد الإجابة التي تُظهر السؤال المشروط «{label}».")
        if depends_on:
            parent = next((item for item in questions if item["key"] == depends_on), None)
            if parent and parent["style"] == "choice" and depends_value not in parent.get("options", []):
                raise ApplicationStoreError(f"قيمة الشرط للسؤال «{label}» ليست ضمن خيارات السؤال السابق.")
            if parent and parent["style"] == "yes_no" and depends_value.casefold() not in {"نعم", "لا", "yes", "no"}:
                raise ApplicationStoreError(f"قيمة الشرط للسؤال «{label}» يجب أن تكون نعم أو لا.")
        options: list[str] = []
        if style == "choice":
            raw_options = raw.get("options", [])
            if isinstance(raw_options, str):
                raw_options = [part.strip() for part in raw_options.split(";")]
            if not isinstance(raw_options, list):
                raise ApplicationStoreError(f"خيارات السؤال «{label}» غير صالحة.")
            options = list(dict.fromkeys(str(item).strip()[:80] for item in raw_options if str(item).strip()))
            if not 2 <= len(options) <= 10:
                raise ApplicationStoreError(f"يجب إضافة خيارين إلى عشرة خيارات للسؤال «{label}».")
        questions.append({
            "key": key,
            "label": label,
            "placeholder": str(raw.get("placeholder") or "")[:100],
            "style": style,
            "required": bool(raw.get("required", True)),
            "max_length": max_length,
            "options": options,
            "depends_on": depends_on or None,
            "depends_value": depends_value,
        })
    return questions


SERVICE_ICONS = ("📋", "👥", "🤝", "🛡️", "🎫", "⭐", "🛒", "💬", "🎮")


SERVICE_EVENT_DEFAULTS = {
    "customer_rating": {"title": "★ تقييم تجربة الخدمة", "description": "الخدمة: {service}\nالطلب: #{request_id}\nالتقييم: {score}/5", "color": "#E6B84E"},
    "dm_rating": {"title": "كيف كانت تجربتك؟", "description": "نشكرك على استخدام {service}.\nاختر من 1 إلى 5 نجوم لتقييم تجربتك مع الطلب #{request_id}.", "color": "#E6B84E"},
    "dm_approved": {"title": "✦ تم قبول طلبك", "description": "تهانينا! تم قبول طلبك في {service}.\nرقم الطلب: #{request_id}\nستصلك رسالة مستقلة لتقييم تجربتك.", "color": "#2ECC71"},
    "dm_rejected": {"title": "نتيجة طلبك", "description": "لم يتم قبول طلبك في {service}.\nرقم الطلب: #{request_id}", "color": "#E74C3C"},
    "score": {"title": "⭐ تقييم جديد", "description": "تم تقييم الطلب #{request_id} · {service}\nالتقييم: {score}/5", "color": "#F5B942"},
    "approved": {"title": "✦ تم قبول الطلب", "description": "تهانينا {member}! تم قبول طلبك في {service}.\nرقم الطلب: #{request_id}", "color": "#2ECC71"},
    "rejected": {"title": "✦ نتيجة الطلب", "description": "لم يتم قبول طلب {member} في {service}.\nرقم الطلب: #{request_id}", "color": "#E74C3C"},
    "operations": {"title": "AIGES • سجل العمليات", "description": "العملية: {event}\nالخدمة: {service}\nالطلب: #{request_id}", "color": "#5865F2"},
}


def normalize_event_notifications(raw: Any = None) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or any(key not in SERVICE_EVENT_DEFAULTS for key in raw):
        raise ApplicationStoreError("إعدادات قنوات الإشعارات غير صالحة.")
    result = {}
    for key, defaults in SERVICE_EVENT_DEFAULTS.items():
        value = raw.get(key, {})
        if not isinstance(value, dict):
            raise ApplicationStoreError("إعدادات رسالة الإشعار غير صالحة.")
        channel = str(value.get("channel_id") or "")
        if channel and not re.fullmatch(r"[0-9]{15,20}", channel):
            raise ApplicationStoreError("معرّف قناة الإشعار غير صالح.")
        config = {"channel_id": "" if key.startswith("dm_") else channel}
        for field, limit in (("title", 200), ("description", 2000), ("footer", 200)):
            content = str(value.get(field, defaults.get(field, "AIGES • Community Services")) or "").strip()
            if len(content) > limit or (field == "title" and not content):
                raise ApplicationStoreError("عنوان أو نص رسالة الإشعار غير صالح.")
            config[field] = content
        color = str(value.get("color") or defaults["color"])
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ApplicationStoreError("لون رسالة الإشعار غير صالح.")
        config["color"] = color
        for field in ("thumbnail", "image"):
            url = str(value.get(field) or "").strip()
            if url and not re.fullmatch(r"prime-asset:[0-9a-f]{64}", url):
                parsed = urlsplit(url)
                if len(url) > 500 or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ApplicationStoreError("رابط الصورة يجب أن يكون HTTPS صالحاً.")
            config[field] = url
        fields = value.get("fields") or []
        if not isinstance(fields, list) or len(fields) > 8:
            raise ApplicationStoreError("يمكن إضافة حتى ثمانية حقول Embed.")
        config["fields"] = []
        for entry in fields:
            if not isinstance(entry, dict):
                raise ApplicationStoreError("حقل Embed غير صالح.")
            name, text = str(entry.get("name") or "").strip(), str(entry.get("value") or "").strip()
            if not 1 <= len(name) <= 100 or not 1 <= len(text) <= 250:
                raise ApplicationStoreError("عنوان الحقل أو قيمته غير صالح.")
            config["fields"].append({"name": name, "value": text, "inline": bool(entry.get("inline"))})
        result[key] = config
    return result


APPROVAL_ACTIONS = ("announce", "operations", "dm", "ticket")


def normalize_approval_actions(raw):
    if raw is None:
        return list(APPROVAL_ACTIONS)
    if not isinstance(raw,list) or len(raw)>4 or any(not isinstance(item,str) or item not in APPROVAL_ACTIONS for item in raw) or len(set(raw))!=len(raw):
        raise ApplicationStoreError("ترتيب إجراءات القبول غير صالح.")
    return list(raw)


def normalize_service_metadata(raw: Any = None) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ApplicationStoreError("إعدادات الخدمة غير صالحة.")
    kind = str(raw.get("kind") or "application")
    if kind not in {"application", "role_sale", "personal_role"}:
        raise ApplicationStoreError("نوع الخدمة غير صالح.")
    icon = str(raw.get("icon") or "📋")
    if icon not in SERVICE_ICONS:
        raise ApplicationStoreError("اختر أيقونة من القائمة.")
    category = str(raw.get("category") or "عام").strip()
    conditions = str(raw.get("conditions") or "").strip()
    position = int(raw.get("position", 0))
    if len(category) > 50 or len(conditions) > 500 or not 0 <= position <= 10000:
        raise ApplicationStoreError("تحقق من التصنيف والشروط وترتيب الخدمة.")
    payment = raw.get("payment") or {}
    if not isinstance(payment, dict):
        raise ApplicationStoreError("إعدادات الدفع غير صالحة.")
    method = str(payment.get("method") or "free")
    if method not in {"free", "manual", "external_link"}:
        raise ApplicationStoreError("طريقة الدفع غير صالحة.")
    normalized_payment = {"method": method}
    if method != "free":
        amount = str(payment.get("amount") or "").strip()
        currency = str(payment.get("currency") or "").strip().upper()
        instructions = str(payment.get("instructions") or "").strip()
        url = str(payment.get("url") or "").strip()
        if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", amount) or Decimal(amount) <= 0:
            raise ApplicationStoreError("أدخل مبلغاً موجباً بمنزلتين عشريتين كحد أقصى.")
        if not re.fullmatch(r"[A-Z]{3}", currency) or not 1 <= len(instructions) <= 500:
            raise ApplicationStoreError("حدد رمز العملة وتعليمات الدفع.")
        if method == "external_link":
            parsed = urlsplit(url)
            if len(url) > 500 or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ApplicationStoreError("رابط الدفع يجب أن يكون HTTPS صالحاً.")
        else:
            url = ""
        normalized_payment.update(amount=format(Decimal(amount).normalize(), "f"), currency=currency,
                                  instructions=instructions, url=url)
    promotion = raw.get("promotion") or {}
    if not isinstance(promotion, dict):
        raise ApplicationStoreError("إعدادات العرض غير صالحة.")
    discount = int(promotion.get("percent") or 0)
    code = str(promotion.get("code") or "").strip().upper()
    ends_at = str(promotion.get("ends_at") or "").strip()
    if not 0 <= discount <= 90 or (code and not re.fullmatch(r"[A-Z0-9_-]{1,30}", code)):
        raise ApplicationStoreError("الخصم من صفر إلى 90% ورمز الكوبون أحرف إنجليزية أو أرقام.")
    if discount and method == "free":
        raise ApplicationStoreError("الخصم مخصص للخدمات المدفوعة.")
    if ends_at:
        try:
            ends = datetime.fromisoformat(ends_at.replace("Z", "+00:00"))
            if ends.tzinfo is None:
                raise ValueError()
            ends_at = ends.astimezone(timezone.utc).isoformat()
        except ValueError:
            raise ApplicationStoreError("حدد وقت انتهاء العرض مع المنطقة الزمنية.") from None
    promotion = {"percent": discount, "code": code, "ends_at": ends_at}
    featured = bool(raw.get("featured", False))
    availability = str(raw.get("availability") or "open")
    if availability not in {"open", "paused"}:
        raise ApplicationStoreError("حالة توفر الخدمة غير صالحة.")
    hours = str(raw.get("hours") or "").strip()
    sla_hours = int(raw.get("sla_hours") or 0)
    capacity = int(raw.get("capacity") or 0)
    banner = str(raw.get("banner") or "").strip()
    if len(hours) > 100 or not 0 <= sla_hours <= 720 or not 0 <= capacity <= 100000:
        raise ApplicationStoreError("إعدادات ساعات العمل أو السعة غير صالحة.")
    if banner:
        parsed = urlsplit(banner)
        if len(banner) > 500 or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ApplicationStoreError("رابط البانر يجب أن يكون HTTPS.")
    approvals_required = int(raw.get("approvals_required") or 1)
    if not 1 <= approvals_required <= 5:
        raise ApplicationStoreError("عدد الموافقات يجب أن يكون بين 1 و5.")
    ticket_category = str(raw.get("ticket_category") or "").strip()
    if ticket_category and not re.fullmatch(r"[a-zA-Z0-9_-]{1,60}", ticket_category):
        raise ApplicationStoreError("مفتاح تصنيف التذكرة غير صالح.")
    duration_days = int(raw.get("duration_days") or 0)
    if not 0 <= duration_days <= 3650 or (duration_days and method == "free"):
        raise ApplicationStoreError("مدة الاشتراك من 1 إلى 3650 يوماً لخدمة مدفوعة، أو صفر لخدمة دائمة.")
    if kind == "personal_role" and duration_days:
        raise ApplicationStoreError("الرتبة الشخصية تدعم التسليم الدائم حالياً.")
    reviewer_roles = raw.get("reviewer_roles") or []
    if not isinstance(reviewer_roles, list) or len(reviewer_roles)>10 or any(not re.fullmatch(r"[0-9]{15,20}", str(role)) for role in reviewer_roles):
        raise ApplicationStoreError("حدد حتى عشرة أدوار مراجعة صالحة.")
    reviewer_roles = list(dict.fromkeys(str(role) for role in reviewer_roles))
    notify_member = raw.get("notify_member", True)
    if not isinstance(notify_member, bool):
        raise ApplicationStoreError("إعداد إرسال رسالة العضو غير صالح.")
    auto_assign = raw.get("auto_assign", False)
    if not isinstance(auto_assign, bool) or (auto_assign and not reviewer_roles):
        raise ApplicationStoreError("التوزيع التلقائي يتطلب تحديد رتب فريق المراجعة.")
    return {"kind": kind, "approval_actions": normalize_approval_actions(raw.get("approval_actions")), "auto_assign": auto_assign, "reviewer_roles": reviewer_roles, "notify_member": notify_member, "duration_days": duration_days, "promotion": promotion, "ticket_category": ticket_category, "approvals_required": approvals_required, "featured": featured, "availability": availability, "hours": hours, "sla_hours": sla_hours,
            "capacity": capacity, "banner": banner, "icon": icon, "category": category or "عام", "conditions": conditions, "position": position,
            "payment": normalized_payment, "notifications": normalize_event_notifications(raw.get("notifications"))}


def service_payment_quote(form: dict[str, Any], coupon: str = "", *, now=None) -> dict[str, Any]:
    payment = dict(form["service"]["payment"])
    promotion = form["service"].get("promotion") or {}
    percent = int(promotion.get("percent") or 0)
    expected_code = promotion.get("code") or ""
    coupon = str(coupon or "").strip().upper()
    active = percent > 0 and payment["method"] != "free"
    if promotion.get("ends_at"):
        active = active and (now or datetime.now(timezone.utc)) < datetime.fromisoformat(promotion["ends_at"])
    if coupon and (not active or not expected_code or coupon != expected_code):
        raise ApplicationStoreError("الكوبون غير صالح أو انتهى العرض.")
    if active and (not expected_code or coupon == expected_code):
        original = Decimal(payment["amount"])
        discounted = max(Decimal("0.01"), (original * Decimal(100-percent) / Decimal(100)).quantize(Decimal("0.01")))
        payment.update(amount=format(discounted.normalize(), "f"), original_amount=payment["amount"],
                       discount_percent=percent, coupon=coupon)
    return payment


PAYMENT_REFERENCE_KEY = "prime_payment_reference"


def submission_questions(form: dict[str, Any]) -> list[dict[str, Any]]:
    questions = list(form["questions"])
    if form.get("service", {}).get("payment", {}).get("method", "free") != "free":
        questions.append({
            "key": PAYMENT_REFERENCE_KEY, "label": "مرجع التحويل أو العملية",
            "style": "short", "required": True, "max_length": 200,
            "placeholder": "رقم العملية فقط؛ لا تدخل بيانات البطاقة أو كلمات المرور",
            "options": [], "depends_on": None, "depends_value": "",
        })
    return questions


def validate_service_questions(questions: list[dict[str, Any]], metadata: dict[str, Any]) -> None:
    if metadata["kind"] == "personal_role":
        required = {"personal_role_name": 60, "personal_role_color": 7}
        for key, maximum in required.items():
            question = next((q for q in questions if q["key"] == key), None)
            if not question or question["style"] != "short" or not question["required"] or question["depends_on"] or question["max_length"] > maximum:
                raise ApplicationStoreError("الرتبة الشخصية تحتاج سؤال اسم ولون إلزاميين دون شروط.")
    if any(q["key"] == PAYMENT_REFERENCE_KEY for q in questions):
        raise ApplicationStoreError("معرّف السؤال محجوز للنظام.")
    if metadata["payment"]["method"] != "free" and len(questions) > 24:
        raise ApplicationStoreError("الخدمة المدفوعة تدعم 24 سؤالاً إضافة إلى مرجع الدفع.")


def _decode_form(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    try:
        item["questions"] = normalize_questions(json.loads(item.pop("questions_json") or "[]"))
    except (json.JSONDecodeError, ApplicationStoreError):
        item["questions"] = []
    item["enabled"] = bool(item.get("enabled"))
    item["service"] = normalize_service_metadata(json.loads(item.pop("service_json", "{}") or "{}"))
    item["service"]["position"] = int(item.pop("service_position", 0))
    return item


async def ensure_community_application_schema() -> None:
    """Create only additive PRIME application tables and indexes."""
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_forms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                review_channel_id INTEGER NOT NULL,
                accepted_role_id INTEGER,
                cooldown_hours INTEGER NOT NULL DEFAULT 72,
                max_pending_per_user INTEGER NOT NULL DEFAULT 1,
                questions_json TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_community_application_form_name
            ON community_application_forms(guild_id, lower(name))
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                form_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'reviewing', 'approved', 'rejected')),
                reviewed_by INTEGER,
                review_note TEXT NOT NULL DEFAULT '',
                review_started_at TIMESTAMP,
                reviewed_at TIMESTAMP,
                review_channel_id INTEGER,
                review_message_id INTEGER,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(form_id) REFERENCES community_application_forms(id)
                    ON DELETE RESTRICT
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_community_applications_queue
            ON community_applications(guild_id, status, created_at DESC)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_community_applications_member
            ON community_applications(guild_id, form_id, user_id, created_at DESC)
        """)
        async with db.execute("PRAGMA table_info(community_application_forms)") as cursor:
            form_columns = {row[1] for row in await cursor.fetchall()}
        for column, definition in (
            ("service_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("service_position", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column not in form_columns:
                await db.execute(f"ALTER TABLE community_application_forms ADD COLUMN {column} {definition}")
        async with db.execute("PRAGMA table_info(community_applications)") as cursor:
            application_columns = {row[1] for row in await cursor.fetchall()}
        for column, definition in (
            ("questions_snapshot_json", "TEXT DEFAULT NULL"),
            ("form_name_snapshot", "TEXT DEFAULT NULL"),
            ("accepted_role_id_snapshot", "INTEGER DEFAULT NULL"),
            ("form_snapshot_version", "INTEGER NOT NULL DEFAULT 0"),
            ("service_kind_snapshot", "TEXT NOT NULL DEFAULT 'application'"),
            ("personal_role_id", "INTEGER DEFAULT NULL"),
            ("payment_snapshot_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("payment_reference", "TEXT NOT NULL DEFAULT ''"),
            ("payment_confirmed_by", "INTEGER DEFAULT NULL"),
            ("payment_confirmed_at", "TEXT DEFAULT NULL"),
            ("refund_reference", "TEXT DEFAULT NULL"),
            ("refunded_by", "INTEGER DEFAULT NULL"),
            ("refunded_at", "TEXT DEFAULT NULL"),
            ("priority", "INTEGER NOT NULL DEFAULT 0"),
            ("sla_hours_snapshot", "INTEGER NOT NULL DEFAULT 0"),
            ("approvals_required", "INTEGER NOT NULL DEFAULT 1"),
            ("sla_alerted_at", "TEXT DEFAULT NULL"),
            ("cancelled_at", "TEXT DEFAULT NULL"),
            ("duration_days_snapshot", "INTEGER NOT NULL DEFAULT 0"),
            ("role_expires_at", "TEXT DEFAULT NULL"),
            ("role_expiry_status", "TEXT NOT NULL DEFAULT 'disabled'"),
            ("approval_actions_json", "TEXT DEFAULT NULL"),
            ("ticket_action_started_at", "TEXT DEFAULT NULL"),
            ("ticket_category_snapshot", "TEXT NOT NULL DEFAULT ''"),
            ("ticket_action_status", "TEXT NOT NULL DEFAULT 'disabled'"),
            ("ticket_action_id", "INTEGER DEFAULT NULL"),
            ("ticket_action_error", "TEXT NOT NULL DEFAULT ''"),
        ):
            if column not in application_columns:
                await db.execute(
                    f"ALTER TABLE community_applications ADD COLUMN {column} {definition}"
                )
        await db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_community_confirmed_payment_reference
            ON community_applications(guild_id, lower(payment_reference))
            WHERE payment_confirmed_by IS NOT NULL AND payment_reference != ''""")
        # Backfill legacy submissions exactly once. The version marker preserves an
        # intentional NULL acceptance role instead of inheriting a later form edit.
        await db.execute(
            """
            UPDATE community_applications
            SET questions_snapshot_json = (
                    SELECT questions_json FROM community_application_forms f
                    WHERE f.id = community_applications.form_id
                ),
                form_name_snapshot = (
                    SELECT name FROM community_application_forms f
                    WHERE f.id = community_applications.form_id
                ),
                accepted_role_id_snapshot = (
                    SELECT accepted_role_id FROM community_application_forms f
                    WHERE f.id = community_applications.form_id
                ),
                form_snapshot_version = 1
            WHERE form_snapshot_version = 0
            """
        )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL,
                actor_id INTEGER NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('request', 'reply')),
                body TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""CREATE INDEX IF NOT EXISTS idx_application_messages_scope
            ON community_application_messages(guild_id, application_id, id DESC)""")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_ratings (
                guild_id INTEGER NOT NULL, application_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL, stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5),
                feedback TEXT NOT NULL DEFAULT '', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id, application_id),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL, kind TEXT NOT NULL, event TEXT NOT NULL,
                score INTEGER, status TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_service_delivery_queue ON community_service_deliveries(status, updated_at)")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_blacklist (
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, actor_id INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT '', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id,user_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_approval_votes (
                guild_id INTEGER NOT NULL, application_id INTEGER NOT NULL,
                reviewer_id INTEGER NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id, application_id, reviewer_id),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_appeals (
                guild_id INTEGER NOT NULL, application_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL, reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                resolved_by INTEGER, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                resolved_at TIMESTAMP,
                PRIMARY KEY(guild_id, application_id),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_media (
                guild_id INTEGER NOT NULL, asset_id TEXT NOT NULL, mime TEXT NOT NULL,
                data BLOB NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id,asset_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_settings_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
                form_id INTEGER NOT NULL, actor_id INTEGER, action TEXT NOT NULL,
                before_json TEXT, after_json TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_service_settings_audit ON community_service_settings_audit(guild_id,id DESC)")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_service_automation_steps (
                guild_id INTEGER NOT NULL, application_id INTEGER NOT NULL,
                position INTEGER NOT NULL, kind TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending', delivery_id INTEGER,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id,application_id,position),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_service_automation_queue ON community_service_automation_steps(status,application_id)")
        # Additive reviewer workflow tables. Existing application rows remain intact.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_scores (
                guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL,
                reviewer_id INTEGER NOT NULL,
                score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 5),
                feedback TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id, application_id, reviewer_id),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_interviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL,
                scheduled_at TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK(status IN ('scheduled', 'completed', 'cancelled')),
                created_by INTEGER NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_community_application_interviews_queue
            ON community_application_interviews(guild_id, scheduled_at, status)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL,
                actor_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_community_application_audit_history
            ON community_application_audit(guild_id, application_id, created_at DESC)
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_drafts (
                guild_id INTEGER NOT NULL,
                form_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                answers_json TEXT NOT NULL DEFAULT '{}',
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (guild_id, form_id, user_id),
                FOREIGN KEY(form_id) REFERENCES community_application_forms(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS community_application_reviewer_assignments (
                guild_id INTEGER NOT NULL,
                application_id INTEGER NOT NULL,
                reviewer_id INTEGER NOT NULL,
                assigned_by INTEGER NOT NULL,
                assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(guild_id, application_id),
                FOREIGN KEY(application_id) REFERENCES community_applications(id) ON DELETE CASCADE
            )
        """)
        await db.commit()


async def create_application_form(
    guild_id: int,
    name: str,
    description: str,
    review_channel_id: int,
    accepted_role_id: int | None,
    cooldown_hours: int,
    questions: list[dict[str, Any]],
    created_by: int,
    service: dict[str, Any] | None = None,
    *, enabled: bool = True,
) -> dict[str, Any]:
    clean_name = str(name or "").strip()
    clean_description = str(description or "").strip()
    if not 2 <= len(clean_name) <= 80:
        raise ApplicationStoreError("اسم النموذج يجب أن يكون بين حرفين و80 حرفاً.")
    if len(clean_description) > 1000:
        raise ApplicationStoreError("وصف النموذج يتجاوز 1000 حرف.")
    if not 0 <= int(cooldown_hours) <= 720:
        raise ApplicationStoreError("مدة منع إعادة التقديم يجب أن تكون بين 0 و720 ساعة.")
    normalized = normalize_questions(questions)
    metadata = normalize_service_metadata(service)
    validate_service_questions(normalized, metadata)
    if metadata["kind"] == "role_sale" and not accepted_role_id:
        raise ApplicationStoreError("اختر الرتبة التي سيحصل عليها المشتري.")
    if metadata["kind"] == "personal_role" and accepted_role_id:
        raise ApplicationStoreError("الرتبة الشخصية تُنشأ لكل عضو؛ لا تختَر رتبة ثابتة.")
    if metadata["duration_days"] and not accepted_role_id:
        raise ApplicationStoreError("حدد رتبة مخصصة للاشتراك المؤقت.")
    async with connect() as db:
        try:
            cursor = await db.execute(
                """
                INSERT INTO community_application_forms
                    (guild_id, name, description, review_channel_id, accepted_role_id,
                     cooldown_hours, questions_json, created_by, service_json, service_position, enabled)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(guild_id), clean_name, clean_description, int(review_channel_id),
                    int(accepted_role_id) if accepted_role_id else None,
                    int(cooldown_hours), json.dumps(normalized, ensure_ascii=False),
                    int(created_by), json.dumps(metadata, ensure_ascii=False), metadata["position"], int(enabled),
                ),
            )
            form_id = int(cursor.lastrowid)
            await cursor.close()
            await _append_settings_audit(db,guild_id,form_id,created_by,"created",None)
            await db.commit()
        except aiosqlite.IntegrityError as error:
            await db.rollback()
            raise ApplicationStoreError("يوجد نموذج آخر بالاسم نفسه في هذا السيرفر.") from error
    result = await get_application_form(int(guild_id), form_id)
    if result is None:
        raise RuntimeError("Application form was inserted but could not be loaded")
    return result


async def update_application_form(
    guild_id: int,
    form_id: int,
    name: str,
    description: str,
    review_channel_id: int,
    accepted_role_id: int | None,
    cooldown_hours: int,
    questions: list[dict[str, Any]],
    service: dict[str, Any] | None = None,
    *, actor_id: int | None = None, expected_form: dict | None = None,
) -> dict[str, Any]:
    """Update a form without rewriting the question/name snapshots on old submissions."""
    clean_name = str(name or "").strip()
    clean_description = str(description or "").strip()
    if not 2 <= len(clean_name) <= 80:
        raise ApplicationStoreError("اسم النموذج يجب أن يكون بين حرفين و80 حرفاً.")
    if len(clean_description) > 1000:
        raise ApplicationStoreError("وصف النموذج يتجاوز 1000 حرف.")
    if not 0 <= int(cooldown_hours) <= 720:
        raise ApplicationStoreError("مدة منع إعادة التقديم يجب أن تكون بين 0 و720 ساعة.")
    normalized = normalize_questions(questions)
    metadata = normalize_service_metadata(service) if service is not None else None
    async with connect(aiosqlite.Row) as db:
        try:
            await db.execute("BEGIN IMMEDIATE")
            if expected_form is not None:
                async with db.execute("SELECT * FROM community_application_forms WHERE guild_id=? AND id=?",
                                      (guild_id, form_id)) as cur:
                    if _decode_form(await cur.fetchone()) != expected_form:
                        await db.rollback()
                        raise ApplicationStoreError("تغيّر النموذج منذ المعاينة.")
            before = await _settings_snapshot(db,guild_id,form_id)
            async with db.execute("SELECT service_json FROM community_application_forms WHERE guild_id = ? AND id = ?", (int(guild_id), int(form_id))) as cur:
                existing = await cur.fetchone()
            if existing is None:
                raise ApplicationStoreError("نموذج التقديم غير موجود.")
            effective_metadata = metadata or normalize_service_metadata(json.loads(existing[0]))
            validate_service_questions(normalized, effective_metadata)
            if effective_metadata["kind"] == "role_sale" and not accepted_role_id:
                raise ApplicationStoreError("اختر الرتبة التي سيحصل عليها المشتري.")
            if effective_metadata["kind"] == "personal_role" and accepted_role_id:
                raise ApplicationStoreError("الرتبة الشخصية تُنشأ لكل عضو؛ لا تختَر رتبة ثابتة.")
            if effective_metadata["duration_days"] and not accepted_role_id:
                raise ApplicationStoreError("حدد رتبة مخصصة للاشتراك المؤقت.")
            cursor = await db.execute(
                """
                UPDATE community_application_forms
                SET name = ?, description = ?, review_channel_id = ?,
                    accepted_role_id = ?, cooldown_hours = ?, questions_json = ?,
                    service_json = COALESCE(?, service_json),
                    service_position = COALESCE(?, service_position),
                    updated_at = CURRENT_TIMESTAMP
                WHERE guild_id = ? AND id = ?
                """,
                (
                    clean_name, clean_description, int(review_channel_id),
                    int(accepted_role_id) if accepted_role_id else None,
                    int(cooldown_hours), json.dumps(normalized, ensure_ascii=False),
                    json.dumps(metadata, ensure_ascii=False) if metadata is not None else None,
                    metadata["position"] if metadata is not None else None,
                    int(guild_id), int(form_id),
                ),
            )
            changed = cursor.rowcount == 1
            await cursor.close()
            if not changed:
                await db.rollback()
                raise ApplicationStoreError("نموذج التقديم غير موجود.")
            await _append_settings_audit(db,guild_id,form_id,actor_id,"updated",before)
            await db.commit()
        except aiosqlite.IntegrityError as error:
            await db.rollback()
            raise ApplicationStoreError("يوجد نموذج آخر بالاسم نفسه في هذا السيرفر.") from error
    result = await get_application_form(int(guild_id), int(form_id))
    if result is None:
        raise RuntimeError("Application form was updated but could not be loaded")
    return result


async def get_application_form(guild_id: int, form_id: int) -> dict[str, Any] | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT * FROM community_application_forms WHERE guild_id = ? AND id = ?",
            (int(guild_id), int(form_id)),
        ) as cursor:
            row = await cursor.fetchone()
    return _decode_form(row)


async def get_service_checkout(guild_id: int, form_id: int, user_id: int) -> tuple[dict[str, Any] | None, bool, dict[str, str]]:
    """Fetch current form, block status and private draft in one indexed read.

    No cached authorization or prices: every checkout uses current persisted
    settings, and submission still revalidates them in its write transaction.
    """
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT f.*,
                       EXISTS(SELECT 1 FROM community_service_blacklist b
                              WHERE b.guild_id=f.guild_id AND b.user_id=?) AS checkout_blocked,
                       (SELECT d.answers_json FROM community_application_drafts d
                        WHERE d.guild_id=f.guild_id AND d.form_id=f.id AND d.user_id=?
                          AND f.enabled=1) AS checkout_draft
                FROM community_application_forms f
                WHERE f.guild_id=? AND f.id=?""",
            (int(user_id), int(user_id), int(guild_id), int(form_id)),
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        return None, False, {}
    values = dict(row)
    blocked = bool(values.pop("checkout_blocked"))
    raw_draft = values.pop("checkout_draft")
    draft = {}
    if raw_draft and not blocked and values["enabled"]:
        try:
            decoded = json.loads(raw_draft)
            if isinstance(decoded, dict):
                draft = {str(key): str(value) for key, value in decoded.items()}
        except (TypeError, ValueError):
            pass
    return _decode_form(values), blocked, draft


async def get_application_forms(guild_id: int, enabled_only: bool = False) -> list[dict[str, Any]]:
    query = "SELECT * FROM community_application_forms WHERE guild_id = ?"
    params: list[Any] = [int(guild_id)]
    if enabled_only:
        query += " AND enabled = 1"
    query += " ORDER BY service_position ASC, created_at DESC, id DESC LIMIT 100"
    async with connect(aiosqlite.Row) as db:
        async with db.execute(query, tuple(params)) as cursor:
            rows = await cursor.fetchall()
    forms = [item for row in rows if (item := _decode_form(row)) is not None]
    return sorted(forms, key=lambda item: not item["service"]["featured"])


async def set_application_form_enabled(
    guild_id: int, form_id: int, enabled: bool, *, actor_id: int | None = None,
    expected_form: dict[str, Any] | None = None,
) -> bool:
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        if expected_form is not None:
            # Bind the confirmation to the reviewed definition under the same
            # write lock as the native update and settings audit.
            async with db.execute("SELECT * FROM community_application_forms WHERE guild_id=? AND id=?",
                                  (guild_id, form_id)) as cur:
                current = _decode_form(await cur.fetchone())
            if current != expected_form:
                await db.rollback()
                return False
        before = await _settings_snapshot(db,guild_id,form_id)
        cursor = await db.execute(
            """
            UPDATE community_application_forms
            SET enabled = ?, updated_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND id = ?
            """,
            (int(bool(enabled)), int(guild_id), int(form_id)),
        )
        changed = cursor.rowcount > 0
        await cursor.close()
        if changed:
            await _append_settings_audit(db,guild_id,form_id,actor_id,"enabled" if enabled else "disabled",before)
        await db.commit()
    return changed


async def save_application_draft(
    guild_id: int, form_id: int, user_id: int, answers: dict[str, str]
) -> None:
    """Persist in-progress answers without exposing them to staff or another guild."""
    if not isinstance(answers, dict) or len(answers) > 25:
        raise ApplicationStoreError("بيانات المسودة غير صالحة.")
    clean = {str(key)[:40]: str(value)[:4000] for key, value in answers.items()}
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute(
            "SELECT 1 FROM community_application_forms WHERE guild_id = ? AND id = ? AND enabled = 1",
            (int(guild_id), int(form_id)),
        ) as cursor:
            if not await cursor.fetchone():
                raise ApplicationStoreError("هذه الخدمة لم تعد متاحة.")
        await db.execute(
            """INSERT INTO community_application_drafts (guild_id, form_id, user_id, answers_json)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(guild_id, form_id, user_id) DO UPDATE SET
                 answers_json = excluded.answers_json, updated_at = CURRENT_TIMESTAMP""",
            (int(guild_id), int(form_id), int(user_id), json.dumps(clean, ensure_ascii=False)),
        )
        await db.commit()


async def get_application_draft(guild_id: int, form_id: int, user_id: int) -> dict[str, str]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT d.answers_json FROM community_application_drafts d
               JOIN community_application_forms f ON f.id = d.form_id AND f.guild_id = d.guild_id
               WHERE d.guild_id = ? AND d.form_id = ? AND d.user_id = ? AND f.enabled = 1""",
            (int(guild_id), int(form_id), int(user_id)),
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        return {}
    try:
        values = json.loads(row["answers_json"])
        return {str(k): str(v) for k, v in values.items()} if isinstance(values, dict) else {}
    except (TypeError, ValueError):
        return {}


async def delete_application_draft(guild_id: int, form_id: int, user_id: int) -> None:
    async with connect() as db:
        await db.execute(
            "DELETE FROM community_application_drafts WHERE guild_id = ? AND form_id = ? AND user_id = ?",
            (int(guild_id), int(form_id), int(user_id)),
        )
        await db.commit()


async def submit_community_application(
    guild_id: int,
    form_id: int,
    user_id: int,
    username: str,
    answers: dict[str, str],
    *, expected_payment: dict[str, Any] | None = None,
    expected_questions: list[dict[str, Any]] | None = None,
    expected_delivery: tuple[str, int | None] | None = None,
    coupon: str = "",
) -> dict[str, Any]:
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """
                SELECT * FROM community_application_forms
                WHERE guild_id = ? AND id = ? AND enabled = 1
                """,
                (int(guild_id), int(form_id)),
            ) as cursor:
                form_row = await cursor.fetchone()
            form = _decode_form(form_row)
            if not form:
                raise ApplicationStoreError("نموذج التقديم غير متاح حالياً.")
            async with db.execute("SELECT 1 FROM community_service_blacklist WHERE guild_id=? AND user_id=?", (int(guild_id), int(user_id))) as cursor:
                if await cursor.fetchone():
                    raise ApplicationStoreError("لا يمكنك استخدام خدمات هذا السيرفر حالياً.")
            if form["service"]["availability"] != "open":
                raise ApplicationStoreError("الخدمة متوقفة مؤقتاً.")
            if form["service"]["capacity"]:
                async with db.execute("SELECT COUNT(*) FROM community_applications WHERE guild_id=? AND form_id=? AND status IN ('pending','reviewing','approved')",
                                      (int(guild_id), int(form_id))) as cursor:
                    count = int((await cursor.fetchone())[0])
                if count >= form["service"]["capacity"]:
                    raise ApplicationStoreError("نفدت الكمية المتاحة لهذه الخدمة.")
            if expected_questions is not None and expected_questions != form["questions"]:
                raise ApplicationStoreError("تم تعديل الأسئلة. افتح الخدمة من جديد.")
            if expected_delivery is not None and expected_delivery != (form["service"]["kind"], form.get("accepted_role_id")):
                raise ApplicationStoreError("تغير نوع الخدمة أو الرتبة التي سيتم تسليمها. افتح الخدمة مجدداً.")
            payment = service_payment_quote(form, coupon)
            if expected_payment is not None and expected_payment != payment:
                raise ApplicationStoreError("تغيرت شروط الدفع. افتح الخدمة مجدداً وتواصل مع الإدارة إن كنت قد دفعت.")
            paid = payment["method"] != "free"
            reference = str(answers.get(PAYMENT_REFERENCE_KEY, "") or "").strip()
            if paid and (expected_payment is None or not 1 <= len(reference) <= 200):
                raise ApplicationStoreError("يجب مراجعة سعر الخدمة وإدخال مرجع الدفع.")
            clean_answers: dict[str, str] = {}
            for question in form["questions"]:
                value = str(answers.get(question["key"], "") or "").strip()
                dependency = question.get("depends_on")
                condition_matches = (
                    not dependency
                    or clean_answers.get(dependency, "") == question.get("depends_value")
                )
                if not condition_matches:
                    value = ""
                if question["required"] and condition_matches and not value:
                    raise ApplicationStoreError(f"الإجابة عن «{question['label']}» مطلوبة.")
                if len(value) > question["max_length"]:
                    raise ApplicationStoreError(f"الإجابة عن «{question['label']}» أطول من الحد المسموح.")
                if value and question["style"] == "choice" and value not in question.get("options", []):
                    raise ApplicationStoreError(f"اختر إجابة من الخيارات المحددة للسؤال «{question['label']}».")
                if value and question["style"] == "yes_no" and value.casefold() not in {"نعم", "لا", "yes", "no"}:
                    raise ApplicationStoreError(f"إجابة السؤال «{question['label']}» يجب أن تكون نعم أو لا.")
                if value and question["style"] == "attachment_url" and not value.startswith(("https://", "http://")):
                    raise ApplicationStoreError(f"أدخل رابط مرفق يبدأ بـ https:// أو http:// للسؤال «{question['label']}».")
                clean_answers[question["key"]] = value
            if form["service"]["kind"] == "personal_role":
                from application_personal_roles import validate_personal_role
                validate_personal_role(clean_answers)
            async with db.execute(
                """
                SELECT COUNT(*) FROM community_applications
                WHERE guild_id = ? AND form_id = ? AND user_id = ?
                  AND status IN ('pending', 'reviewing')
                """,
                (int(guild_id), int(form_id), int(user_id)),
            ) as cursor:
                pending_count = int((await cursor.fetchone())[0] or 0)
            if pending_count >= int(form["max_pending_per_user"]):
                raise ApplicationStoreError("لديك طلب قائم لهذا النموذج؛ انتظر قرار الإدارة أولاً.")
            cooldown = int(form["cooldown_hours"])
            if cooldown:
                async with db.execute(
                    """
                    SELECT 1 FROM community_applications
                    WHERE guild_id = ? AND form_id = ? AND user_id = ?
                      AND created_at >= datetime('now', ?)
                    LIMIT 1
                    """,
                    (int(guild_id), int(form_id), int(user_id), f"-{cooldown} hours"),
                ) as cursor:
                    recent = await cursor.fetchone()
                if recent:
                    raise ApplicationStoreError(
                        f"لا يمكنك إعادة التقديم الآن. مدة الانتظار {cooldown} ساعة."
                    )
            cursor = await db.execute(
                """
                INSERT INTO community_applications
                    (guild_id, form_id, user_id, username, answers_json,
                     questions_snapshot_json, form_name_snapshot, accepted_role_id_snapshot,
                     form_snapshot_version, review_channel_id, payment_snapshot_json, payment_reference, sla_hours_snapshot, approvals_required, ticket_category_snapshot, duration_days_snapshot, approval_actions_json, service_kind_snapshot, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    int(guild_id), int(form_id), int(user_id), str(username)[:100],
                    json.dumps(clean_answers, ensure_ascii=False),
                    json.dumps(form["questions"], ensure_ascii=False),
                    str(form["name"])[:80],
                    int(form["accepted_role_id"]) if form.get("accepted_role_id") else None,
                    1,
                    int(form["review_channel_id"]),
                    json.dumps(payment, ensure_ascii=False), reference if paid else "", form["service"]["sla_hours"], form["service"]["approvals_required"], form["service"]["ticket_category"], form["service"]["duration_days"], json.dumps(form["service"]["approval_actions"]), form["service"]["kind"],
                ),
            )
            application_id = int(cursor.lastrowid)
            await cursor.close()
            await db.execute("DELETE FROM community_application_drafts WHERE guild_id = ? AND form_id = ? AND user_id = ?", (int(guild_id), int(form_id), int(user_id)))
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    result = await get_community_application(int(guild_id), application_id)
    if result is None:
        raise RuntimeError("Application was inserted but could not be loaded")
    return result


async def get_community_application(guild_id: int, application_id: int) -> dict[str, Any] | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """
            SELECT a.*,
                   COALESCE(NULLIF(a.form_name_snapshot, ''), f.name) AS form_name,
                   f.questions_json,
                   CASE WHEN a.form_snapshot_version >= 1
                        THEN a.accepted_role_id_snapshot
                        ELSE f.accepted_role_id
                   END AS accepted_role_id,
                   COALESCE(a.review_channel_id, f.review_channel_id) AS form_review_channel_id,
                   (SELECT json_group_array(json_object('position',x.position,'kind',x.kind,'status',x.status)) FROM (SELECT position,kind,status FROM community_service_automation_steps p WHERE p.guild_id=a.guild_id AND p.application_id=a.id ORDER BY p.position) x) AS automation_steps_json,
                   (SELECT reviewer_id FROM community_application_reviewer_assignments r WHERE r.guild_id=a.guild_id AND r.application_id=a.id) AS assigned_reviewer_id,
                   (SELECT status FROM community_service_appeals p WHERE p.guild_id=a.guild_id AND p.application_id=a.id) AS appeal_status,
                   (SELECT reason FROM community_service_appeals p WHERE p.guild_id=a.guild_id AND p.application_id=a.id) AS appeal_reason,
                   (SELECT COUNT(*) FROM community_service_approval_votes v WHERE v.guild_id=a.guild_id AND v.application_id=a.id) AS approval_count,
                   (SELECT kind FROM community_application_messages m WHERE m.guild_id=a.guild_id AND m.application_id=a.id ORDER BY m.id DESC LIMIT 1) AS latest_message_kind
            FROM community_applications a
            JOIN community_application_forms f ON f.id = a.form_id
            WHERE a.guild_id = ? AND a.id = ?
            """,
            (int(guild_id), int(application_id)),
        ) as cursor:
            row = await cursor.fetchone()
    if row is None:
        return None
    item = dict(row)
    try:
        item["answers"] = json.loads(item.pop("answers_json") or "{}")
        snapshot = item.pop("questions_snapshot_json", None)
        current_questions = item.pop("questions_json", "[]")
        item["questions"] = normalize_questions(
            json.loads(snapshot if snapshot else current_questions or "[]")
        )
    except (json.JSONDecodeError, ApplicationStoreError):
        item["answers"], item["questions"] = {}, []
    item["automation_steps"] = json.loads(item.pop("automation_steps_json","[]") or "[]")
    item["payment"] = json.loads(item.pop("payment_snapshot_json", "{}") or "{}")
    if item.get("personal_role_id") is not None:
        item["personal_role_id"] = str(item["personal_role_id"])
    item["accepted_role_id"] = int(item["accepted_role_id"]) if item.get("accepted_role_id") is not None else None
    return item


async def list_community_applications(
    guild_id: int,
    status: str = "pending",
    limit: int = 25,
    *,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    allowed = {"pending", "reviewing", "approved", "rejected", "all"}
    normalized_status = str(status or "pending").lower()
    if normalized_status not in allowed:
        raise ApplicationStoreError("حالة الطلب غير صالحة.")
    safe_limit = max(1, min(int(limit), 100))
    query = """
        SELECT a.id, a.form_id, a.user_id, a.username, a.status, a.created_at,
               COALESCE(NULLIF(a.form_name_snapshot, ''), f.name) AS form_name,
               (SELECT kind FROM community_application_messages m WHERE m.guild_id=a.guild_id AND m.application_id=a.id ORDER BY m.id DESC LIMIT 1) AS latest_message_kind,
               (SELECT body FROM community_application_messages m WHERE m.guild_id=a.guild_id AND m.application_id=a.id ORDER BY m.id DESC LIMIT 1) AS latest_message,
               a.priority, a.sla_hours_snapshot, a.cancelled_at,
               (SELECT status FROM community_service_appeals p WHERE p.guild_id=a.guild_id AND p.application_id=a.id) AS appeal_status,
               CASE WHEN a.refunded_at IS NOT NULL THEN 'refunded' WHEN a.payment_reference = '' THEN 'free' WHEN a.payment_confirmed_by IS NULL THEN 'awaiting_verification' ELSE 'verified' END AS payment_status
        FROM community_applications a
        JOIN community_application_forms f ON f.id = a.form_id
        WHERE a.guild_id = ?
    """
    params: list[Any] = [int(guild_id)]
    if user_id is not None:
        query += " AND a.user_id = ?"
        params.append(int(user_id))
    if normalized_status != "all":
        query += " AND a.status = ?"
        params.append(normalized_status)
    query += " ORDER BY a.priority DESC, a.created_at DESC, a.id DESC LIMIT ?"
    params.append(safe_limit)
    async with connect(aiosqlite.Row) as db:
        async with db.execute(query, tuple(params)) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def attach_application_review_message(
    guild_id: int, application_id: int, channel_id: int, message_id: int
) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE community_applications
            SET review_channel_id = ?, review_message_id = ?
            WHERE guild_id = ? AND id = ? AND status = 'pending'
            """,
            (int(channel_id), int(message_id), int(guild_id), int(application_id)),
        )
        changed = cursor.rowcount > 0
        await cursor.close()
        await db.commit()
    return changed


async def get_recoverable_application_reviews() -> list[dict[str, Any]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """
            SELECT guild_id, id FROM community_applications
            WHERE status IN ('pending', 'reviewing')
              AND review_channel_id IS NOT NULL AND review_message_id IS NOT NULL
            ORDER BY id DESC LIMIT 500
            """
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def list_application_messages(guild_id: int, application_id: int, *, user_id: int | None = None) -> list[dict[str, Any]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT m.id, m.kind, m.body, m.created_at
               FROM community_application_messages m
               JOIN community_applications a ON a.id=m.application_id AND a.guild_id=m.guild_id
               WHERE m.guild_id=? AND m.application_id=? AND (? IS NULL OR a.user_id=?)
               ORDER BY m.id ASC LIMIT 20""",
            (int(guild_id), int(application_id), user_id, user_id),
        ) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def add_application_message(guild_id: int, application_id: int, actor_id: int, kind: str, body: str, *, prompt_id: int | None = None) -> bool:
    clean = str(body or "").strip()
    if kind not in {"request", "reply"} or not 1 <= len(clean) <= 500:
        raise ApplicationStoreError("اكتب رسالة بين حرف واحد و500 حرف.")
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT user_id, status FROM community_applications WHERE guild_id=? AND id=?",
                              (int(guild_id), int(application_id))) as cursor:
            application = await cursor.fetchone()
        if not application or application["status"] != "pending" or (kind == "reply" and int(application["user_id"]) != int(actor_id)):
            await db.rollback()
            return False
        async with db.execute("SELECT id,kind FROM community_application_messages WHERE guild_id=? AND application_id=? ORDER BY id DESC LIMIT 20",
                              (int(guild_id), int(application_id))) as cursor:
            messages = await cursor.fetchall()
        latest = messages[0]["kind"] if messages else None
        if prompt_id is not None and (not messages or messages[0]["id"] != prompt_id):
            await db.rollback()
            return False
        if len(messages) >= (19 if kind == "request" else 20) or (kind == "request" and latest == "request") or (kind == "reply" and latest != "request"):
            await db.rollback()
            return False
        await db.execute("INSERT INTO community_application_messages(guild_id, application_id, actor_id, kind, body) VALUES (?, ?, ?, ?, ?)",
                         (int(guild_id), int(application_id), int(actor_id), kind, clean))
        await db.commit()
    return True


async def confirm_application_payment(guild_id: int, application_id: int, reviewer_id: int) -> bool:
    """Manual verification only; no external funds are moved."""
    async with connect() as db:
        try:
            await db.execute("BEGIN IMMEDIATE")
            cursor = await db.execute(
                """UPDATE community_applications
                   SET payment_confirmed_by = ?, payment_confirmed_at = CURRENT_TIMESTAMP
                   WHERE guild_id = ? AND id = ? AND status = 'pending'
                     AND payment_reference != '' AND payment_confirmed_by IS NULL""",
                (int(reviewer_id), int(guild_id), int(application_id)),
            )
            changed = cursor.rowcount == 1
            await cursor.close()
            await db.commit()
        except aiosqlite.IntegrityError:
            await db.rollback()
            return False
    return changed


async def review_revision(db, guild_id, application_id):
    """Bind a review to its application, form, assigned staff and latest message.
    Votes are checked separately because the native vote precedes the final claim.
    """
    import hashlib
    async with db.execute("""
        SELECT a.*, f.*,
          (SELECT MAX(id) FROM community_application_messages WHERE guild_id=a.guild_id AND application_id=a.id),
          (SELECT reviewer_id FROM community_application_reviewer_assignments WHERE guild_id=a.guild_id AND application_id=a.id),
          (SELECT COUNT(*) FROM community_service_approval_votes WHERE guild_id=a.guild_id AND application_id=a.id)
        FROM community_applications a JOIN community_application_forms f ON f.guild_id=a.guild_id AND f.id=a.form_id
        WHERE a.guild_id=? AND a.id=?""", (guild_id, application_id)) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    return hashlib.sha256(repr(tuple(row[:-1])).encode()).hexdigest(), int(row[-1])


async def _verify_review(db, guild_id, application_id, expected):
    if expected is not None and await review_revision(db, guild_id, application_id) != expected:
        await db.rollback()
        raise ApplicationStoreError("تغيّرت بيانات التقديم. أعد المراجعة قبل اتخاذ القرار.")


async def register_approval_vote(guild_id: int, application_id: int, reviewer_id: int, *, expected=None) -> tuple[int, int]:
    """One vote per reviewer, serialized with the pending-state check."""
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await _verify_review(db, guild_id, application_id, expected)
        async with db.execute("SELECT * FROM community_applications WHERE guild_id=? AND id=?", (guild_id, application_id)) as cursor:
            row = await cursor.fetchone()
        if not row or row["status"] != "pending":
            await db.rollback()
            raise ApplicationStoreError("الطلب ليس بانتظار المراجعة.")
        if row["payment_reference"] and not row["payment_confirmed_by"]:
            await db.rollback()
            raise ApplicationStoreError("يلزم التحقق من الدفع أولاً.")
        async with db.execute("SELECT kind FROM community_application_messages WHERE guild_id=? AND application_id=? ORDER BY id DESC LIMIT 1", (guild_id, application_id)) as cursor:
            latest = await cursor.fetchone()
        if latest and latest["kind"] == "request":
            await db.rollback()
            raise ApplicationStoreError("انتظر رد العضو أولاً.")
        await db.execute("INSERT OR IGNORE INTO community_service_approval_votes(guild_id,application_id,reviewer_id) VALUES(?,?,?)",
                         (guild_id, application_id, reviewer_id))
        async with db.execute("SELECT COUNT(*) FROM community_service_approval_votes WHERE guild_id=? AND application_id=?", (guild_id, application_id)) as cursor:
            count = int((await cursor.fetchone())[0])
        await db.commit()
    return count, int(row["approvals_required"])


async def begin_application_review(
    guild_id: int, application_id: int, reviewer_id: int, *, expected=None
) -> bool:
    async with connect() as db:
        if expected is not None:
            await db.execute("BEGIN IMMEDIATE")
            await _verify_review(db, guild_id, application_id, expected)
        cursor = await db.execute(
            """
            UPDATE community_applications
            SET status = 'reviewing', reviewed_by = ?, review_started_at = CURRENT_TIMESTAMP
            WHERE guild_id = ? AND id = ?
              AND (
                status = 'pending'
                OR (status = 'reviewing' AND review_started_at <= datetime('now', '-5 minutes'))
              )
              AND NOT EXISTS (SELECT 1 FROM community_applications other WHERE other.guild_id=community_applications.guild_id
                  AND other.user_id=community_applications.user_id AND other.accepted_role_id_snapshot=community_applications.accepted_role_id_snapshot
                  AND other.role_expiry_status='running')
            """,
            (int(reviewer_id), int(guild_id), int(application_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def record_personal_role(guild_id: int, application_id: int, reviewer_id: int, role_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE community_applications SET personal_role_id=?
               WHERE guild_id=? AND id=? AND reviewed_by=? AND status='reviewing'
               AND service_kind_snapshot='personal_role' AND personal_role_id IS NULL""",
            (role_id, guild_id, application_id, reviewer_id),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
        return changed


async def finish_application_review(
    guild_id: int,
    application_id: int,
    reviewer_id: int,
    decision: str,
    note: str = "",
    *, role_added: bool = False,
) -> bool:
    normalized = str(decision or "").lower()
    if normalized not in {"approved", "rejected"}:
        raise ApplicationStoreError("قرار المراجعة غير صالح.")
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE community_applications
            SET status = ?, review_note = ?, reviewed_at = CURRENT_TIMESTAMP,
                role_expires_at = CASE WHEN ? = 'approved' AND duration_days_snapshot>0 THEN datetime('now','+'||duration_days_snapshot||' days') ELSE NULL END,
                role_expiry_status = CASE WHEN ? = 'approved' AND duration_days_snapshot>0 THEN CASE WHEN ? THEN 'pending' ELSE 'protected' END ELSE 'disabled' END,
                ticket_action_status = CASE WHEN ? = 'approved' AND ticket_category_snapshot != '' THEN 'pending' ELSE ticket_action_status END,
                review_started_at = NULL
            WHERE guild_id = ? AND id = ? AND status = 'reviewing' AND reviewed_by = ?
              AND (service_kind_snapshot != 'personal_role' OR personal_role_id IS NOT NULL OR status = 'reviewing' AND ? = 'rejected')
              AND (? = 'rejected' OR approvals_required <= 1 OR approvals_required <= (SELECT COUNT(*) FROM community_service_approval_votes v WHERE v.guild_id=community_applications.guild_id AND v.application_id=community_applications.id))
              AND (? = 'rejected' OR payment_reference = '' OR payment_confirmed_by IS NOT NULL)
              AND (? = 'rejected' OR COALESCE((SELECT kind FROM community_application_messages m WHERE m.guild_id=community_applications.guild_id AND m.application_id=community_applications.id ORDER BY m.id DESC LIMIT 1), '') != 'request')
            """,
            (normalized, str(note or "")[:1000], normalized, normalized, int(role_added), normalized, int(guild_id), int(application_id), int(reviewer_id), normalized, normalized, normalized, normalized),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        if changed and normalized=="approved":
            async with db.execute("SELECT approval_actions_json,ticket_category_snapshot FROM community_applications WHERE guild_id=? AND id=?", (guild_id,application_id)) as cur:
                actions_raw,ticket_category=await cur.fetchone()
            actions=normalize_approval_actions(json.loads(actions_raw) if actions_raw else None)
            for position,kind in enumerate(actions):
                if kind=="ticket" and not ticket_category:
                    continue
                await db.execute("INSERT INTO community_service_automation_steps(guild_id,application_id,position,kind) VALUES(?,?,?,?)",(guild_id,application_id,position,kind))
            if "dm" in actions:
                await db.execute("INSERT INTO community_service_automation_steps(guild_id,application_id,position,kind) VALUES(?,?,?,?)",(guild_id,application_id,len(actions),"rating"))
            if "ticket" not in actions:
                await db.execute("UPDATE community_applications SET ticket_action_status='disabled' WHERE guild_id=? AND id=?",(guild_id,application_id))
        await db.commit()
    if changed:
        await record_application_audit(
            guild_id, application_id, reviewer_id, "application_decision",
            {"decision": normalized, "review_note": str(note or "")[:1000]},
        )
    return changed


async def abort_application_review(
    guild_id: int, application_id: int, reviewer_id: int
) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """
            UPDATE community_applications
            SET status = 'pending', reviewed_by = NULL, review_started_at = NULL
            WHERE guild_id = ? AND id = ? AND status = 'reviewing' AND reviewed_by = ?
            """,
            (int(guild_id), int(application_id), int(reviewer_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed



async def record_application_audit(
    guild_id: int, application_id: int, actor_id: int, action: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an immutable, guild-scoped application workflow audit event."""
    try:
        async with connect() as db:
            await db.execute(
                """INSERT INTO community_application_audit
                   (guild_id, application_id, actor_id, action, details_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (int(guild_id), int(application_id), int(actor_id), str(action)[:60],
                 json.dumps(details or {}, ensure_ascii=False)[:8000]),
            )
            await db.commit()
    except Exception:
        # Audit persistence must never reverse or misreport a committed business action.
        logger.exception("Could not append application audit event for guild=%s application=%s", guild_id, application_id)


async def list_application_audit(guild_id: int, application_id: int, limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 100))
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT actor_id, action, details_json, created_at
               FROM community_application_audit
               WHERE guild_id = ? AND application_id = ?
               ORDER BY id DESC LIMIT ?""",
            (int(guild_id), int(application_id), safe_limit),
        ) as cursor:
            rows = await cursor.fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try:
            item["details"] = json.loads(item.pop("details_json") or "{}")
        except json.JSONDecodeError:
            item["details"] = {}
        result.append(item)
    return result


async def set_application_reviewer(
    guild_id: int, application_id: int, reviewer_id: int, assigned_by: int,
) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            """INSERT INTO community_application_reviewer_assignments
               (guild_id, application_id, reviewer_id, assigned_by)
               SELECT ?, ?, ?, ?
               WHERE EXISTS (
                   SELECT 1 FROM community_applications
                   WHERE guild_id = ? AND id = ? AND status IN ('pending', 'reviewing')
               )
               ON CONFLICT(guild_id, application_id) DO UPDATE SET
                   reviewer_id = excluded.reviewer_id,
                   assigned_by = excluded.assigned_by,
                   assigned_at = CURRENT_TIMESTAMP""",
            (int(guild_id), int(application_id), int(reviewer_id), int(assigned_by),
             int(guild_id), int(application_id)),
        )
        changed = cursor.rowcount > 0
        await cursor.close()
        await db.commit()
    if changed:
        await record_application_audit(
            guild_id, application_id, assigned_by, "reviewer_assigned",
            {"reviewer_id": int(reviewer_id)},
        )
    return changed


async def get_application_reviewer(guild_id: int, application_id: int) -> int | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT reviewer_id FROM community_application_reviewer_assignments
               WHERE guild_id = ? AND application_id = ?""",
            (int(guild_id), int(application_id)),
        ) as cursor:
            row = await cursor.fetchone()
    return int(row["reviewer_id"]) if row else None


async def score_community_application(
    guild_id: int, application_id: int, reviewer_id: int, score: int, feedback: str = "",
) -> bool:
    value = int(score)
    if not 1 <= value <= 5:
        raise ApplicationStoreError("التقييم يجب أن يكون من 1 إلى 5.")
    if len(str(feedback or "")) > 1000:
        raise ApplicationStoreError("الملاحظات تتجاوز 1000 حرف.")
    async with connect() as db:
        cursor = await db.execute(
            """INSERT INTO community_application_scores
               (guild_id, application_id, reviewer_id, score, feedback)
               SELECT ?, ?, ?, ?, ?
               WHERE EXISTS (
                   SELECT 1 FROM community_applications
                   WHERE guild_id = ? AND id = ? AND status IN ('pending', 'reviewing')
               )
               ON CONFLICT(guild_id, application_id, reviewer_id) DO UPDATE SET
                   score = excluded.score, feedback = excluded.feedback,
                   updated_at = CURRENT_TIMESTAMP""",
            (int(guild_id), int(application_id), int(reviewer_id), value,
             str(feedback or "").strip(), int(guild_id), int(application_id)),
        )
        changed = cursor.rowcount > 0
        await cursor.close()
        await db.commit()
    if changed:
        await record_application_audit(
            guild_id, application_id, reviewer_id, "application_scored",
            {"score": value},
        )
    return changed


async def list_application_scores(guild_id: int, application_id: int) -> list[dict[str, Any]]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT reviewer_id, score, feedback, updated_at
               FROM community_application_scores
               WHERE guild_id = ? AND application_id = ?
               ORDER BY updated_at DESC""",
            (int(guild_id), int(application_id)),
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def schedule_application_interview(
    guild_id: int, application_id: int, scheduled_at: str,
    created_by: int, location: str = "", notes: str = "",
) -> int:
    timestamp = str(scheduled_at or "").strip()
    if not timestamp or len(timestamp) > 40:
        raise ApplicationStoreError("موعد المقابلة غير صالح.")
    try:
        interview_time = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        raise ApplicationStoreError("استخدم موعداً بصيغة ISO-8601.") from None
    if interview_time.tzinfo is None or interview_time.utcoffset() is None:
        raise ApplicationStoreError("يجب تحديد المنطقة الزمنية لموعد المقابلة.")
    if interview_time <= datetime.now(timezone.utc):
        raise ApplicationStoreError("موعد المقابلة يجب أن يكون في المستقبل.")
    timestamp = interview_time.isoformat()
    if len(str(location or "")) > 200 or len(str(notes or "")) > 1000:
        raise ApplicationStoreError("تفاصيل المقابلة تتجاوز الحد المسموح.")
    async with connect() as db:
        cursor = await db.execute(
            """INSERT INTO community_application_interviews
               (guild_id, application_id, scheduled_at, location, notes, created_by)
               SELECT ?, ?, ?, ?, ?, ?
               WHERE EXISTS (
                   SELECT 1 FROM community_applications
                   WHERE guild_id = ? AND id = ? AND status IN ('pending', 'reviewing')
               )""",
            (int(guild_id), int(application_id), timestamp, str(location or "").strip(),
             str(notes or "").strip(), int(created_by), int(guild_id), int(application_id)),
        )
        interview_id = int(cursor.lastrowid or 0)
        await cursor.close()
        await db.commit()
    if interview_id:
        await record_application_audit(
            guild_id, application_id, created_by, "interview_scheduled",
            {"interview_id": interview_id, "scheduled_at": timestamp},
        )
        return interview_id
    raise ApplicationStoreError("لا يمكن جدولة مقابلة لطلب غير موجود أو تمت مراجعته.")


async def list_application_interviews(guild_id: int, application_id: int | None = None) -> list[dict[str, Any]]:
    query = """SELECT id, application_id, scheduled_at, location, notes, status,
                      created_by, created_at
               FROM community_application_interviews WHERE guild_id = ?"""
    params: list[Any] = [int(guild_id)]
    if application_id is not None:
        query += " AND application_id = ?"
        params.append(int(application_id))
    query += " ORDER BY scheduled_at ASC, id DESC LIMIT 100"
    async with connect(aiosqlite.Row) as db:
        async with db.execute(query, tuple(params)) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def update_application_interview_status(
    guild_id: int, interview_id: int, status: str, actor_id: int,
) -> bool:
    normalized = str(status or "").lower()
    if normalized not in {"completed", "cancelled"}:
        raise ApplicationStoreError("حالة المقابلة غير صالحة.")
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT application_id FROM community_application_interviews
               WHERE guild_id = ? AND id = ? AND status = 'scheduled'""",
            (int(guild_id), int(interview_id)),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return False
        application_id = int(row["application_id"])
        cursor = await db.execute(
            """UPDATE community_application_interviews SET status = ?
               WHERE guild_id = ? AND id = ? AND status = 'scheduled'""",
            (normalized, int(guild_id), int(interview_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    if changed:
        await record_application_audit(
            guild_id, application_id, actor_id, "interview_status_changed",
            {"status": normalized, "interview_id": int(interview_id)},
        )
    return changed


async def rate_service_experience(guild_id: int, application_id: int, user_id: int, stars: int, feedback: str = "") -> bool:
    if not 1 <= int(stars) <= 5 or len(str(feedback)) > 500:
        raise ApplicationStoreError("التقييم من 1 إلى 5 نجوم والملاحظة حتى 500 حرف.")
    async with connect() as db:
        cursor = await db.execute(
            """INSERT OR IGNORE INTO community_service_ratings(guild_id, application_id, user_id, stars, feedback)
               SELECT guild_id, id, user_id, ?, ? FROM community_applications
               WHERE guild_id=? AND id=? AND user_id=? AND status IN ('approved','rejected')""",
            (int(stars), str(feedback).strip(), int(guild_id), int(application_id), int(user_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def record_external_refund(guild_id: int, application_id: int, reviewer_id: int, reference: str) -> bool:
    reference = str(reference or "").strip()
    if not 1 <= len(reference) <= 200:
        raise ApplicationStoreError("أدخل مرجع عملية الاسترداد الخارجي.")
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE community_applications SET refund_reference=?, refunded_by=?, refunded_at=CURRENT_TIMESTAMP
               WHERE guild_id=? AND id=? AND status='rejected'
               AND payment_confirmed_by IS NOT NULL AND refunded_at IS NULL""",
            (reference, int(reviewer_id), int(guild_id), int(application_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def set_application_priority(guild_id: int, application_id: int, priority: int, *, expected=None) -> bool:
    if priority not in (0, 1, 2):
        raise ApplicationStoreError("الأولوية غير صالحة.")
    async with connect() as db:
        if expected is not None:
            await db.execute("BEGIN IMMEDIATE")
            await _verify_review(db, guild_id, application_id, expected)
        cursor = await db.execute("UPDATE community_applications SET priority=? WHERE guild_id=? AND id=? AND status='pending'",
                                  (priority, int(guild_id), int(application_id)))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def get_service_analytics(guild_id: int) -> dict[str, Any]:
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT COUNT(*) AS rating_count, AVG(stars) AS average_rating
            FROM community_service_ratings WHERE guild_id=?""", (int(guild_id),)) as cursor:
            ratings = dict(await cursor.fetchone())
        async with db.execute("""SELECT AVG((julianday(reviewed_at)-julianday(created_at))*24*60) AS average_minutes,
            SUM(CASE WHEN status IN ('pending','reviewing') AND sla_hours_snapshot>0
                AND (julianday('now')-julianday(created_at))*24>sla_hours_snapshot THEN 1 ELSE 0 END) AS overdue
            FROM community_applications WHERE guild_id=?""", (int(guild_id),)) as cursor:
            timing = dict(await cursor.fetchone())
        async with db.execute("""SELECT form_id, COALESCE(form_name_snapshot,'') AS name, COUNT(*) AS total
            FROM community_applications WHERE guild_id=? GROUP BY form_id ORDER BY total DESC LIMIT 20""", (int(guild_id),)) as cursor:
            popular = [dict(row) for row in await cursor.fetchall()]
        async with db.execute("""SELECT payment_snapshot_json, refunded_at FROM community_applications
            WHERE guild_id=? AND payment_confirmed_by IS NOT NULL""", (int(guild_id),)) as cursor:
            payments = await cursor.fetchall()
    totals = {}
    for row in payments:
        payment = json.loads(row["payment_snapshot_json"])
        if not payment.get("currency") or not payment.get("amount"):
            continue
        amount = Decimal(payment["amount"])
        currency = payment["currency"]
        entry = totals.setdefault(currency, {"confirmed": Decimal(0), "refunded": Decimal(0)})
        entry["confirmed"] += amount
        if row["refunded_at"]:
            entry["refunded"] += amount
    return {**ratings, **timing, "popular": popular, "payments": {key: {k: str(v) for k,v in value.items()} for key,value in totals.items()}}


async def get_application_statistics(guild_id: int) -> dict[str, int]:
    """Return exact all-time application counts for one guild."""
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT status, COUNT(*) AS total
               FROM community_applications WHERE guild_id = ?
               GROUP BY status""",
            (int(guild_id),),
        ) as cursor:
            rows = await cursor.fetchall()
    result = {"pending": 0, "reviewing": 0, "approved": 0, "rejected": 0}
    for row in rows:
        if row["status"] in result:
            result[row["status"]] = int(row["total"])
    return result


async def enqueue_service_delivery(guild_id, application_id, kind, event, score=None):
    if kind not in SERVICE_EVENT_DEFAULTS:
        raise ApplicationStoreError("نوع الإشعار غير صالح.")
    async with connect() as db:
        cursor = await db.execute("""INSERT INTO community_service_deliveries(guild_id,application_id,kind,event,score)
            SELECT guild_id,id,?,?,? FROM community_applications WHERE guild_id=? AND id=?""",
            (kind, str(event)[:100], score, int(guild_id), int(application_id)))
        delivery_id = cursor.lastrowid if cursor.rowcount == 1 else None
        await cursor.close()
        await db.commit()
    return delivery_id


async def claim_service_delivery(delivery_id):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute("""UPDATE community_service_deliveries SET status='sending',
            attempts=attempts+1, updated_at=CURRENT_TIMESTAMP WHERE id=?
            AND status IN ('pending','retry') AND attempts<5""", (int(delivery_id),))
        changed = cursor.rowcount == 1
        await cursor.close()
        if not changed:
            await db.rollback()
            return None
        async with db.execute("SELECT * FROM community_service_deliveries WHERE id=?", (int(delivery_id),)) as cursor:
            row = dict(await cursor.fetchone())
        await db.commit()
    return row


async def finish_service_delivery(delivery_id, status, error=""):
    if status not in {"sent", "retry", "uncertain", "skipped"}:
        raise ValueError("invalid delivery status")
    async with connect() as db:
        await db.execute("""UPDATE community_service_deliveries SET status=?,error=?,updated_at=CURRENT_TIMESTAMP
            WHERE id=? AND status='sending'""", (status, str(error)[:100], int(delivery_id)))
        await db.commit()


async def list_service_deliveries(guild_id=None, *, due=False, application_id=None):
    query = "SELECT * FROM community_service_deliveries WHERE 1=1"
    args = []
    if guild_id is not None:
        query += " AND guild_id=?"
        args.append(int(guild_id))
    if application_id is not None:
        query += " AND application_id=?"
        args.append(int(application_id))
    if due:
        query += " AND (status='pending' OR (status='retry' AND attempts<5 AND updated_at<=datetime('now','-2 minutes')))"
    query += " ORDER BY id " + ("ASC" if due else "DESC") + " LIMIT 100"
    async with connect(aiosqlite.Row) as db:
        async with db.execute(query, tuple(args)) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def reset_service_delivery(guild_id, delivery_id):
    async with connect() as db:
        cursor = await db.execute("""UPDATE community_service_deliveries SET status='pending',attempts=0,error='',updated_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND id=? AND status='retry'""", (int(guild_id), int(delivery_id)))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def is_service_blocked(guild_id, user_id):
    async with connect() as db:
        async with db.execute("SELECT 1 FROM community_service_blacklist WHERE guild_id=? AND user_id=?", (int(guild_id), int(user_id))) as cursor:
            return bool(await cursor.fetchone())


async def set_service_block(guild_id, user_id, actor_id, blocked, reason=""):
    async with connect() as db:
        if blocked:
            await db.execute("""INSERT INTO community_service_blacklist(guild_id,user_id,actor_id,reason)
                VALUES(?,?,?,?) ON CONFLICT(guild_id,user_id) DO UPDATE SET actor_id=excluded.actor_id,reason=excluded.reason""",
                (int(guild_id), int(user_id), int(actor_id), str(reason)[:500]))
        else:
            await db.execute("DELETE FROM community_service_blacklist WHERE guild_id=? AND user_id=?", (int(guild_id), int(user_id)))
        await db.commit()


async def list_service_blocks(guild_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT * FROM community_service_blacklist WHERE guild_id=? ORDER BY created_at DESC LIMIT 100", (int(guild_id),)) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def list_pending_ticket_actions(guild_id=None, application_id=None):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT id, guild_id FROM community_applications WHERE status='approved' AND ticket_action_status='pending' AND (NOT EXISTS(SELECT 1 FROM community_service_automation_steps x WHERE x.guild_id=community_applications.guild_id AND x.application_id=community_applications.id) OR EXISTS(SELECT 1 FROM community_service_automation_steps x WHERE x.guild_id=community_applications.guild_id AND x.application_id=community_applications.id AND x.kind='ticket' AND x.status IN ('waiting','failed'))) AND (? IS NULL OR guild_id=?) AND (? IS NULL OR id=?) ORDER BY id LIMIT 50", (guild_id,guild_id,application_id,application_id)) as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def claim_ticket_action(guild_id, application_id):
    async with connect() as db:
        cursor = await db.execute("UPDATE community_applications SET ticket_action_status='running',ticket_action_started_at=CURRENT_TIMESTAMP WHERE guild_id=? AND id=? AND status='approved' AND ticket_action_status='pending' AND (NOT EXISTS(SELECT 1 FROM community_service_automation_steps x WHERE x.guild_id=community_applications.guild_id AND x.application_id=community_applications.id) OR EXISTS(SELECT 1 FROM community_service_automation_steps x WHERE x.guild_id=community_applications.guild_id AND x.application_id=community_applications.id AND x.kind='ticket' AND x.status IN ('waiting','failed')))", (guild_id, application_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def finish_ticket_action(guild_id, application_id, status, ticket_id=None, error=""):
    if status not in {"done", "failed", "uncertain"}:
        raise ValueError("invalid action status")
    async with connect() as db:
        await db.execute("UPDATE community_applications SET ticket_action_status=?,ticket_action_id=?,ticket_action_error=? WHERE guild_id=? AND id=? AND ticket_action_status='running'", (status, ticket_id, str(error)[:100], guild_id, application_id))
        await db.commit()


async def retry_ticket_action(guild_id, application_id):
    async with connect() as db:
        cursor = await db.execute("UPDATE community_applications SET ticket_action_status='pending',ticket_action_error='' WHERE guild_id=? AND id=? AND status='approved' AND ticket_action_status='failed'", (guild_id, application_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def claim_application_for_reviewer(guild_id, application_id, reviewer_id, *, expected=None):
    async with connect() as db:
        if expected is not None:
            await db.execute("BEGIN IMMEDIATE")
            await _verify_review(db, guild_id, application_id, expected)
        cursor = await db.execute("""INSERT OR IGNORE INTO community_application_reviewer_assignments
            (guild_id,application_id,reviewer_id,assigned_by)
            SELECT guild_id,id,?,? FROM community_applications WHERE guild_id=? AND id=? AND status='pending'""",
            (reviewer_id, reviewer_id, guild_id, application_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    if changed:
        await record_application_audit(guild_id, application_id, reviewer_id, "reviewer_claimed", {})
    return changed


async def queue_overdue_service_alerts():
    """Atomically record one SLA alert and enqueue it per pending request."""
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""SELECT guild_id,id FROM community_applications
            WHERE status IN ('pending','reviewing') AND sla_hours_snapshot>0 AND sla_alerted_at IS NULL
            AND (julianday('now')-julianday(created_at))*24>=sla_hours_snapshot LIMIT 100""") as cursor:
            rows = await cursor.fetchall()
        for row in rows:
            await db.execute("""INSERT INTO community_service_deliveries(guild_id,application_id,kind,event)
                VALUES(?,?,'operations','تجاوز الوقت المستهدف للمراجعة')""", (row["guild_id"],row["id"]))
            await db.execute("UPDATE community_applications SET sla_alerted_at=CURRENT_TIMESTAMP WHERE guild_id=? AND id=?", (row["guild_id"],row["id"]))
        await db.commit()
    return len(rows)


async def cancel_free_application(guild_id, application_id, user_id):
    """Only cancel an unclaimed, unpaid request; paid orders require staff handling."""
    async with connect() as db:
        cursor = await db.execute("""UPDATE community_applications
            SET status='rejected',cancelled_at=CURRENT_TIMESTAMP,reviewed_at=CURRENT_TIMESTAMP
            WHERE guild_id=? AND id=? AND user_id=? AND status='pending'
            AND payment_reference='' AND NOT EXISTS(SELECT 1 FROM community_application_reviewer_assignments r
                WHERE r.guild_id=community_applications.guild_id AND r.application_id=community_applications.id)
            AND NOT EXISTS(SELECT 1 FROM community_service_approval_votes v
                WHERE v.guild_id=community_applications.guild_id AND v.application_id=community_applications.id)""",
            (guild_id,application_id,user_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    if changed:
        await record_application_audit(guild_id,application_id,user_id,"member_cancelled",{})
    return changed


async def submit_service_appeal(guild_id, application_id, user_id, reason):
    reason = str(reason or "").strip()
    if not 1 <= len(reason) <= 500:
        raise ApplicationStoreError("سبب الاعتراض من حرف واحد إلى 500 حرف.")
    async with connect() as db:
        cursor = await db.execute("""INSERT OR IGNORE INTO community_service_appeals
            (guild_id,application_id,user_id,reason)
            SELECT guild_id,id,user_id,? FROM community_applications
            WHERE guild_id=? AND id=? AND user_id=? AND status='rejected' AND cancelled_at IS NULL AND refunded_at IS NULL""",
            (reason,guild_id,application_id,user_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def resolve_service_appeal(guild_id, application_id, reviewer_id, reopen):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""SELECT a.* FROM community_applications a
            JOIN community_service_appeals p ON p.guild_id=a.guild_id AND p.application_id=a.id
            WHERE a.guild_id=? AND a.id=? AND a.status='rejected' AND p.status='pending'""",
            (guild_id,application_id)) as cursor:
            app = await cursor.fetchone()
        if not app:
            await db.rollback()
            return False
        if reopen:
            async with db.execute("SELECT * FROM community_application_forms WHERE guild_id=? AND id=? AND enabled=1",
                                  (guild_id,app["form_id"])) as cursor:
                form = _decode_form(await cursor.fetchone())
            if not form or form["service"]["availability"] != "open" or app["refunded_at"] or app["cancelled_at"]:
                await db.rollback()
                return False
            async with db.execute("SELECT COUNT(*) FROM community_applications WHERE guild_id=? AND form_id=? AND user_id=? AND status IN ('pending','reviewing')",
                                  (guild_id,app["form_id"],app["user_id"])) as cursor:
                if int((await cursor.fetchone())[0]) >= int(form["max_pending_per_user"]):
                    await db.rollback()
                    return False
            if form["service"]["capacity"]:
                async with db.execute("SELECT COUNT(*) FROM community_applications WHERE guild_id=? AND form_id=? AND status IN ('pending','reviewing','approved')",
                                      (guild_id,app["form_id"])) as cursor:
                    if int((await cursor.fetchone())[0]) >= form["service"]["capacity"]:
                        await db.rollback()
                        return False
            await db.execute("""UPDATE community_applications SET status='pending',reviewed_by=NULL,reviewed_at=NULL,
                review_started_at=NULL,review_note='',review_message_id=NULL,sla_alerted_at=NULL
                WHERE guild_id=? AND id=?""",(guild_id,application_id))
            await db.execute("DELETE FROM community_service_approval_votes WHERE guild_id=? AND application_id=?",(guild_id,application_id))
            await db.execute("DELETE FROM community_application_reviewer_assignments WHERE guild_id=? AND application_id=?",(guild_id,application_id))
        await db.execute("UPDATE community_service_appeals SET status=?,resolved_by=?,resolved_at=CURRENT_TIMESTAMP WHERE guild_id=? AND application_id=?",
                         ("reopened" if reopen else "denied",reviewer_id,guild_id,application_id))
        await db.commit()
    await record_application_audit(guild_id,application_id,reviewer_id,"appeal_reopened" if reopen else "appeal_denied",{})
    return True


async def list_due_role_expiries():
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT a.id,a.guild_id FROM community_applications a
            WHERE a.status='approved' AND a.role_expiry_status='pending' AND a.role_expires_at<=CURRENT_TIMESTAMP
            AND NOT EXISTS (SELECT 1 FROM community_applications b WHERE b.guild_id=a.guild_id AND b.user_id=a.user_id
                AND b.accepted_role_id_snapshot=a.accepted_role_id_snapshot AND b.id!=a.id
                AND (b.status='reviewing' OR (b.status='approved' AND b.role_expires_at>CURRENT_TIMESTAMP)))
            ORDER BY a.role_expires_at LIMIT 100""") as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def claim_role_expiry(guild_id, application_id):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT * FROM community_applications WHERE guild_id=? AND id=? AND role_expiry_status='pending' AND role_expires_at<=CURRENT_TIMESTAMP", (guild_id,application_id)) as cursor:
            row = await cursor.fetchone()
        if not row:
            await db.rollback()
            return None
        async with db.execute("""SELECT 1 FROM community_applications WHERE guild_id=? AND user_id=? AND accepted_role_id_snapshot=?
                AND id!=? AND (status='reviewing' OR (status='approved' AND role_expires_at>CURRENT_TIMESTAMP)) LIMIT 1""",
                (guild_id,row["user_id"],row["accepted_role_id_snapshot"],application_id)) as cursor:
            if await cursor.fetchone():
                await db.rollback()
                return None
        async with db.execute("""SELECT 1 FROM community_applications WHERE guild_id=? AND user_id=? AND accepted_role_id_snapshot=?
                AND id!=? AND status='approved' AND duration_days_snapshot=0 LIMIT 1""",
                (guild_id,row["user_id"],row["accepted_role_id_snapshot"],application_id)) as cursor:
            permanent = bool(await cursor.fetchone())
        await db.execute("UPDATE community_applications SET role_expiry_status=? WHERE guild_id=? AND id=?",
                         ("protected" if permanent else "running",guild_id,application_id))
        await db.commit()
        return None if permanent else dict(row)


async def finish_role_expiry(guild_id, application_id, status):
    if status not in {"expired","failed","protected","uncertain"}:
        raise ValueError("invalid expiry status")
    async with connect() as db:
        await db.execute("UPDATE community_applications SET role_expiry_status=? WHERE guild_id=? AND id=? AND role_expiry_status='running'",
                         (status,guild_id,application_id))
        await db.commit()


async def retry_role_expiry(guild_id, application_id):
    async with connect() as db:
        cursor = await db.execute("UPDATE community_applications SET role_expiry_status='pending' WHERE guild_id=? AND id=? AND role_expiry_status='failed'",
                                  (guild_id,application_id))
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


async def save_service_media(guild_id, asset_id, mime, data):
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT 1 FROM community_service_media WHERE guild_id=? AND asset_id=?", (guild_id,asset_id)) as cursor:
            if await cursor.fetchone():
                await db.rollback()
                return
        async with db.execute("SELECT COUNT(*),COALESCE(SUM(length(data)),0) FROM community_service_media WHERE guild_id=?", (guild_id,)) as cursor:
            count, size = await cursor.fetchone()
        if count >= 100 or size+len(data)>64*1024*1024:
            await db.rollback()
            raise ApplicationStoreError("تم بلوغ مساحة تخزين صور الخدمات.")
        await db.execute("INSERT INTO community_service_media(guild_id,asset_id,mime,data) VALUES(?,?,?,?)", (guild_id,asset_id,mime,data))
        await db.commit()


async def load_service_media(guild_id, asset_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("SELECT mime,data FROM community_service_media WHERE guild_id=? AND asset_id=?", (guild_id,asset_id)) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


async def _settings_snapshot(db,guild_id,form_id):
    async with db.execute("""SELECT name,description,review_channel_id,accepted_role_id,cooldown_hours,
        questions_json,service_json,enabled FROM community_application_forms WHERE guild_id=? AND id=?""",
        (guild_id,form_id)) as cursor:
        row=await cursor.fetchone()
    if row is None:
        return None
    return {"name":row[0],"description":row[1],"review_channel_id":str(row[2]),
            "accepted_role_id":str(row[3]) if row[3] is not None else None,"cooldown_hours":row[4],
            "questions":json.loads(row[5]),"service":json.loads(row[6] or "{}"),"enabled":bool(row[7])}


async def _append_settings_audit(db,guild_id,form_id,actor_id,action,before):
    after=await _settings_snapshot(db,guild_id,form_id)
    if before==after:
        return
    await db.execute("""INSERT INTO community_service_settings_audit(guild_id,form_id,actor_id,action,before_json,after_json)
        VALUES(?,?,?,?,?,?)""",(guild_id,form_id,actor_id,action,json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))


async def list_service_settings_audit(guild_id,form_id=None):
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT * FROM community_service_settings_audit WHERE guild_id=?
            AND (? IS NULL OR form_id=?) ORDER BY id DESC LIMIT 50""",(guild_id,form_id,form_id)) as cursor:
            rows=await cursor.fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        item["actor_id"]=str(item["actor_id"]) if item["actor_id"] is not None else None
        item["before"]=json.loads(item.pop("before_json"))
        item["after"]=json.loads(item.pop("after_json"))
        result.append(item)
    return result


async def list_unassigned_service_requests():
    async with connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT a.guild_id,a.id FROM community_applications a
            JOIN community_application_forms f ON f.guild_id=a.guild_id AND f.id=a.form_id
            WHERE a.status='pending' AND f.enabled=1 AND json_extract(f.service_json,'$.auto_assign')=1
            AND NOT EXISTS(SELECT 1 FROM community_application_reviewer_assignments r WHERE r.guild_id=a.guild_id AND r.application_id=a.id)
            ORDER BY a.id LIMIT 100""") as cursor:
            return [dict(row) for row in await cursor.fetchall()]


async def auto_assign_service_request(guild_id, application_id, candidates):
    ids=sorted(set(int(value) for value in candidates))
    if not ids:
        return None
    async with connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("""SELECT a.user_id FROM community_applications a
            JOIN community_application_forms f ON f.guild_id=a.guild_id AND f.id=a.form_id
            WHERE a.guild_id=? AND a.id=? AND a.status='pending' AND f.enabled=1
            AND json_extract(f.service_json,'$.auto_assign')=1
            AND NOT EXISTS(SELECT 1 FROM community_application_reviewer_assignments r WHERE r.guild_id=a.guild_id AND r.application_id=a.id)""",(guild_id,application_id)) as cursor:
            row=await cursor.fetchone()
        if not row:
            await db.rollback()
            return None
        ids=[value for value in ids if value!=int(row[0])]
        if not ids:
            await db.rollback()
            return None
        async with db.execute("""SELECT r.reviewer_id,
            SUM(CASE WHEN a.status IN ('pending','reviewing') THEN 1 ELSE 0 END),MAX(r.assigned_at)
            FROM community_application_reviewer_assignments r
            JOIN community_applications a ON a.guild_id=r.guild_id AND a.id=r.application_id
            WHERE r.guild_id=? GROUP BY r.reviewer_id""",(guild_id,)) as cursor:
            loads={int(r[0]):(int(r[1]),r[2] or "") for r in await cursor.fetchall()}
        reviewer=min(ids,key=lambda value:(*loads.get(value,(0,"")),value))
        await db.execute("""INSERT INTO community_application_reviewer_assignments
            (guild_id,application_id,reviewer_id,assigned_by) VALUES(?,?,?,?)""",(guild_id,application_id,reviewer,0))
        await db.execute("""INSERT INTO community_application_audit(guild_id,application_id,actor_id,action,details_json)
            VALUES(?,?,0,'reviewer_auto_assigned',?)""",(guild_id,application_id,json.dumps({"reviewer_id":str(reviewer)})))
        await db.commit()
    return reviewer


async def advance_approval_automation(guild_id=None, application_id=None):
    """Persist the next step and its delivery together; never replay ambiguous sends."""
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        await db.execute("""UPDATE community_service_deliveries SET status='uncertain',error='stale_send',updated_at=CURRENT_TIMESTAMP
            WHERE status='sending' AND updated_at<datetime('now','-10 minutes')""")
        await db.execute("""UPDATE community_applications SET ticket_action_status='uncertain',ticket_action_error='stale_ticket_action'
            WHERE ticket_action_status='running' AND ticket_action_started_at<datetime('now','-10 minutes')""")
        async with db.execute("""SELECT p.*,a.ticket_action_status FROM community_service_automation_steps p
            JOIN community_applications a ON a.guild_id=p.guild_id AND a.id=p.application_id
            WHERE a.status='approved' AND p.status IN ('pending','waiting')
              AND NOT EXISTS(SELECT 1 FROM community_service_automation_steps q WHERE q.guild_id=p.guild_id AND q.application_id=p.application_id
                AND q.position<p.position AND q.status IN ('pending','waiting'))
              AND (? IS NULL OR p.guild_id=?) AND (? IS NULL OR p.application_id=?)
            ORDER BY p.updated_at,p.application_id LIMIT 100""", (guild_id,guild_id,application_id,application_id)) as cursor:
            rows=await cursor.fetchall()
        changed_steps = 0
        for row in rows:
            status,delivery_id=row["status"],row["delivery_id"]
            if row["kind"]=="ticket":
                status={"done":"done","failed":"failed","uncertain":"uncertain","disabled":"skipped"}.get(row["ticket_action_status"],"waiting")
            elif status=="pending":
                kind={"announce":"approved","operations":"operations","dm":"dm_approved","rating":"dm_rating"}[row["kind"]]
                cur=await db.execute("INSERT INTO community_service_deliveries(guild_id,application_id,kind,event) VALUES(?,?,?,'قبول الطلب')",
                                    (row["guild_id"],row["application_id"],kind))
                delivery_id=cur.lastrowid
                await cur.close()
                status="waiting"
            else:
                async with db.execute("SELECT status,attempts FROM community_service_deliveries WHERE id=? AND guild_id=? AND application_id=?",
                                      (delivery_id,row["guild_id"],row["application_id"])) as cur:
                    delivery=await cur.fetchone()
                if not delivery or (delivery["status"]=="retry" and delivery["attempts"]>=5):
                    status="failed"
                else:
                    status={"sent":"done","skipped":"skipped","uncertain":"uncertain","retry":"retrying"}.get(delivery["status"],"waiting")
            if status!=row["status"] or delivery_id!=row["delivery_id"]:
                changed_steps += 1
                await db.execute("""UPDATE community_service_automation_steps SET status=?,delivery_id=?,updated_at=CURRENT_TIMESTAMP
                    WHERE guild_id=? AND application_id=? AND position=?""",(status,delivery_id,row["guild_id"],row["application_id"],row["position"]))
        # Manual retries do not replay other steps, but their eventual outcome is reflected.
        await db.execute("""UPDATE community_service_automation_steps SET status=CASE
            WHEN (SELECT status FROM community_service_deliveries d WHERE d.id=delivery_id)='sent' THEN 'done'
            WHEN (SELECT status FROM community_service_deliveries d WHERE d.id=delivery_id)='skipped' THEN 'skipped' ELSE 'uncertain' END
            WHERE status IN ('failed','retrying') AND delivery_id IN (SELECT id FROM community_service_deliveries WHERE status IN ('sent','skipped','uncertain'))""")
        await db.execute("""UPDATE community_service_automation_steps SET status='failed' WHERE status='retrying' AND delivery_id IN (SELECT id FROM community_service_deliveries WHERE status='retry' AND attempts>=5)""")
        await db.execute("""UPDATE community_service_automation_steps SET status=(SELECT ticket_action_status FROM community_applications a
            WHERE a.guild_id=community_service_automation_steps.guild_id AND a.id=community_service_automation_steps.application_id)
            WHERE kind='ticket' AND status='failed' AND EXISTS(SELECT 1 FROM community_applications a WHERE a.guild_id=community_service_automation_steps.guild_id AND a.id=community_service_automation_steps.application_id AND a.ticket_action_status IN ('done','uncertain'))""")
        await db.commit()
    return changed_steps if application_id is not None else len(rows)
