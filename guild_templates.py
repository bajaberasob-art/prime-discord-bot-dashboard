"""Shareable, portable PRIME guild settings templates.

Templates deliberately exclude server-specific channel/role IDs, credentials, user data,
tickets, messages, and other operational records. Applying one only updates an explicit
allowlist of portable settings and uses the existing revision conflict protection.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import aiosqlite
from aiohttp import web

from database import (
    SETTINGS_SCHEMA,
    SettingsConflict,
    connect,
    get_guild_settings,
    update_guild_settings,
)

logger = logging.getLogger(__name__)
MAX_TEMPLATES_PER_USER = 50
PORTABLE_SETTING_KEYS = frozenset({
    "prefix",
    "welcome_enabled", "leave_enabled", "welcome_dm_enabled",
    "welcome_message", "welcome_dm_message", "leave_message",
    "welcome_embed_enabled", "welcome_embed_color", "welcome_embed_title",
    "welcome_embed_description", "welcome_embed_footer", "welcome_embed_show_avatar",
    "leave_embed_enabled", "leave_embed_color", "leave_embed_title",
    "leave_embed_description", "leave_embed_footer", "leave_embed_show_avatar",
    "welcome_dm_embed_enabled", "welcome_dm_embed_color", "welcome_dm_embed_title",
    "welcome_dm_embed_description", "welcome_dm_embed_footer", "welcome_dm_embed_show_avatar",
    "welcome_generated_image_enabled", "captcha_enabled",
    "anti_nuke", "anti_alt_days", "anti_spam_enabled", "anti_link_enabled",
    "anti_spam", "anti_links", "anti_invites", "anti_mass_mention",
    "anti_spam_max_messages", "anti_spam_time_window_seconds", "anti_spam_action",
    "anti_spam_timeout_duration_minutes", "anti_mention_max_per_message",
    "anti_mention_target_enabled", "anti_mention_target_max_repeats",
    "anti_mention_target_time_window_seconds", "anti_mention_action",
    "anti_mention_timeout_duration_minutes", "banned_words_list",
    "commands_enabled", "economy_tax", "daily_amount", "daily_base_amount",
})


class GuildTemplateError(ValueError):
    pass


async def ensure_schema() -> None:
    async with connect() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS prime_guild_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_by INTEGER NOT NULL,
                source_guild_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                shared INTEGER NOT NULL DEFAULT 0 CHECK(shared IN (0, 1)),
                settings_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_prime_guild_templates_visibility
            ON prime_guild_templates(created_by, shared, created_at DESC)
        """)
        await db.commit()


def _portable_value(value: Any) -> Any:
    if isinstance(value, str):
        # Replace Discord resource mentions/custom emoji IDs that only resolve
        # inside the source server; never transplant those identifiers.
        value = re.sub(r"<#\d+>", "[قناة]", value)
        value = re.sub(r"<@&\d+>", "[رتبة]", value)
        value = re.sub(r"<@!?\d+>", "[عضو]", value)
        value = re.sub(r"<a?:[A-Za-z0-9_~]+:\d+>", "[إيموجي]", value)
        return value
    if isinstance(value, list):
        return [_portable_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _portable_value(item) for key, item in value.items()}
    return value


def portable_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return {
        key: _portable_value(settings[key])
        for key in sorted(PORTABLE_SETTING_KEYS)
        if key in SETTINGS_SCHEMA and key in settings
    }


async def create_template(guild_id: int, actor_id: int, name: str,
                          description: str = "", shared: bool = False) -> dict[str, Any]:
    clean_name = str(name or "").strip()
    clean_description = str(description or "").strip()
    if not 2 <= len(clean_name) <= 80:
        raise GuildTemplateError("اسم القالب يجب أن يكون بين حرفين و80 حرفاً.")
    if len(clean_description) > 300:
        raise GuildTemplateError("وصف القالب يتجاوز 300 حرف.")
    snapshot = await get_guild_settings(int(guild_id))
    safe = portable_settings(snapshot.get("settings", {}))
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            async with db.execute(
                "SELECT COUNT(*) FROM prime_guild_templates WHERE created_by = ?",
                (int(actor_id),),
            ) as cursor:
                count = int((await cursor.fetchone())[0] or 0)
            if count >= MAX_TEMPLATES_PER_USER:
                raise GuildTemplateError(
                    f"وصلت إلى الحد الأقصى وهو {MAX_TEMPLATES_PER_USER} قالباً لكل مستخدم."
                )
            cursor = await db.execute(
                """INSERT INTO prime_guild_templates
                   (created_by, source_guild_id, name, description, shared, settings_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (int(actor_id), int(guild_id), clean_name, clean_description,
                 int(bool(shared)), json.dumps(safe, ensure_ascii=False)),
            )
            template_id = int(cursor.lastrowid)
            await cursor.close()
            await db.commit()
        except Exception:
            await db.rollback()
            raise
    return await get_template(template_id, int(actor_id))


async def get_template(template_id: int, actor_id: int) -> dict[str, Any] | None:
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT id, created_by, source_guild_id, name, description, shared,
                      settings_json, created_at
               FROM prime_guild_templates
               WHERE id = ? AND (created_by = ? OR shared = 1)""",
            (int(template_id), int(actor_id)),
        ) as cursor:
            row = await cursor.fetchone()
    if not row:
        return None
    item = dict(row)
    try:
        settings = json.loads(item.pop("settings_json") or "{}")
    except (TypeError, ValueError):
        settings = {}
    item["settings"] = portable_settings(settings) if isinstance(settings, dict) else {}
    item["shared"] = bool(item["shared"])
    return item


async def list_templates(actor_id: int, limit: int = 50) -> list[dict[str, Any]]:
    safe_limit = max(1, min(int(limit), 100))
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT id, created_by, source_guild_id, name, description, shared, created_at
               FROM prime_guild_templates
               WHERE created_by = ? OR shared = 1
               ORDER BY created_at DESC, id DESC LIMIT ?""",
            (int(actor_id), safe_limit),
        ) as cursor:
            rows = [dict(row) for row in await cursor.fetchall()]
    for row in rows:
        row["shared"] = bool(row["shared"])
    return rows


async def delete_template(template_id: int, actor_id: int) -> bool:
    async with connect() as db:
        cursor = await db.execute(
            "DELETE FROM prime_guild_templates WHERE id = ? AND created_by = ?",
            (int(template_id), int(actor_id)),
        )
        changed = cursor.rowcount == 1
        await cursor.close()
        await db.commit()
    return changed


def register_routes(routes, *, authorize, read_json_body, json_error):
    @routes.get("/api/guild/{guild_id}/templates")
    async def templates_list(req: web.Request):
        session, _ = await authorize(req, management_tier="staff")
        try:
            return web.json_response({"templates": await list_templates(int(session["id"]))})
        except Exception:
            logger.exception("Could not list PRIME guild templates")
            return json_error(503, "templates_unavailable")

    @routes.post("/api/guild/{guild_id}/templates")
    async def templates_create(req: web.Request):
        session, guild = await authorize(req, write=True, management_tier="admin")
        try:
            body = await read_json_body(req)
        except (ValueError, UnicodeDecodeError):
            return json_error(400, "invalid_json")
        if not isinstance(body, dict):
            return json_error(400, "validation")
        try:
            item = await create_template(
                guild.id, int(session["id"]), body.get("name", ""),
                body.get("description", ""), body.get("shared") is True,
            )
            return web.json_response({"ok": True, "template": item}, status=201)
        except GuildTemplateError as error:
            return json_error(400, "validation", fields={"_": str(error)})
        except Exception:
            logger.exception("Could not create PRIME template for guild %s", guild.id)
            return json_error(503, "templates_unavailable")

    @routes.post("/api/guild/{guild_id}/templates/{template_id}/apply")
    async def templates_apply(req: web.Request):
        session, guild = await authorize(req, write=True, management_tier="admin")
        try:
            template_id = int(req.match_info["template_id"])
            body = await read_json_body(req)
            if not isinstance(body, dict):
                return json_error(400, "validation")
            expected_revision = int(body.get("revision"))
        except (KeyError, TypeError, ValueError, AttributeError, UnicodeDecodeError):
            return json_error(400, "validation")
        item = await get_template(template_id, int(session["id"]))
        if not item:
            return json_error(404, "template_not_found")
        safe = portable_settings(item.get("settings", {}))
        try:
            updated = await update_guild_settings(
                guild.id, expected_revision=expected_revision, **safe
            )
        except SettingsConflict as conflict:
            return json_error(409, "conflict", revision=conflict.current.get("revision"))
        except ValueError as error:
            return json_error(400, "validation", fields={"_": str(error)})
        return web.json_response({
            "ok": True,
            "applied": sorted(safe.keys()),
            "revision": updated["revision"],
            "warning": "تم استثناء معرفات القنوات والرتب والبيانات التشغيلية؛ راجع تعيين الموارد يدوياً.",
        })

    @routes.delete("/api/guild/{guild_id}/templates/{template_id}")
    async def templates_delete(req: web.Request):
        session, _ = await authorize(req, write=True, management_tier="admin")
        try:
            template_id = int(req.match_info["template_id"])
        except (TypeError, ValueError):
            return json_error(400, "validation")
        if not await delete_template(template_id, int(session["id"])):
            return json_error(404, "template_not_found_or_not_owner")
        return web.json_response({"ok": True})
