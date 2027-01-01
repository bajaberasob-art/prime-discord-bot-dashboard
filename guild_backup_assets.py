"""Guild-owned profile files for portable backup; never follow arbitrary paths."""
from __future__ import annotations

import base64
import hashlib
import re
import uuid
from pathlib import Path

TABLES = {"user_profile_custom_backgrounds": "custom-backgrounds",
          "user_profile_custom_avatars": "custom-avatars"}
MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 40 * 1024 * 1024
_NAMES = re.compile(r"^[a-zA-Z0-9_-]{1,80}\.(png|jpe?g|webp|gif)$", re.I)


def _root():
    from profile_store_admin import profile_asset_root
    return profile_asset_root().resolve()


def profile_path(table, record):
    raw = record.get("asset_path")
    if not isinstance(raw, str):
        raise ValueError("مسار صورة غير صالح.")
    parts = raw.split("/")
    if (len(parts) != 4 or parts[:3] != [TABLES[table], str(record["guild_id"]), str(record["user_id"])]
            or not _NAMES.fullmatch(parts[3])):
        raise ValueError("مسار صورة خارج نطاق العضو والسيرفر.")
    root = _root()
    path = root.joinpath(*parts)
    # Refuse symlinks even if they point to another location under the root.
    if path.resolve() != path or root not in path.parents:
        raise ValueError("مسار صورة غير آمن.")
    return path


def collect(tables):
    files, missing, total = {}, [], 0
    for table in TABLES:
        item = tables.get(table, {})
        for values in item.get("rows", []):
            record = dict(zip(item["columns"], values))
            try:
                path = profile_path(table, record)
                if not path.is_file() or path.stat().st_size > MAX_FILE:
                    raise ValueError("ملف الصورة غير متاح.")
                with path.open("rb") as stream:
                    data = stream.read(MAX_FILE + 1)
                if not data or len(data) > MAX_FILE:
                    raise ValueError("حجم الصورة غير صالح.")
            except (OSError, ValueError, KeyError):
                missing.append({"table": table, "user_id": str(record.get("user_id", ""))})
                continue
            total += len(data)
            if total > MAX_TOTAL:
                raise ValueError("تجاوزت الصور حد النسخة الآمن. لا يمكن إنشاء نسخة جزئية.")
            files[record["asset_path"]] = {"sha256": hashlib.sha256(data).hexdigest(),
                                          "data": base64.b64encode(data).decode("ascii")}
    return files, missing


def source_for(table, record, assets):
    old = profile_path(table, record)
    key = record["asset_path"]
    if key not in assets:
        if not old.is_file() or not 0 < old.stat().st_size <= MAX_FILE:
            raise ValueError("الصورة غير موجودة في النسخة القديمة أو التخزين الحالي.")
        return None
    item = assets[key]
    if not isinstance(item, dict) or not isinstance(item.get("data"), str) or len(item["data"]) > (MAX_FILE * 4 // 3 + 8):
        raise ValueError("بيانات صورة غير صالحة.")
    try:
        data = base64.b64decode(item["data"], validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("تعذر قراءة بيانات الصورة.") from exc
    if not 0 < len(data) <= MAX_FILE or hashlib.sha256(data).hexdigest() != item.get("sha256"):
        raise ValueError("صورة تالفة أو غير متطابقة مع بصمتها.")
    return data


def _normalize(data, filename):
    from profile_store_admin import validate_static_image
    return validate_static_image(data, declared_mime="", filename=filename, max_bytes=MAX_FILE)


def recover(table, record, assets, created):
    # Even a legacy path-only reference must belong to the same guild/member.
    data = source_for(table, record, assets)
    if data is None:
        return
    old = profile_path(table, record)
    normalized = _normalize(data, old.name)
    old.parent.mkdir(parents=True, exist_ok=True)
    path = old.parent / (uuid.uuid4().hex + normalized["extension"])
    if path.resolve() != path:
        raise ValueError("مسار استعادة غير آمن.")
    with path.open("xb") as stream:
        created.append(path)
        stream.write(normalized["data"])
    record.update(asset_path=path.relative_to(_root()).as_posix(),
                  width=normalized["width"], height=normalized["height"])
