"""Authenticated public storefront for PRIME profile-card cosmetics."""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import secrets
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import aiosqlite
from aiohttp import web

import database
import profile_store_db
import folio_store
import folio_studio
from profile_card_service import build_profile_card_data

logger = logging.getLogger("PrimeProfileStore")
ROOT = Path(__file__).resolve().parent
DASHBOARD_DIR = ROOT / "dashboard"
SESSION_COOKIE = "prime_profile_store"
CSRF_COOKIE = "prime_profile_csrf"
MAX_REQUEST_BODY = 16 * 1024

_registered = False
_preview_last_render: dict[str, float] = {}
_SINGLE_SLOT_COLUMNS = {
    "background": "background_item_id",
    "card_color": "color_item_id",
    "card_template": "template_item_id",
    "flag": "flag_item_id",
}
_BADGE_SLOTS = tuple(f"badge_{index}" for index in range(1, 6))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _digest(value: str) -> str:
    return profile_store_db.hash_session_token(value)


def _json_object(value) -> dict:
    try:
        parsed = json.loads(value or "{}") if isinstance(value, str) else value
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _safe_https_url(value) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value.strip())
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.netloc or parsed.username or parsed.password:
        return None
    return value.strip()


def _public_item(row, *, owned: bool, equipped: bool) -> dict:
    item = dict(row)
    style = _json_object(item.pop("style_json", "{}"))
    metadata = _json_object(item.pop("metadata_json", "{}"))
    asset_path = item.pop("asset_path", None)
    asset_url = _safe_https_url(item.pop("asset_url", None))
    item.pop("created_by", None)
    item.pop("created_at", None)
    item.pop("updated_at", None)
    item.pop("deleted_at", None)
    item["item_id"] = int(item["item_id"])
    item["base_price"] = max(0, int(item.get("price") or 0))
    item["is_on_sale"] = profile_store_db.catalog_item_is_on_sale(item)
    item["price"] = profile_store_db.effective_catalog_price(item)
    item["sort_order"] = int(item.get("sort_order") or 0)
    item["is_featured"] = bool(item.get("is_featured"))
    item["owned"] = bool(owned)
    item["equipped"] = bool(equipped)
    item["style"] = style
    item["metadata"] = metadata
    item["asset"] = f"/api/profile-store/assets/{item['item_id']}" if asset_path else asset_url
    item["has_asset"] = bool(asset_path or asset_url)
    return item


def _origin_matches(request) -> bool:
    origin = request.headers.get("Origin", "")
    if not origin:
        return False
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    forwarded_host = request.headers.get("X-Forwarded-Host", "")
    host = (forwarded_host.split(",", 1)[0].strip() if forwarded_host else request.host).lower()
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "")
    scheme = (forwarded_proto.split(",", 1)[0].strip().lower() if forwarded_proto else request.scheme.lower())
    return (
        parsed.scheme.lower() == scheme
        and parsed.netloc.lower() == host
        and parsed.path in ("", "/")
        and not parsed.query
        and not parsed.fragment
    )


def _is_secure_request(request) -> bool:
    forwarded = request.headers.get("X-Forwarded-Proto", "")
    if forwarded:
        return forwarded.split(",", 1)[0].strip().lower() == "https"
    return bool(request.secure)


def _error(status: int, code: str, message: str | None = None) -> web.Response:
    payload = {"error": code}
    if message:
        payload["message"] = message
    return web.json_response(payload, status=status, headers={"Cache-Control": "no-store"})


async def _load_session(request):
    raw = request.cookies.get(SESSION_COOKIE, "")
    if not isinstance(raw, str) or not raw or len(raw) > 512:
        return None
    now = _now_iso()
    async with database.connect(aiosqlite.Row) as db:
        async with db.execute(
            """
            SELECT session_hash, csrf_hash, guild_id, user_id, created_at, expires_at
            FROM profile_store_web_sessions
            WHERE session_hash = ? AND expires_at > ? AND revoked_at IS NULL
            """,
            (_digest(raw), now),
        ) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


async def _authorize_request(request, *, write: bool = False):
    session = await _load_session(request)
    if not session:
        return None, _error(401, "store_session_expired", "افتح المتجر من أمر /profile داخل Discord لإنشاء رابط جديد.")

    if write:
        csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
        csrf_header = request.headers.get("X-CSRF-Token", "")
        if (
            not csrf_cookie
            or not csrf_header
            or not secrets.compare_digest(csrf_cookie, csrf_header)
            or not secrets.compare_digest(_digest(csrf_cookie), session["csrf_hash"])
            or not _origin_matches(request)
        ):
            return None, _error(403, "csrf", "تعذر تأكيد الطلب الآمن. حدّث الصفحة ثم حاول مجدداً.")

    async with database.connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT enabled FROM profile_store_settings WHERE settings_id = 1"
        ) as cursor:
            settings = await cursor.fetchone()
    if settings and not int(settings["enabled"]):
        return None, _error(423, "store_disabled", "متجر AIGES متوقف مؤقتاً.")
    return session, None


async def _exchange_link_token(request, raw_token: str):
    if not raw_token or len(raw_token) > 512:
        return None
    now = _now_iso()
    cookie_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    token_hash = _digest(raw_token)
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """
                SELECT session_id, guild_id, user_id, expires_at
                FROM profile_store_sessions
                WHERE token_hash = ? AND consumed_at IS NULL
                  AND revoked_at IS NULL AND expires_at > ?
                """,
                (token_hash, now),
            ) as cursor:
                source = await cursor.fetchone()
            if not source:
                await db.rollback()
                return None

            async with db.execute(
                "SELECT enabled FROM profile_store_settings WHERE settings_id = 1"
            ) as cursor:
                settings = await cursor.fetchone()
            if settings and not int(settings["enabled"]):
                await db.rollback()
                return "disabled"

            cursor = await db.execute(
                """
                UPDATE profile_store_sessions SET consumed_at = ?
                WHERE session_id = ? AND consumed_at IS NULL AND revoked_at IS NULL
                """,
                (now, int(source["session_id"])),
            )
            if cursor.rowcount != 1:
                await db.rollback()
                return None

            await db.execute(
                "DELETE FROM profile_store_web_sessions WHERE expires_at <= ? OR revoked_at IS NOT NULL",
                (now,),
            )
            await db.execute(
                """
                INSERT INTO profile_store_web_sessions
                    (session_hash, csrf_hash, guild_id, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    _digest(cookie_token), _digest(csrf_token),
                    int(source["guild_id"]), int(source["user_id"]),
                    now, source["expires_at"],
                ),
            )
            await db.commit()
            expires_at = datetime.fromisoformat(str(source["expires_at"]).replace("Z", "+00:00"))
            seconds = max(1, min(900, int((expires_at - datetime.now(timezone.utc)).total_seconds())))
            return cookie_token, csrf_token, seconds
        except BaseException:
            await db.rollback()
            raise


async def _store_state(request, session) -> dict:
    guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
    async with database.connect(aiosqlite.Row) as db:
        # Never create an economy user while merely opening the store: the legacy
        # users table defaults new wallets to 100 coins, which would mint currency.
        await db.execute(
            """
            INSERT OR IGNORE INTO user_profile_gem_wallets (guild_id, user_id, balance)
            VALUES (?, ?, 0)
            """,
            (guild_id, user_id),
        )
        async with db.execute(
            "SELECT balance, bank FROM users WHERE user_id = ? AND guild_id = ?",
            (user_id, guild_id),
        ) as cursor:
            wallet_row = await cursor.fetchone()
        wallet_data = dict(wallet_row) if wallet_row else {"balance": 0, "bank": 0}
        async with db.execute(
            "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cursor:
            gem_row = await cursor.fetchone()
        gem_data = dict(gem_row) if gem_row else {"balance": 0}

        async with db.execute(
            """
            SELECT i.*,
                   CASE WHEN inv.item_id IS NULL THEN 0 ELSE 1 END AS is_owned
            FROM profile_store_items AS i
            LEFT JOIN user_profile_inventory AS inv
              ON inv.guild_id = ? AND inv.user_id = ? AND inv.item_id = i.item_id
            WHERE i.is_active = 1 AND i.deleted_at IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM profile_store_categories AS parent
                  WHERE parent.parent_id IS NULL
                    AND parent.name = i.category COLLATE NOCASE
                    AND parent.is_active = 0
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM profile_store_categories AS child
                  JOIN profile_store_categories AS parent
                    ON parent.category_id = child.parent_id
                  WHERE child.name = i.subcategory COLLATE NOCASE
                    AND parent.name = i.category COLLATE NOCASE
                    AND child.is_active = 0
              )
            ORDER BY i.sort_order ASC, i.is_featured DESC, i.item_type ASC, i.price ASC, i.item_id ASC
            """,
            (guild_id, user_id),
        ) as cursor:
            rows = await cursor.fetchall()

        async with db.execute(
            """
            SELECT background_item_id, template_item_id, color_item_id, flag_item_id
            FROM user_profile_card_settings WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        ) as cursor:
            settings_row = await cursor.fetchone()
        async with db.execute(
            """
            SELECT category_id, name, parent_id, sort_order
            FROM profile_store_categories
            WHERE is_active = 1
            ORDER BY COALESCE(parent_id, 0), sort_order, category_id
            """
        ) as cursor:
            category_rows = await cursor.fetchall()
        studio = await folio_store.library(db, guild_id, user_id)
        settings = dict(settings_row) if settings_row else {}
        async with db.execute(
            """
            SELECT item_id, slot_key FROM user_profile_equipped_items
            WHERE guild_id = ? AND user_id = ?
            """,
            (guild_id, user_id),
        ) as cursor:
            equipped_rows = await cursor.fetchall()
        equipped_ids = {int(row["item_id"]) for row in equipped_rows}
        equipped_slots = {str(row["slot_key"]): int(row["item_id"]) for row in equipped_rows}
        await db.commit()

    for column in ("background_item_id", "template_item_id", "color_item_id", "flag_item_id"):
        if settings.get(column):
            equipped_ids.add(int(settings[column]))

    catalog = []
    for row in rows:
        item = dict(row)
        owned = bool(item.pop("is_owned", 0))
        catalog.append(_public_item(item, owned=owned, equipped=int(item["item_id"]) in equipped_ids))

    async with database.connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT custom_upload_enabled, custom_upload_price, custom_upload_currency, max_custom_upload_bytes FROM profile_store_settings WHERE settings_id = 1"
        ) as cursor:
            custom_settings_row = await cursor.fetchone()
        async with db.execute(
            "SELECT asset_path, width, height, display_enabled FROM user_profile_custom_backgrounds WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cursor:
            custom_background_row = await cursor.fetchone()
        async with db.execute(
            "SELECT asset_path, width, height FROM user_profile_custom_avatars WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        ) as cursor:
            custom_avatar_row = await cursor.fetchone()
    if custom_background_row and not _resolve_asset_path(custom_background_row["asset_path"]):
        custom_background_row = None
    if custom_avatar_row and not _resolve_asset_path(custom_avatar_row["asset_path"]):
        custom_avatar_row = None
    custom_settings = dict(custom_settings_row) if custom_settings_row else {
        "custom_upload_enabled": 1,
        "custom_upload_price": 0,
        "custom_upload_currency": "moon",
        "max_custom_upload_bytes": profile_store_db.DEFAULT_MAX_UPLOAD_BYTES,
    }
    custom_upload_state = {
        "enabled": bool(custom_settings.get("custom_upload_enabled")),
        "price": max(0, int(custom_settings.get("custom_upload_price") or 0)),
        "currency": str(custom_settings.get("custom_upload_currency") or "moon"),
        "max_bytes": max(1024, min(5 * 1024 * 1024, int(custom_settings.get("max_custom_upload_bytes") or profile_store_db.DEFAULT_MAX_UPLOAD_BYTES))),
        "has_background": bool(custom_background_row),
        "show_background": bool(custom_background_row and custom_background_row["display_enabled"]),
        "width": int(custom_background_row["width"]) if custom_background_row else None,
        "height": int(custom_background_row["height"]) if custom_background_row else None,
        "has_avatar": bool(custom_avatar_row),
        "avatar_width": int(custom_avatar_row["width"]) if custom_avatar_row else None,
        "avatar_height": int(custom_avatar_row["height"]) if custom_avatar_row else None,
        "avatar_url": ("/api/profile-store/custom-avatar/image?v=" + Path(str(custom_avatar_row["asset_path"])).stem) if custom_avatar_row else None,
    }

    bot = request.app.get("bot") if hasattr(request, "app") else None
    guild = None
    member = None
    user = None
    try:
        guild = bot.get_guild(guild_id) if bot else None
        member = guild.get_member(user_id) if guild else None
        user = member or (bot.get_user(user_id) if bot else None)
    except Exception:
        logger.debug("Could not resolve cached Discord identity for the PRIME storefront")
    avatar_url = None
    if user:
        try:
            avatar_url = str(user.display_avatar.url)
        except Exception:
            avatar_url = None
    if not _safe_https_url(avatar_url) or not urlsplit(avatar_url).hostname in {"cdn.discordapp.com", "media.discordapp.net"}:
        avatar_url = "https://cdn.discordapp.com/embed/avatars/0.png"

    return {
        "brand": "AIGES",
        "guild": {"id": str(guild_id), "name": str(getattr(guild, "name", None) or "سيرفر Discord")},
        "user": {
            "id": str(user_id),
            "name": str(getattr(member, "display_name", None) or getattr(user, "name", None) or "عضو AIGES"),
            "username": str(getattr(user, "name", None) or user_id),
            "avatar_url": avatar_url,
            "expires_at": session["expires_at"],
        },
        "wallet": {
            "coins": int(wallet_data.get("balance") or 0),
            "bank": int(wallet_data.get("bank") or 0),
            "gems": int(gem_data.get("balance") or 0),
        },
        "equipped": {
            "background_item_id": settings.get("background_item_id"),
            "template_item_id": settings.get("template_item_id"),
            "color_item_id": settings.get("color_item_id"),
            "flag_item_id": settings.get("flag_item_id"),
            "slots": equipped_slots,
        },
        "categories": [
            {
                "category_id": int(row["category_id"]),
                "name": str(row["name"]),
                "parent_id": int(row["parent_id"]) if row["parent_id"] is not None else None,
                "sort_order": int(row["sort_order"]),
            }
            for row in category_rows
        ],
        "items": catalog,
        "studio": studio,
        "custom_upload": custom_upload_state,
    }


async def _read_json(request) -> dict:
    if request.content_type != "application/json":
        raise ValueError("invalid_content_type")
    if request.content_length is not None and request.content_length > MAX_REQUEST_BODY:
        raise ValueError("request_too_large")
    try:
        try:
            raw = await request.content.readexactly(MAX_REQUEST_BODY + 1)
        except asyncio.IncompleteReadError as error:
            raw = error.partial
        if len(raw) > MAX_REQUEST_BODY:
            raise ValueError("request_too_large")
        body = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("invalid_json") from error
    if not isinstance(body, dict):
        raise ValueError("request_body_must_be_object")
    return body


def _resolve_asset_path(raw_path) -> Path | None:
    if not isinstance(raw_path, str) or not raw_path.strip() or "\\" in raw_path:
        return None
    relative = Path(raw_path.strip())
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
        return None
    if raw_path.startswith("assets/profile_templates/"):
        approved_root = (ROOT / "assets" / "profile_templates").resolve()
        candidate = (ROOT / relative).resolve()
        trusted_root = approved_root
    else:
        try:
            from profile_store_admin import profile_asset_root
            trusted_root = profile_asset_root().resolve()
        except (ImportError, OSError, ValueError):
            return None
        candidate = (trusted_root / relative).resolve()

    if trusted_root not in candidate.parents or candidate.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        return None
    return candidate if candidate.is_file() else None


def _apply_preview_item(configuration: dict, item: dict) -> dict:
    """Apply a cosmetic to a copy of the current card configuration without saving it."""
    result = dict(configuration or {})
    item_type = str(item.get("item_type") or "")
    if item_type == "card_template":
        result["template"] = item
    elif item_type == "background":
        result["background"] = item
    elif item_type == "card_color":
        result["color_style"] = dict(item.get("style") or {})
    elif item_type == "flag":
        result["flag"] = item
    elif item_type in {"badge", "shape", "club_logo"}:
        equipped = list(result.get("badges") or [])
        equipped = [existing for existing in equipped if int(existing.get("item_id") or 0) != int(item.get("item_id") or 0)]
        result["badges"] = (equipped[:4] + [item]) if len(equipped) >= 5 else equipped + [item]
    else:
        raise StoreActionError(400, "unsupported_item_type", "هذا العنصر لا يدعم معاينة بطاقة البروفايل.")

    result["preview_item_id"] = int(item.get("item_id") or 0)
    return result


async def _render_profile_preview(request, session, item_id: int, studio=None) -> bytes:
    """Render the selected cosmetic through PRIME's real profile-card renderer without persisting it."""
    bot = request.app.get("bot") if hasattr(request, "app") else None
    if bot is None:
        raise StoreActionError(503, "bot_unavailable", "البوت غير متصل حالياً؛ جرّب المعاينة لاحقاً.")

    guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
    guild = bot.get_guild(guild_id)
    if guild is None:
        raise StoreActionError(503, "guild_unavailable", "تعذر الوصول إلى السيرفر من البوت. تأكد أن البوت متصل.")

    member = guild.get_member(user_id)
    if member is None:
        try:
            member = await guild.fetch_member(user_id)
        except Exception as error:
            logger.info("Profile store preview could not fetch guild member: %s", type(error).__name__)
            raise StoreActionError(404, "member_unavailable", "تعذر العثور على حسابك داخل السيرفر.") from error
    if getattr(member, "bot", False):
        raise StoreActionError(400, "member_unavailable", "معاينة البروفايل غير متاحة لحسابات البوتات.")

    async with database.connect(aiosqlite.Row) as db:
        async with db.execute(
            """
            SELECT * FROM profile_store_items
            WHERE item_id = ? AND is_active = 1 AND deleted_at IS NULL
            """,
            (item_id,),
        ) as cursor:
            item_row = await cursor.fetchone()
    if not item_row:
        raise StoreActionError(404, "item_not_found", "العنصر لم يعد متاحاً في المتجر.")

    item = dict(item_row)
    item["style"] = _json_object(item.pop("style_json", "{}"))
    item["metadata"] = _json_object(item.pop("metadata_json", "{}"))

    profile, configuration = await build_profile_card_data(guild, member)
    if item.get("item_type") == "card_template":
        async with database.connect(aiosqlite.Row) as db:
            saved = await folio_store.one(db, "SELECT settings FROM user_profile_studio WHERE guild_id=? AND user_id=? AND item_id=?",
                                           (guild_id, user_id, item_id))
            edition = await folio_store.one(db, "SELECT serial,total FROM user_profile_editions WHERE guild_id=? AND user_id=? AND item_id=?",
                                             (guild_id, user_id, item_id))
        if edition:
            item["edition"] = f"#{edition[0]:03d}/{edition[1]}"
        if studio is not None:
            item["studio"] = studio
        elif saved:
            item["studio"] = json.loads(saved[0]).get("active")
    configuration = _apply_preview_item(configuration, item)


    from profile_card_generator import generate_profile_card

    image = await generate_profile_card(member, profile, configuration)
    try:
        return image.getvalue()
    finally:
        image.close()


def _valid_item_id(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        item_id = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return item_id if item_id > 0 else None


async def _purchase_item(session, item_id: int, *, recipient=None, member=None, expected=None) -> dict:
    guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
    owner = recipient or user_id
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """
                SELECT item_id, slug, name, item_type, price, currency, metadata_json,
                       sale_price, sale_starts_at, sale_ends_at
                FROM profile_store_items AS i
                WHERE i.item_id = ? AND i.is_active = 1 AND i.deleted_at IS NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM profile_store_categories AS parent
                      WHERE parent.parent_id IS NULL
                        AND parent.name = i.category COLLATE NOCASE
                        AND parent.is_active = 0
                  )
                  AND NOT EXISTS (
                      SELECT 1
                      FROM profile_store_categories AS child
                      JOIN profile_store_categories AS parent
                        ON parent.category_id = child.parent_id
                      WHERE child.name = i.subcategory COLLATE NOCASE
                        AND parent.name = i.category COLLATE NOCASE
                        AND child.is_active = 0
                  )
                """,
                (item_id,),
            ) as cursor:
                item = await cursor.fetchone()
            if not item:
                await db.rollback()
                raise StoreActionError(404, "item_not_found", "هذا العنصر لم يعد متاحاً.")

            async with db.execute(
                """
                SELECT 1 FROM user_profile_inventory
                WHERE guild_id = ? AND user_id = ? AND item_id = ?
                """,
                (guild_id, owner, item_id),
            ) as cursor:
                if await cursor.fetchone():
                    await db.rollback()
                    raise StoreActionError(409, "already_owned", "هذا العنصر موجود في مقتنياتك بالفعل.")

            currency = str(item["currency"])
            base_price = int(item["price"])
            price = profile_store_db.effective_catalog_price(dict(item))
            if recipient and (item["item_type"] != "card_template" or expected != [price, currency]):
                raise StoreActionError(409, "gift_changed", "حدّث سعر الهدية وحاول مرة أخرى.")
            if item["item_type"] == "card_template":
                policy = await folio_store.require_access(db, item, guild_id, owner, member)
                await folio_store.issue(db, guild_id, owner, item_id, policy["limit"])
            if base_price < 0 or price < 0 or currency not in profile_store_db.STORE_CURRENCIES:
                await db.rollback()
                raise StoreActionError(409, "invalid_catalog_item", "بيانات سعر العنصر غير صالحة.")

            if currency == "moon":
                async with db.execute(
                    "SELECT balance FROM users WHERE user_id = ? AND guild_id = ?",
                    (user_id, guild_id),
                ) as cursor:
                    wallet = await cursor.fetchone()
                balance = int(wallet["balance"] or 0) if wallet else 0
                if balance < price:
                    await db.rollback()
                    raise StoreActionError(402, "insufficient_coins", "رصيد عملات AIGES لا يكفي لهذا العنصر.")
                # A free item must not create a legacy economy row or grant its
                # 100-coin schema default just because a member opened the shop.
                if price > 0:
                    cursor = await db.execute(
                        """
                        UPDATE users SET balance = balance - ?
                        WHERE user_id = ? AND guild_id = ? AND balance >= ?
                        """,
                        (price, user_id, guild_id, price),
                    )
                    if cursor.rowcount != 1:
                        await db.rollback()
                        raise StoreActionError(409, "wallet_changed", "تغيّر رصيدك أثناء الشراء. حدّث الصفحة وحاول مجدداً.")
                balance_after = balance - price
            else:
                await db.execute(
                    """
                    INSERT OR IGNORE INTO user_profile_gem_wallets (guild_id, user_id, balance)
                    VALUES (?, ?, 0)
                    """,
                    (guild_id, user_id),
                )
                async with db.execute(
                    "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                ) as cursor:
                    wallet = await cursor.fetchone()
                balance = int(wallet["balance"] or 0) if wallet else 0
                if balance < price:
                    await db.rollback()
                    raise StoreActionError(402, "insufficient_gems", "رصيد بلورات AIGES لا يكفي لهذا العنصر.")
                cursor = await db.execute(
                    """
                    UPDATE user_profile_gem_wallets
                    SET balance = balance - ?, updated_at = CURRENT_TIMESTAMP
                    WHERE guild_id = ? AND user_id = ? AND balance >= ?
                    """,
                    (price, guild_id, user_id, price),
                )
                if cursor.rowcount != 1:
                    await db.rollback()
                    raise StoreActionError(409, "wallet_changed", "تغيّر رصيدك أثناء الشراء. حدّث الصفحة وحاول مجدداً.")
                balance_after = balance - price

            if not await profile_store_db.consume_catalog_unit(db, item_id):
                await db.rollback()
                raise StoreActionError(409, "out_of_stock", "نفدت الكمية. لم يُخصم من رصيدك.")
            await db.execute(
                """
                INSERT INTO user_profile_inventory
                    (guild_id, user_id, item_id, price_paid, currency, acquisition_source)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (guild_id, owner, item_id, price, currency, "free" if price == 0 else "purchase"),
            )
            await db.execute(
                """
                INSERT INTO profile_store_transactions
                    (guild_id, user_id, item_id, transaction_type, currency, delta, balance_after, reason)
                VALUES (?, ?, ?, 'purchase', ?, ?, ?, ?)
                """,
                (
                    guild_id, user_id, item_id, currency, -price, balance_after,
                    f"gift:{owner}" if recipient else f"purchase:{str(item['slug'])[:80]}",
                ),
            )
            await db.commit()
            return {
                "item_id": item_id, "name": str(item["name"]),
                "price": price, "base_price": base_price,
                "is_on_sale": price < base_price, "currency": currency,
                "balance": balance_after,
            }
        except StoreActionError:
            raise
        except BaseException:
            await db.rollback()
            raise


class StoreActionError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


async def _equip_item(session, item_id: int, requested_slot: str | None = None, *, member=None) -> dict:
    guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                """
                SELECT item_id, name, item_type, metadata_json FROM profile_store_items
                WHERE item_id = ? AND is_active = 1 AND deleted_at IS NULL
                """,
                (item_id,),
            ) as cursor:
                item = await cursor.fetchone()
            if not item:
                await db.rollback()
                raise StoreActionError(404, "item_not_found", "هذا العنصر لم يعد متاحاً.")
            async with db.execute(
                """
                SELECT 1 FROM user_profile_inventory
                WHERE guild_id = ? AND user_id = ? AND item_id = ?
                """,
                (guild_id, user_id, item_id),
            ) as cursor:
                if not await cursor.fetchone():
                    await db.rollback()
                    raise StoreActionError(403, "item_not_owned", "اشترِ العنصر أولاً قبل تجهيزه.")

            item_type = str(item["item_type"])
            if item_type == "card_template":
                await folio_store.require_access(db, item, guild_id, user_id, member)
            if item_type in _SINGLE_SLOT_COLUMNS:
                column = _SINGLE_SLOT_COLUMNS[item_type]
                await db.execute(
                    """
                    INSERT OR IGNORE INTO user_profile_card_settings (guild_id, user_id)
                    VALUES (?, ?)
                    """,
                    (guild_id, user_id),
                )
                await db.execute(
                    f"UPDATE user_profile_card_settings SET {column} = ?, updated_at = CURRENT_TIMESTAMP WHERE guild_id = ? AND user_id = ?",
                    (item_id, guild_id, user_id),
                )
                slot_key = column
            elif item_type in {"badge", "shape", "club_logo"}:
                if item_type == "badge":
                    slot_key = requested_slot if requested_slot in _BADGE_SLOTS else None
                    async with db.execute(
                        """
                        SELECT slot_key FROM user_profile_equipped_items
                        WHERE guild_id = ? AND user_id = ? AND slot_key IN ('badge_1','badge_2','badge_3','badge_4','badge_5')
                        """,
                        (guild_id, user_id),
                    ) as cursor:
                        occupied = {str(row["slot_key"]) for row in await cursor.fetchall()}
                    if slot_key is None:
                        slot_key = next((candidate for candidate in _BADGE_SLOTS if candidate not in occupied), None)
                    if slot_key is None:
                        await db.rollback()
                        raise StoreActionError(
                            409, "badge_slots_full",
                            "خانات الشارات الخمس ممتلئة. أزل شارة موجودة ثم جهّز الجديدة.",
                        )
                else:
                    slot_key = item_type
                await db.execute(
                    """
                    DELETE FROM user_profile_equipped_items
                    WHERE guild_id = ? AND user_id = ? AND item_id = ?
                    """,
                    (guild_id, user_id, item_id),
                )
                await db.execute(
                    """
                    INSERT INTO user_profile_equipped_items
                        (guild_id, user_id, slot_key, item_id)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(guild_id, user_id, slot_key)
                    DO UPDATE SET item_id = excluded.item_id, equipped_at = CURRENT_TIMESTAMP
                    """,
                    (guild_id, user_id, slot_key, item_id),
                )
            else:
                await db.rollback()
                raise StoreActionError(400, "unsupported_item_type", "هذا النوع لا يدعم التجهيز حالياً.")
            await db.commit()
            return {"item_id": item_id, "name": str(item["name"]), "slot_key": slot_key}
        except StoreActionError:
            raise
        except aiosqlite.IntegrityError as error:
            await db.rollback()
            raise StoreActionError(409, "equip_conflict", "تعذر تجهيز العنصر بسبب تعارض مع تجهيز موجود.") from error
        except BaseException:
            await db.rollback()
            raise


async def _unequip_item(session, item_id: int) -> dict:
    guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
    async with database.connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT item_id, name, item_type FROM profile_store_items WHERE item_id = ?",
                (item_id,),
            ) as cursor:
                item = await cursor.fetchone()
            if not item:
                await db.rollback()
                raise StoreActionError(404, "item_not_found", "العنصر غير موجود.")
            item_type = str(item["item_type"])
            column = _SINGLE_SLOT_COLUMNS.get(item_type)
            if column:
                await db.execute(
                    f"UPDATE user_profile_card_settings SET {column} = NULL, updated_at = CURRENT_TIMESTAMP WHERE guild_id = ? AND user_id = ? AND {column} = ?",
                    (guild_id, user_id, item_id),
                )
            else:
                await db.execute(
                    "DELETE FROM user_profile_equipped_items WHERE guild_id = ? AND user_id = ? AND item_id = ?",
                    (guild_id, user_id, item_id),
                )
            await db.commit()
            return {"item_id": item_id, "name": str(item["name"])}
        except StoreActionError:
            raise
        except BaseException:
            await db.rollback()
            raise


def register_profile_store_public_routes(routes) -> None:
    """Register the public shop, one-time session exchange, and guarded purchase APIs."""
    global _registered
    if _registered:
        return

    @routes.get("/profile-store")
    async def profile_store_page(request):
        raw_token = request.query.get("token", "")
        if raw_token:
            try:
                exchange = await _exchange_link_token(request, raw_token)
            except Exception:
                logger.exception("Profile store link exchange failed")
                exchange = None
            if exchange == "disabled":
                raise web.HTTPFound("/profile-store?link=disabled")
            if not exchange:
                raise web.HTTPFound("/profile-store?link=invalid")
            cookie_token, csrf_token, max_age = exchange
            response = web.HTTPFound("/profile-store")
            response.set_cookie(
                SESSION_COOKIE, cookie_token, max_age=max_age, path="/",
                httponly=True, secure=_is_secure_request(request), samesite="Lax",
            )
            response.set_cookie(
                CSRF_COOKIE, csrf_token, max_age=max_age, path="/",
                httponly=False, secure=_is_secure_request(request), samesite="Lax",
            )
            return response
        page = DASHBOARD_DIR / "profile-store.html"
        if not page.is_file():
            raise web.HTTPServiceUnavailable(text="AIGES storefront is not installed")
        return web.FileResponse(
            page,
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            },
        )

    @routes.get("/profile-store/")
    async def profile_store_trailing_slash(request):
        raise web.HTTPFound("/profile-store")

    @routes.get("/profile-store/app.css")
    async def profile_store_css(request):
        path = DASHBOARD_DIR / "profile-store.css"
        if not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=300"})

    @routes.get("/profile-store/app.js")
    async def profile_store_js(request):
        path = DASHBOARD_DIR / "profile-store.js"
        if not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=300"})

    @routes.get("/api/profile-store/state")
    async def profile_store_state(request):
        session, failure = await _authorize_request(request)
        if failure:
            return failure
        try:
            return web.json_response(await _store_state(request, session), headers={"Cache-Control": "no-store"})
        except Exception:
            logger.exception("Could not load PRIME profile storefront state")
            return _error(500, "store_state_failed", "تعذر تحميل المتجر. حاول تحديث الصفحة.")

    @routes.post("/api/profile-store/studio")
    async def studio_save(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        try:
            member = folio_store.member_for(request, int(session["guild_id"]), int(session["user_id"]))
            await folio_store.save(session, await _read_json(request), member)
        except StoreActionError as error:
            return _error(error.status, error.code, error.message)
        except (ValueError, TypeError):
            return _error(400, "invalid_design", "تحقق من إعدادات التصميم.")
        return web.json_response({"ok": True}, headers={"Cache-Control": "no-store"})

    @routes.get("/api/profile-store/studio-art/{item_id}")
    async def studio_art(request):
        session, failure = await _authorize_request(request)
        if failure:
            return failure
        key = request.match_info["item_id"]
        if key not in folio_studio.ART:
            raise web.HTTPNotFound()
        return web.FileResponse(ROOT / "assets" / "profile_templates" / "studio" / (key + ".webp"),
                                headers={"Cache-Control":"private, max-age=3600"})

    @routes.get("/api/profile-store/preview/{item_id}")
    @routes.post("/api/profile-store/preview/{item_id}")
    async def profile_store_preview(request):
        custom = getattr(request, "method", "GET") == "POST"
        session, failure = await _authorize_request(request, write=custom)
        if failure:
            return failure
        item_id = _valid_item_id(request.match_info.get("item_id"))
        if not item_id:
            raise web.HTTPNotFound()
        session_key = str(session["session_hash"])
        now_mono = time.monotonic()
        last_render = _preview_last_render.get(session_key, 0.0)
        if now_mono - last_render < 1.5:
            return _error(429, "preview_rate_limited", "انتظر لحظة قصيرة قبل إنشاء معاينة أخرى.")
        _preview_last_render[session_key] = now_mono
        if len(_preview_last_render) > 2048:
            cutoff = now_mono - 60.0
            for key, stamped in list(_preview_last_render.items()):
                if stamped < cutoff:
                    _preview_last_render.pop(key, None)
        try:
            if custom:
                try:
                    draft = folio_studio.clean(await _read_json(request))
                except (TypeError, ValueError):
                    return _error(400, "invalid_design")
                image_bytes = await _render_profile_preview(request, session, item_id, draft)
            else:
                image_bytes = await _render_profile_preview(request, session, item_id)
            return web.Response(
                body=image_bytes,
                content_type="image/png",
                headers={
                    "Cache-Control": "no-store, private",
                    "X-Content-Type-Options": "nosniff",
                    "Content-Security-Policy": "default-src 'none'; sandbox",
                },
            )
        except StoreActionError as error:
            return _error(error.status, error.code, error.message)
        except Exception:
            logger.exception("PRIME real profile-card preview failed")
            return _error(500, "preview_failed", "تعذر إنشاء المعاينة الحقيقية. لم يتم حفظ أي تغيير.")

    @routes.get("/api/profile-store/assets/{item_id}")
    async def profile_store_asset(request):
        session, failure = await _authorize_request(request)
        if failure:
            return failure
        item_id = _valid_item_id(request.match_info.get("item_id"))
        if not item_id:
            raise web.HTTPNotFound()
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                """
                SELECT asset_path FROM profile_store_items
                WHERE item_id = ? AND is_active = 1 AND deleted_at IS NULL
                """,
                (item_id,),
            ) as cursor:
                row = await cursor.fetchone()
        candidate = _resolve_asset_path(row["asset_path"]) if row and row["asset_path"] else None
        if not candidate:
            raise web.HTTPNotFound()
        mime = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        return web.FileResponse(candidate, headers={"Cache-Control": "private, max-age=300", "Content-Type": mime})

    @routes.get("/api/profile-store/custom-background/image")
    async def profile_store_custom_background_image(request):
        session, failure = await _authorize_request(request)
        if failure:
            return failure
        gid, uid = int(session["guild_id"]), int(session["user_id"])
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT asset_path FROM user_profile_custom_backgrounds WHERE guild_id = ? AND user_id = ? AND display_enabled = 1",
                (gid, uid),
            ) as cursor:
                row = await cursor.fetchone()
        if not row:
            return _error(404, "item_not_found")
        from profile_store_admin import profile_asset_root
        path = _resolve_asset_path(row["asset_path"])
        expected_parent = profile_asset_root().resolve() / "custom-backgrounds" / str(gid) / str(uid)
        if not path or path.parent != expected_parent:
            return _error(404, "item_not_found")
        return web.FileResponse(path, headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        })

    @routes.get("/api/profile-store/custom-avatar/image")
    async def profile_store_custom_avatar_image(request):
        session, failure = await _authorize_request(request)
        if failure:
            return failure
        gid, uid = int(session["guild_id"]), int(session["user_id"])
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT asset_path FROM user_profile_custom_avatars WHERE guild_id = ? AND user_id = ?",
                (gid, uid),
            ) as cursor:
                row = await cursor.fetchone()
        if not row:
            return _error(404, "item_not_found")
        from profile_store_admin import profile_asset_root
        path = _resolve_asset_path(row["asset_path"])
        expected_parent = profile_asset_root().resolve() / "custom-avatars" / str(gid) / str(uid)
        if not path or path.parent != expected_parent:
            return _error(404, "item_not_found")
        return web.FileResponse(path, headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        })

    @routes.post("/api/profile-store/custom-avatar")
    @routes.post("/api/profile-store/custom-background")
    async def profile_store_custom_background_upload(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure

        avatar = request.path == "/api/profile-store/custom-avatar"
        table = "user_profile_custom_avatars" if avatar else "user_profile_custom_backgrounds"
        directory = "custom-avatars" if avatar else "custom-backgrounds"
        asset_root = None
        saved_path = None
        committed = False
        try:
            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT enabled, custom_upload_enabled, max_custom_upload_bytes FROM profile_store_settings WHERE settings_id = 1"
                ) as cursor:
                    upload_settings = await cursor.fetchone()
            if upload_settings and not int(upload_settings["enabled"]):
                return _error(423, "store_disabled", "متجر AIGES متوقف مؤقتاً.")
            if not upload_settings or not int(upload_settings["custom_upload_enabled"]):
                return _error(403, "custom_upload_disabled", "رفع الخلفيات المخصصة غير مفعّل حالياً.")

            max_bytes = max(1024, min(
                5 * 1024 * 1024,
                int(upload_settings["max_custom_upload_bytes"] or profile_store_db.DEFAULT_MAX_UPLOAD_BYTES),
            ))
            if request.content_type.lower() != "multipart/form-data":
                return _error(415, "multipart_required", "ارفع الصورة باستخدام نموذج الملفات.")
            multipart = await request.multipart()
            image_data = None
            declared_mime = ""
            filename = ""
            while True:
                part = await multipart.next()
                if part is None:
                    break
                if part.name != "file" or image_data is not None:
                    return _error(400, "expected_one_file_field", "يجب إرسال ملف صورة واحد فقط.")
                declared_mime = part.headers.get("Content-Type") or ""
                filename = part.filename or ""
                buffer = bytearray()
                while True:
                    chunk = await part.read_chunk(size=64 * 1024)
                    if not chunk:
                        break
                    buffer.extend(chunk)
                    if len(buffer) > max_bytes:
                        return _error(413, "image_too_large", "حجم الصورة يتجاوز الحد المحدد في إعدادات المتجر.")
                image_data = bytes(buffer)

            from profile_store_admin import profile_asset_root, validate_static_image

            normalized = await asyncio.to_thread(
                validate_static_image, image_data or b"",
                declared_mime=declared_mime,
                filename=filename,
                max_bytes=max_bytes,
            )
            guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
            asset_root = profile_asset_root().resolve()
            member_dir = (asset_root / directory / str(guild_id) / str(user_id)).resolve()
            if asset_root not in member_dir.parents:
                return _error(400, "invalid_asset_path", "تعذر تحديد مكان آمن لحفظ الصورة.")
            member_dir.mkdir(parents=True, exist_ok=True)
            saved_path = (member_dir / (uuid.uuid4().hex + normalized["extension"])).resolve()
            if member_dir not in saved_path.parents:
                return _error(400, "invalid_asset_path", "مسار الصورة غير صالح.")
            saved_path.write_bytes(normalized["data"])
            relative_path = saved_path.relative_to(asset_root).as_posix()

            async with database.connect(aiosqlite.Row) as db:
                await db.execute("BEGIN IMMEDIATE")
                async with db.execute(
                    "SELECT enabled, custom_upload_enabled, custom_upload_price, custom_upload_currency, max_custom_upload_bytes FROM profile_store_settings WHERE settings_id = 1"
                ) as cursor:
                    current_settings = await cursor.fetchone()
                if not current_settings or not int(current_settings["enabled"]):
                    await db.rollback()
                    raise StoreActionError(423, "store_disabled", "متجر AIGES متوقف مؤقتاً.")
                if not int(current_settings["custom_upload_enabled"]):
                    await db.rollback()
                    raise StoreActionError(403, "custom_upload_disabled", "رفع الخلفيات المخصصة غير مفعّل حالياً.")
                current_max_bytes = max(1024, min(
                    5 * 1024 * 1024,
                    int(current_settings["max_custom_upload_bytes"] or profile_store_db.DEFAULT_MAX_UPLOAD_BYTES),
                ))
                if int(normalized["size"]) > current_max_bytes:
                    await db.rollback()
                    raise StoreActionError(413, "image_too_large", "تم تغيير الحد الأقصى للرفع. اختر صورة أصغر ثم حاول مجدداً.")

                price = max(0, int(current_settings["custom_upload_price"] or 0))
                currency = str(current_settings["custom_upload_currency"] or "moon")
                async with db.execute(
                    f"SELECT asset_path FROM {table} WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                ) as cursor:
                    old_row = await cursor.fetchone()
                old_asset_path = str(old_row["asset_path"]) if old_row and old_row["asset_path"] else None

                if currency == "moon":
                    async with db.execute(
                        "SELECT balance FROM users WHERE guild_id = ? AND user_id = ?",
                        (guild_id, user_id),
                    ) as cursor:
                        wallet_row = await cursor.fetchone()
                    balance = int(wallet_row["balance"] or 0) if wallet_row else 0
                    if balance < price:
                        await db.rollback()
                        raise StoreActionError(402, "insufficient_coins", "رصيد عملات AIGES ما يكفي لرفع الخلفية.")
                    if price:
                        cursor = await db.execute(
                            "UPDATE users SET balance = balance - ? WHERE guild_id = ? AND user_id = ? AND balance >= ?",
                            (price, guild_id, user_id, price),
                        )
                        if cursor.rowcount != 1:
                            await db.rollback()
                            raise StoreActionError(409, "wallet_changed", "تغيّر رصيدك أثناء الرفع. حدّث الصفحة وحاول مجدداً.")
                    balance_after = balance - price
                elif currency == "gem":
                    await db.execute(
                        "INSERT OR IGNORE INTO user_profile_gem_wallets (guild_id, user_id, balance) VALUES (?, ?, 0)",
                        (guild_id, user_id),
                    )
                    async with db.execute(
                        "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = ? AND user_id = ?",
                        (guild_id, user_id),
                    ) as cursor:
                        wallet_row = await cursor.fetchone()
                    balance = int(wallet_row["balance"] or 0) if wallet_row else 0
                    if balance < price:
                        await db.rollback()
                        raise StoreActionError(402, "insufficient_gems", "رصيد بلورات AIGES ما يكفي لرفع الخلفية.")
                    if price:
                        cursor = await db.execute(
                            "UPDATE user_profile_gem_wallets SET balance = balance - ?, updated_at = CURRENT_TIMESTAMP WHERE guild_id = ? AND user_id = ? AND balance >= ?",
                            (price, guild_id, user_id, price),
                        )
                        if cursor.rowcount != 1:
                            await db.rollback()
                            raise StoreActionError(409, "wallet_changed", "تغيّر رصيدك أثناء الرفع. حدّث الصفحة وحاول مجدداً.")
                    balance_after = balance - price
                else:
                    await db.rollback()
                    raise StoreActionError(409, "invalid_custom_upload_currency", "عملة رفع الخلفية غير صالحة.")

                await db.execute(
                    f"""
                    INSERT INTO {table}
                        (guild_id, user_id, asset_path, width, height, price_paid, currency, uploaded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(guild_id, user_id) DO UPDATE SET
                        asset_path = excluded.asset_path, width = excluded.width,
                        height = excluded.height, price_paid = excluded.price_paid,
                        currency = excluded.currency, uploaded_at = CURRENT_TIMESTAMP
                    """,
                    (guild_id, user_id, relative_path, normalized["width"], normalized["height"], price, currency),
                )
                if not avatar:
                    await db.execute(
                        "UPDATE user_profile_custom_backgrounds SET display_enabled = 1 "
                        "WHERE guild_id = ? AND user_id = ?", (guild_id, user_id),
                    )
                await db.execute(
                    """
                    INSERT INTO profile_store_custom_upload_transactions
                        (guild_id, user_id, asset_path, currency, price_paid, balance_after)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (guild_id, user_id, relative_path, currency, price, balance_after),
                )
                await db.commit()
                committed = True

            # Delete only the previous member asset after the new file and payment
            # are committed. A failed upload/payment never removes the working image.
            if old_asset_path:
                old_candidate = _resolve_asset_path(old_asset_path)
                if old_candidate and old_candidate != saved_path:
                    expected_parent = Path(directory) / str(guild_id) / str(user_id)
                    try:
                        if old_candidate.relative_to(asset_root).parent == expected_parent:
                            old_candidate.unlink(missing_ok=True)
                    except (ValueError, OSError):
                        logger.warning("Could not remove a replaced custom profile background")
            return web.json_response({
                "ok": True, "price_paid": price, "currency": currency,
                "balance": balance_after, "width": normalized["width"],
                "height": normalized["height"], ("has_avatar" if avatar else "has_background"): True,
            }, headers={"Cache-Control": "no-store"})
        except StoreActionError as error:
            if saved_path and not committed:
                try:
                    saved_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove uncommitted custom profile background")
            return _error(error.status, error.code, error.message)
        except ValueError as error:
            if saved_path and not committed:
                try:
                    saved_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove invalid custom profile background")
            status = 413 if str(error) in {"image_too_large", "sanitized_image_too_large"} else 400
            return _error(status, str(error))
        except (web.HTTPException, asyncio.CancelledError):
            if saved_path and not committed:
                try:
                    saved_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove interrupted custom profile background")
            raise
        except Exception:
            if saved_path and not committed:
                try:
                    saved_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove failed custom profile background")
            logger.exception("PRIME custom profile background upload failed")
            return _error(500, "custom_upload_failed", "تعذر رفع الخلفية. لم يتم تأكيد العملية.")

    @routes.post("/api/profile-store/custom-background/display")
    async def profile_store_background_display(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        try:
            enabled = (await _read_json(request)).get("enabled")
        except ValueError:
            enabled = None
        if not isinstance(enabled, bool):
            return _error(400, "invalid_display", "اختر عرض الصورة أو إخفاءها.")
        async with database.connect(aiosqlite.Row) as db:
            cursor = await db.execute(
                "UPDATE user_profile_custom_backgrounds SET display_enabled = ? "
                "WHERE guild_id = ? AND user_id = ?",
                (int(enabled), int(session["guild_id"]), int(session["user_id"])),
            )
            changed = cursor.rowcount
            await db.commit()
        if not changed:
            return _error(404, "missing_background", "ارفع صورة من المعرض أولاً.")
        return web.json_response({"ok": True, "show_background": enabled},
                                 headers={"Cache-Control": "no-store"})

    @routes.post("/api/profile-store/custom-avatar/clear")
    @routes.post("/api/profile-store/custom-background/clear")
    async def profile_store_custom_background_clear(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        avatar = request.path == "/api/profile-store/custom-avatar/clear"
        table = "user_profile_custom_avatars" if avatar else "user_profile_custom_backgrounds"
        directory = "custom-avatars" if avatar else "custom-backgrounds"
        guild_id, user_id = int(session["guild_id"]), int(session["user_id"])
        try:
            async with database.connect(aiosqlite.Row) as db:
                await db.execute("BEGIN IMMEDIATE")
                async with db.execute(
                    f"SELECT asset_path FROM {table} WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                ) as cursor:
                    old_row = await cursor.fetchone()
                await db.execute(
                    f"DELETE FROM {table} WHERE guild_id = ? AND user_id = ?",
                    (guild_id, user_id),
                )
                await db.commit()
            old_asset_path = str(old_row["asset_path"]) if old_row and old_row["asset_path"] else None
            if old_asset_path:
                old_candidate = _resolve_asset_path(old_asset_path)
                if old_candidate:
                    from profile_store_admin import profile_asset_root
                    expected_parent = profile_asset_root().resolve() / directory / str(guild_id) / str(user_id)
                    try:
                        if old_candidate.parent == expected_parent:
                            old_candidate.unlink(missing_ok=True)
                    except (ValueError, OSError, IndexError):
                        logger.warning("Could not remove cleared custom profile background")
            return web.json_response({"ok": True, ("has_avatar" if avatar else "has_background"): False}, headers={"Cache-Control": "no-store"})
        except Exception:
            logger.exception("PRIME custom profile background clear failed")
            return _error(500, "custom_background_clear_failed", "تعذر إزالة الخلفية المخصصة.")

    @routes.post("/api/profile-store/purchase")
    async def profile_store_purchase(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        try:
            body = await _read_json(request)
            item_id = _valid_item_id(body.get("item_id"))
            if not item_id:
                return _error(400, "invalid_item_id", "العنصر المحدد غير صالح.")
            uid, guild_id = int(session["user_id"]), int(session["guild_id"])
            recipient = None
            if "recipient" in body:
                recipient = _valid_item_id(body["recipient"])
                if not recipient or recipient >= 2**63 or recipient == uid:
                    raise ValueError("invalid_recipient")
            member = folio_store.member_for(request, guild_id, recipient or uid)
            if recipient and (not member or member.bot):
                return _error(400, "invalid_recipient", "اختر عضوًا آخر موجودًا في السيرفر.")
            result = await _purchase_item(session, item_id, recipient=recipient, member=member,
                                          expected=body.get("expected"))
            return web.json_response({"ok": True, "purchase": result}, headers={"Cache-Control": "no-store"})
        except StoreActionError as error:
            return _error(error.status, error.code, error.message)
        except ValueError as error:
            return _error(400, str(error))
        except Exception:
            logger.exception("PRIME profile store purchase failed")
            return _error(500, "purchase_failed", "تعذر إتمام الشراء؛ لم نعرض نجاحاً غير مؤكد.")

    @routes.post("/api/profile-store/equip")
    async def profile_store_equip(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        try:
            body = await _read_json(request)
            item_id = _valid_item_id(body.get("item_id"))
            if not item_id:
                return _error(400, "invalid_item_id", "العنصر المحدد غير صالح.")
            requested_slot = body.get("slot_key")
            if requested_slot is not None and not isinstance(requested_slot, str):
                return _error(400, "invalid_slot", "موضع التجهيز غير صالح.")
            result = await _equip_item(session, item_id, requested_slot, member=folio_store.member_for(
                request, int(session["guild_id"]), int(session["user_id"])))
            return web.json_response({"ok": True, "equipped": result}, headers={"Cache-Control": "no-store"})
        except StoreActionError as error:
            return _error(error.status, error.code, error.message)
        except ValueError as error:
            return _error(400, str(error))
        except Exception:
            logger.exception("PRIME profile store equip failed")
            return _error(500, "equip_failed", "تعذر تجهيز العنصر. جرّب مرة أخرى.")

    @routes.post("/api/profile-store/unequip")
    async def profile_store_unequip(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            return failure
        try:
            body = await _read_json(request)
            item_id = _valid_item_id(body.get("item_id"))
            if not item_id:
                return _error(400, "invalid_item_id", "العنصر المحدد غير صالح.")
            result = await _unequip_item(session, item_id)
            return web.json_response({"ok": True, "unequipped": result}, headers={"Cache-Control": "no-store"})
        except StoreActionError as error:
            return _error(error.status, error.code, error.message)
        except ValueError as error:
            return _error(400, str(error))
        except Exception:
            logger.exception("PRIME profile store unequip failed")
            return _error(500, "unequip_failed", "تعذر إزالة التجهيز. جرّب مرة أخرى.")

    @routes.post("/api/profile-store/logout")
    async def profile_store_logout(request):
        session, failure = await _authorize_request(request, write=True)
        if failure:
            response = failure
        else:
            raw = request.cookies.get(SESSION_COOKIE, "")
            async with database.connect() as db:
                await db.execute(
                    "UPDATE profile_store_web_sessions SET revoked_at = ? WHERE session_hash = ?",
                    (_now_iso(), _digest(raw)),
                )
                await db.commit()
            response = web.json_response({"ok": True}, headers={"Cache-Control": "no-store"})
        response.del_cookie(SESSION_COOKIE, path="/")
        response.del_cookie(CSRF_COOKIE, path="/")
        return response

    _registered = True
