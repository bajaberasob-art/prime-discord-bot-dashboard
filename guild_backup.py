"""Portable, guild-scoped snapshots of PRIME's persisted SQLite data."""

from __future__ import annotations

import base64
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

import database
import guild_backup_assets


BACKUP_FORMAT = "prime-discord-guild-backup"
BACKUP_VERSION = 1
MAX_BACKUP_BYTES = 64 * 1024 * 1024
_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# These tables are scoped through their parent event rather than a guild_id
# column. Global streak stage definitions and personal dashboard themes are
# intentionally excluded from a per-server backup.
# Authentication and in-flight execution capabilities must never be revived.
_EXCLUDED_TABLES = {"profile_store_sessions", "profile_store_web_sessions",
                    "prime_ai_pending_actions", "prime_ai_operations", "ticket_close_jobs"}
_CHILD_TABLES = {
    "giveaway_entries": ("giveaways", "giveaway_id", "id"),
}
_AIGON_TABLES = {
    "aigon_shops", "aigon_roles", "aigon_orders", "aigon_leases", "aigon_preferences",
    "aigon_audit", "aigon_treasuries", "aigon_treasury_moves", "aigon_missions",
    "aigon_mission_claims", "aigon_activity_config", "aigon_activity_state",
}


class GuildBackupError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _quote(name: str) -> str:
    if not _IDENTIFIER_RE.fullmatch(name):
        raise GuildBackupError("اسم جدول غير صالح في ملف النسخة.")
    return f'"{name}"'


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [
        row[1]
        for row in conn.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
    ]


def _scope_tables(conn: sqlite3.Connection, *, include_aigon: bool = True) -> dict[str, dict[str, str | None]]:
    names = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    # Retired game tables may remain on upgraded installations; leave them untouched.
    names = {name for name in names if name not in _EXCLUDED_TABLES and not name.startswith(("prime_game_", "prime_arcade_", "prime_match_", "tournament", "scrim_"))}
    scoped: dict[str, dict[str, str | None]] = {}
    columns_by_table = {name: set(_table_columns(conn, name)) for name in names}

    for name, columns in columns_by_table.items():
        scope_key = "guild_id" if "guild_id" in columns else None
        if include_aigon and name in _AIGON_TABLES and "guild" in columns:
            scope_key = "guild"
        if scope_key:
            scoped[name] = {
                "parent": None,
                "parent_key": None,
                "child_key": None,
                "scope_key": scope_key,
            }

    for child, (parent, child_key, parent_key) in _CHILD_TABLES.items():
        if child not in names or parent not in names:
            continue
        if (
            child_key not in columns_by_table[child]
            or parent_key not in columns_by_table[parent]
            or "guild_id" not in columns_by_table[parent]
        ):
            raise GuildBackupError(
                "مخطط قاعدة البيانات لا يطابق علاقات النسخ الاحتياطي.",
                409,
            )
        scoped[child] = {
            "parent": parent,
            "parent_key": parent_key,
            "child_key": child_key,
        }

    return scoped


def _encode_value(value: Any) -> Any:
    if isinstance(value, bytes):
        return {
            "$prime_backup_binary": base64.b64encode(value).decode("ascii"),
        }
    if value is None or isinstance(value, (str, int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise GuildBackupError("تحتوي قاعدة البيانات على قيمة رقمية غير صالحة.", 409)
        return value
    raise GuildBackupError("تحتوي قاعدة البيانات على نوع بيانات لا يمكن نسخه.", 409)


def _decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        if set(value) != {"$prime_backup_binary"}:
            raise GuildBackupError("يحتوي ملف النسخة على قيمة غير صالحة.")
        encoded = value["$prime_backup_binary"]
        if not isinstance(encoded, str):
            raise GuildBackupError("يحتوي ملف النسخة على بيانات ثنائية غير صالحة.")
        try:
            return base64.b64decode(encoded, validate=True)
        except (ValueError, base64.binascii.Error) as error:
            raise GuildBackupError("تعذر قراءة صورة أو ملف من النسخة.") from error
    if value is None or isinstance(value, (str, int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise GuildBackupError("يحتوي ملف النسخة على قيمة رقمية غير صالحة.")
        return value
    raise GuildBackupError("يحتوي ملف النسخة على قيمة غير صالحة.")


def _open_database() -> sqlite3.Connection:
    path = database.ensure_db_directory(database.DB_NAME)
    conn = sqlite3.connect(path, timeout=database.DB_TIMEOUT)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {int(database.DB_TIMEOUT * 1000)}")
    return conn


def create_guild_backup(guild_id: int, *, include_aigon: bool = True) -> tuple[bytes, dict[str, int | str]]:
    """Return a consistent JSON snapshot containing only one guild's bot data."""
    conn = _open_database()
    try:
        conn.execute("BEGIN")
        scoped = _scope_tables(conn, include_aigon=include_aigon)
        tables: dict[str, dict[str, Any]] = {}
        total_rows = 0

        for table in sorted(scoped):
            columns = _table_columns(conn, table)
            relation = scoped[table]
            if relation["parent"] is None:
                rows = conn.execute(
                    f"SELECT * FROM {_quote(table)} WHERE {_quote(str(relation['scope_key']))} = ?",
                    (guild_id,),
                ).fetchall()
            else:
                parent = str(relation["parent"])
                parent_key = str(relation["parent_key"])
                child_key = str(relation["child_key"])
                rows = conn.execute(
                    f"SELECT child.* FROM {_quote(table)} AS child "
                    f"JOIN {_quote(parent)} AS parent "
                    f"ON child.{_quote(child_key)} = parent.{_quote(parent_key)} "
                    "WHERE parent.guild_id = ?",
                    (guild_id,),
                ).fetchall()
            tables[table] = {
                "columns": columns,
                "rows": [
                    [_encode_value(row[column]) for column in columns]
                    for row in rows
                ],
            }
            total_rows += len(rows)

        try:
            assets, missing_assets = guild_backup_assets.collect(tables)
        except ValueError as error:
            raise GuildBackupError(str(error), 413) from error
        backup = {
            "format": BACKUP_FORMAT,
            "version": BACKUP_VERSION,
            "guild_id": str(guild_id),
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tables": tables,
            "profile_assets": assets,
            "missing_profile_assets": missing_assets,
        }
        body = json.dumps(
            backup,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(body) > MAX_BACKUP_BYTES:
            raise GuildBackupError(
                "حجم النسخة يتجاوز الحد الآمن للتنزيل؛ لم يُنشأ ملف جزئي.",
                413,
            )
        return body, {
            "guild_id": str(guild_id),
            "table_count": len(tables),
            "row_count": total_rows,
            "asset_count": len(assets), "missing_asset_count": len(missing_assets),
            "created_at": backup["created_at"],
        }
    finally:
        conn.close()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise GuildBackupError("ملف النسخة يحتوي على حقول مكررة.")
        result[key] = value
    return result


def _foreign_key_order(
    conn: sqlite3.Connection,
    tables: set[str],
    scoped: dict[str, dict[str, str | None]],
) -> list[str]:
    dependencies: dict[str, set[str]] = {table: set() for table in tables}
    for child in tables:
        for row in conn.execute(f"PRAGMA foreign_key_list({_quote(child)})").fetchall():
            parent = row[2]
            if parent in tables and parent != child:
                dependencies[child].add(parent)
    for child, relation in scoped.items():
        parent = relation["parent"]
        if child in tables and parent in tables and parent:
            dependencies[child].add(parent)

    remaining = set(tables)
    ordered: list[str] = []
    while remaining:
        ready = sorted(
            table
            for table in remaining
            if not (dependencies[table] & remaining)
        )
        if not ready:
            raise GuildBackupError(
                "تحتوي قاعدة البيانات على علاقة دائرية تمنع استعادة آمنة.",
                409,
            )
        ordered.extend(ready)
        remaining.difference_update(ready)
    return ordered


def _parse_backup(raw: bytes | str, guild_id: int) -> dict[str, Any]:
    if isinstance(raw, bytes):
        if len(raw) > MAX_BACKUP_BYTES:
            raise GuildBackupError("حجم ملف النسخة أكبر من الحد المسموح.", 413)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise GuildBackupError("ملف النسخة ليس نص JSON صالحاً.") from error
    elif isinstance(raw, str):
        text = raw.lstrip("\ufeff")
        if len(text.encode("utf-8")) > MAX_BACKUP_BYTES:
            raise GuildBackupError("حجم ملف النسخة أكبر من الحد المسموح.", 413)
    else:
        raise GuildBackupError("ملف النسخة غير صالح.")

    try:
        backup = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
    except GuildBackupError:
        raise
    except (json.JSONDecodeError, UnicodeError) as error:
        raise GuildBackupError("تعذر قراءة ملف النسخة. اختر ملف JSON صالحاً.") from error

    if not isinstance(backup, dict):
        raise GuildBackupError("ملف النسخة غير صالح.")
    if backup.get("format") != BACKUP_FORMAT or backup.get("version") != BACKUP_VERSION:
        raise GuildBackupError(
            "صيغة النسخة غير مدعومة. استخدم ملفاً أُنشئ من لوحة AIGES.",
            409,
        )
    if isinstance(backup.get("guild_id"), bool) or str(backup.get("guild_id")) != str(guild_id):
        raise GuildBackupError(
            "هذه النسخة تخص سيرفراً آخر؛ لم يتم تغيير أي بيانات.",
            409,
        )
    if not isinstance(backup.get("tables"), dict):
        raise GuildBackupError("ملف النسخة لا يحتوي على بيانات جداول صالحة.")
    if not isinstance(backup.get("profile_assets", {}), dict):
        raise GuildBackupError("بنية صور البروفايل في النسخة غير صالحة.")
    return backup


def restore_guild_backup(guild_id: int, raw: bytes | str, *, include_aigon: bool = True) -> dict[str, int | str]:
    """Atomically replace only the selected guild's persisted bot rows."""
    backup = _parse_backup(raw, guild_id)
    conn = _open_database()
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")
        source_tables = backup["tables"]
        if backup.get("profile_assets") or any(source_tables.get(t, {}).get("rows")
               for t in guild_backup_assets.TABLES if isinstance(source_tables.get(t), dict)):
            raise GuildBackupError("تحتوي النسخة على صور بروفايل؛ استخدم الدمج الانتقائي لاستعادتها بأمان.", 409)
        has_aigon = bool(source_tables.keys() & _AIGON_TABLES)
        if has_aigon and not include_aigon:
            raise GuildBackupError("استعادة بيانات متجر AIGON متاحة لمالك السيرفر فقط.", 403)
        # Older exports never contained AIGON. Preserve its current rows when
        # importing them. An export that includes AIGON must include every table.
        scoped = _scope_tables(conn, include_aigon=has_aigon)

        if not {"aigon_activity_config", "aigon_activity_state"}.intersection(source_tables):
            for name in ("aigon_activity_config", "aigon_activity_state"):
                scoped.pop(name, None)
        if set(source_tables) != set(scoped):
            raise GuildBackupError(
                "مخطط النسخة مختلف عن قاعدة البيانات الحالية؛ لم يتم تغيير أي بيانات. "
                "أنشئ نسخة جديدة من إصدار AIGES الحالي.",
                409,
            )

        decoded: dict[str, list[tuple[Any, ...]]] = {}
        total_rows = 0
        for table in sorted(scoped):
            table_data = source_tables[table]
            if not isinstance(table_data, dict):
                raise GuildBackupError("بيانات أحد الجداول في النسخة غير صالحة.")
            columns = _table_columns(conn, table)
            source_columns = table_data.get("columns")
            # Only these explicitly known, nullable AIGON additions may be
            # absent in backups from before color priority / catalog recovery.
            optional = {"color_anchor", "color_ceiling"} if table == "aigon_shops" else (
                {"catalog", "channel", "message", "color_anchor", "color_ceiling"} if table == "aigon_audit" else set())
            missing = [column for column in columns if isinstance(source_columns, list) and column not in source_columns]
            if (source_columns != columns and (not isinstance(source_columns, list)
                    or not set(missing) <= optional
                    or source_columns != [column for column in columns if column not in missing])):
                raise GuildBackupError(
                    "أعمدة النسخة لا تطابق قاعدة البيانات الحالية؛ لم يتم تغيير أي بيانات.",
                    409,
                )
            rows = table_data.get("rows")
            if not isinstance(rows, list):
                raise GuildBackupError("صفوف أحد الجداول في النسخة غير صالحة.")

            decoded_rows = []
            for row in rows:
                if not isinstance(row, list) or len(row) != len(source_columns):
                    raise GuildBackupError("أحد صفوف النسخة غير صالح.")
                by_column = dict(zip(source_columns, map(_decode_value, row)))
                values = tuple(by_column.get(column) for column in columns)
                relation = scoped[table]
                if relation["parent"] is None:
                    guild_value = values[columns.index(str(relation["scope_key"]))]
                    if isinstance(guild_value, bool) or str(guild_value) != str(guild_id):
                        raise GuildBackupError(
                            "تحتوي النسخة على بيانات لسيرفر آخر؛ لم يتم تغيير أي بيانات.",
                            409,
                        )
                decoded_rows.append(values)
            decoded[table] = decoded_rows
            total_rows += len(decoded_rows)

        # Ensure rows without guild_id still belong to parent events in this file.
        for child, relation in scoped.items():
            parent = relation["parent"]
            if parent is None:
                continue
            parent_columns = _table_columns(conn, str(parent))
            child_columns = _table_columns(conn, child)
            parent_index = parent_columns.index(str(relation["parent_key"]))
            child_index = child_columns.index(str(relation["child_key"]))
            parent_ids = {row[parent_index] for row in decoded[str(parent)]}
            if any(
                row[child_index] not in parent_ids
                for row in decoded[child]
            ):
                raise GuildBackupError(
                    "تحتوي النسخة على تسجيل غير مرتبط ببيانات السيرفر.",
                    409,
                )

        ordered = _foreign_key_order(conn, set(scoped), scoped)

        # Remove related event entries before deleting their parent rows.
        for child, relation in scoped.items():
            parent = relation["parent"]
            if parent is None:
                continue
            conn.execute(
                f"DELETE FROM {_quote(child)} "
                f"WHERE {_quote(str(relation['child_key']))} IN ("
                f"SELECT {_quote(str(relation['parent_key']))} "
                f"FROM {_quote(str(parent))} WHERE guild_id = ?)",
                (guild_id,),
            )

        # Child tables with declared foreign keys are deleted before parents.
        for table in reversed(ordered):
            if scoped[table]["parent"] is None:
                conn.execute(
                    f"DELETE FROM {_quote(table)} WHERE {_quote(str(scoped[table]['scope_key']))} = ?",
                    (guild_id,),
                )

        for table in ordered:
            columns = _table_columns(conn, table)
            if not decoded[table]:
                continue
            column_sql = ", ".join(_quote(column) for column in columns)
            placeholders = ", ".join("?" for _ in columns)
            conn.executemany(
                f"INSERT INTO {_quote(table)} ({column_sql}) "
                f"VALUES ({placeholders})",
                decoded[table],
            )

        conn.commit()
        database.invalidate_guild_settings(guild_id)
        database._stats_cache.pop(guild_id, None)
        database.invalidate_command_cache(guild_id)
        database.LOG_ROUTING_CACHE.pop(guild_id, None)
        database.LOG_CATEGORY_SETTINGS_CACHE.pop(guild_id, None)
        return {
            "guild_id": str(guild_id),
            "table_count": len(scoped),
            "row_count": total_rows,
            "created_at": str(backup.get("created_at", "")),
        }
    except GuildBackupError:
        conn.rollback()
        raise
    except sqlite3.IntegrityError as error:
        conn.rollback()
        raise GuildBackupError(
            "تعذر الاستعادة بسبب تعارض في السجلات أو اختلاف مخطط البيانات. "
            "لم يتم تغيير أي بيانات.",
            409,
        ) from error
    except sqlite3.Error as error:
        conn.rollback()
        raise GuildBackupError(
            "تعذر استعادة النسخة من قاعدة البيانات؛ لم يتم اعتماد أي تغيير.",
            409,
        ) from error
    finally:
        conn.close()

