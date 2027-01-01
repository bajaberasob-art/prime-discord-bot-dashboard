"""Schema-aware, explicitly selected, non-destructive AIGES backup recovery."""
from __future__ import annotations

import hashlib
import sqlite3
from collections import defaultdict

import database
import guild_backup as base
import guild_backup_assets as assets

Error = base.GuildBackupError
quote = base._quote


def _digest(raw):
    return hashlib.sha256(raw.encode("utf-8") if isinstance(raw, str) else raw).hexdigest()


def _category(table):
    if table.startswith(("profile_", "user_profile_", "aigon_")):
        return "store"
    if "image" in table or "asset" in table or "upload" in table:
        return "images"
    if table.startswith(("prime_ai_", "p1_")):
        return "ai"
    if "ticket" in table or "application" in table:
        return "tickets"
    if table.startswith(("user_level", "level", "users", "economy", "bank", "currency", "inventory")):
        return "economy"
    if "setting" in table or "config" in table or "command" in table:
        return "settings"
    return "other"


def _plan(conn, guild_id, backup, include_aigon):
    scoped = base._scope_tables(conn, include_aigon=include_aigon)
    if not include_aigon:
        scoped = {k: v for k, v in scoped.items() if k not in base._AIGON_TABLES}
    entries, plans = [], {}
    for table, payload in sorted(backup["tables"].items()):
        entry = {"table": table, "category": _category(table), "status": "blocked",
                 "rows": 0, "missing_columns": [], "ignored_columns": []}
        entries.append(entry)
        if table not in scoped:
            entry["reason"] = "جدول غير موجود أو خارج نطاق الصلاحيات؛ لن تتغير بياناته."
            continue
        if not isinstance(payload, dict):
            entry["reason"] = "بنية الجدول غير صالحة."
            continue
        info = conn.execute(f"PRAGMA table_info({quote(table)})").fetchall()
        current = [row[1] for row in info]
        pk = [row[1] for row in sorted((row for row in info if row[5]), key=lambda row: row[5])]
        cols, rows = payload.get("columns"), payload.get("rows")
        if (not isinstance(cols, list) or not all(isinstance(c, str) for c in cols)
                or len(cols) != len(set(cols)) or not isinstance(rows, list)):
            entry["reason"] = "الأعمدة أو الصفوف غير صالحة."
            continue
        entry["rows"] = len(rows)
        migrated_slot = table == "welcome_background_assets" and "slot" in current and "slot" not in cols
        if migrated_slot and all(isinstance(row, list) and len(row) == len(cols) for row in rows):
            # This table was historically one image per guild. It migrated to slot 1.
            cols = [*cols, "slot"]
            rows = [[*row, 1] for row in rows]
        entry["missing_columns"] = [c for c in current if c not in cols]
        entry["ignored_columns"] = [c for c in cols if c not in current]
        relation = scoped[table]
        scope_key = relation.get("scope_key")
        required = set(pk) | ({scope_key} if scope_key else {relation["child_key"]})
        required |= {row[1] for row in info if row[3] and row[4] is None}
        if not pk or not required.issubset(cols):
            entry["reason"] = "مفتاح السجل أو عمود إلزامي مفقود؛ لا يمكن دمجه بأمان."
            continue
        mapped = [c for c in current if c in cols]
        indices = [cols.index(c) for c in mapped]
        decoded, keys = [], set()
        try:
            for row in rows:
                if not isinstance(row, list) or len(row) != len(cols):
                    raise Error("صف غير صالح.")
                values = [base._decode_value(v) for v in row]
                record = dict(zip(mapped, (values[i] for i in indices)))
                if scope_key and (isinstance(record[scope_key], bool) or str(record[scope_key]) != str(guild_id)):
                    raise Error("يتضمن الجدول بيانات لسيرفر آخر.")
                key = tuple(record[c] for c in pk)
                if any(v is None for v in key) or key in keys:
                    raise Error("مفتاح سجل مفقود أو مكرر.")
                if table in assets.TABLES:
                    assets.source_for(table, record, backup.get("profile_assets", {}))
                keys.add(key)
                decoded.append(record)
        except (Error, TypeError, ValueError, OSError, KeyError) as exc:
            entry["reason"] = str(exc)
            continue
        entry["status"] = "compatible" if entry["missing_columns"] or entry["ignored_columns"] or cols != current or migrated_slot else "ready"
        entry["reason"] = ("سيتم دمج الأعمدة المشتركة وترك الأعمدة الجديدة كما هي."
                           if entry["status"] == "compatible" else "تطابق المخطط.")
        if migrated_slot:
            entry["reason"] = "رُحّلت صورة الترحيب القديمة إلى الخانة الأولى."
        plans[table] = (pk, mapped, decoded)
    return scoped, entries, plans


def preview(guild_id, raw, *, include_aigon=True):
    backup = base._parse_backup(raw, guild_id)
    conn = base._open_database()
    try:
        conn.execute("BEGIN")
        scoped, entries, plans = _plan(conn, guild_id, backup, include_aigon)
        return {"guild_id": str(guild_id), "digest": _digest(raw),
                "created_at": str(backup.get("created_at", "")),
                "tables": entries, "ready_count": len(plans),
                "preserved_tables": sorted(set(scoped) - set(backup["tables"])),
                "asset_count": len(backup.get("profile_assets", {})),
                "missing_asset_count": len(backup.get("missing_profile_assets", []))
                    if isinstance(backup.get("missing_profile_assets"), list) else 0,
                "mode": "merge", "strict_compatible": (
                    not backup.get("profile_assets")
                    and not any(backup["tables"].get(t, {}).get("rows") for t in assets.TABLES
                                if isinstance(backup["tables"].get(t), dict))
                    and not (not include_aigon and bool(backup["tables"].keys() & base._AIGON_TABLES))
                    and set(backup["tables"]) == set(base._scope_tables(
                        conn, include_aigon=bool(backup["tables"].keys() & base._AIGON_TABLES)))
                    and all(entry["status"] == "ready" for entry in entries))}
    finally:
        conn.close()


def _owned(conn, table, row, relation, guild_id):
    if relation.get("scope_key"):
        value = row[relation["scope_key"]]
        return not isinstance(value, bool) and str(value) == str(guild_id)
    parent, parent_key, child_key = (relation[k] for k in ("parent", "parent_key", "child_key"))
    return conn.execute(
        f"SELECT 1 FROM {quote(parent)} WHERE {quote(parent_key)}=? AND guild_id=?",
        (row[child_key], guild_id),
    ).fetchone() is not None


def _validate_references(conn, table, row, scoped, guild_id):
    groups = defaultdict(list)
    for fk in conn.execute(f"PRAGMA foreign_key_list({quote(table)})"):
        groups[fk[0]].append(fk)
    for parts in groups.values():
        parent = parts[0][2]
        scope = scoped.get(parent, {}).get("scope_key")
        if not scope or any(row[fk[3]] is None for fk in parts):
            continue
        # SQLite FK declarations can omit the target column (parent PK).
        parent_pk = [v[1] for v in sorted(
            (v for v in conn.execute(f"PRAGMA table_info({quote(parent)})") if v[5]), key=lambda v: v[5])]
        target = [fk[4] or parent_pk[fk[1]] for fk in parts]
        where = " AND ".join(f"{quote(c)}=?" for c in target)
        if not conn.execute(f"SELECT 1 FROM {quote(parent)} WHERE {where} AND {quote(scope)}=?",
                            (*[row[fk[3]] for fk in parts], guild_id)).fetchone():
            raise Error("علاقة بسجل خارج السيرفر أو غير مستعاد. اختر الجداول المرتبطة.", 409)


def restore(guild_id, raw, selected, *, expected_digest, include_aigon=True):
    """Update/insert selected rows by primary key; never delete unselected rows."""
    if not isinstance(selected, list) or not selected or len(selected) != len(set(selected)):
        raise Error("اختر الجداول المطلوبة من معاينة النسخة.")
    if _digest(raw) != expected_digest:
        raise Error("تغير ملف النسخة بعد المعاينة. أعد فحصه.", 409)
    backup = base._parse_backup(raw, guild_id)
    conn = base._open_database()
    created = []
    committed = False
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        scoped, entries, plans = _plan(conn, guild_id, backup, include_aigon)
        if not set(selected).issubset(plans):
            raise Error("أحد الأجزاء غير متوافق أو غير مسموح؛ أعد المعاينة.", 409)
        count = 0
        for table in base._foreign_key_order(conn, set(selected), scoped):
            pk, columns, records = plans[table]
            where = " AND ".join(f"{quote(c)}=?" for c in pk)
            for record in records:
                values = tuple(record[c] for c in pk)
                existing = conn.execute(f"SELECT * FROM {quote(table)} WHERE {where}", values).fetchone()
                if not _owned(conn, table, record, scoped[table], guild_id):
                    raise Error("سجل مرتبط بسيرفر آخر أو ينقصه سجل أب. لم تتغير البيانات.", 409)
                if table in assets.TABLES:
                    assets.recover(table, record, backup.get("profile_assets", {}), created)
                if existing is not None:
                    if not _owned(conn, table, existing, scoped[table], guild_id):
                        raise Error("تعارض مفتاح مع سيرفر آخر؛ لم تتغير البيانات.", 409)
                    change = [c for c in columns if c not in pk and c != scoped[table].get("scope_key")]
                    if change:
                        assignments = ", ".join(f"{quote(c)}=?" for c in change)
                        conn.execute(f"UPDATE {quote(table)} SET {assignments} WHERE {where}",
                                     (*[record[c] for c in change], *values))
                else:
                    conn.execute(f"INSERT INTO {quote(table)} ({', '.join(map(quote, columns))}) "
                                 f"VALUES ({', '.join('?' for _ in columns)})",
                                 tuple(record[c] for c in columns))
                updated = conn.execute(f"SELECT * FROM {quote(table)} WHERE {where}", values).fetchone()
                _validate_references(conn, table, updated, scoped, guild_id)
                count += 1
        conn.commit()
        committed = True
    except (sqlite3.Error, Error, IndexError, ValueError, OSError) as exc:
        conn.rollback()
        if isinstance(exc, Error):
            raise
        raise Error("تعذر دمج الأجزاء بسبب علاقة أو تعارض قاعدة البيانات؛ لم تُعتمد تغييرات.", 409) from exc
    finally:
        conn.close()
        if not committed:
            for path in created:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
    database.invalidate_guild_settings(guild_id)
    database._stats_cache.pop(guild_id, None)
    database.invalidate_command_cache(guild_id)
    database.LOG_ROUTING_CACHE.pop(guild_id, None)
    database.LOG_CATEGORY_SETTINGS_CACHE.pop(guild_id, None)
    return {"guild_id": str(guild_id), "table_count": len(selected), "row_count": count,
            "created_at": str(backup.get("created_at", "")), "mode": "merge"}
