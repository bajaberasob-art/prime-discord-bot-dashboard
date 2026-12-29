"""Read-only, actor-scoped awareness of the registered P1 capabilities.

These descriptions are not authorization, plans, or Discord results.
"""
from __future__ import annotations

import re
import unicodedata

from . import agent_tools

STATUS = {
    "enabled": "مفعّلة؛ صلاحيات الهدف والتأكيد تُفحص عند التنفيذ",
    "disabled": "موجودة لكن معطلة من الإعدادات",
    "admin_required": "موجودة لكن تتطلب إدارة مخوّلة",
    "role_restricted": "موجودة لكن سياسة الرتب لا تسمح لك حاليًا",
    "safety_paused": "موجودة لكن تنفيذ الإجراءات متوقف وفق سياسة الأمان",
    "unlinked": "مسجّلة في النظام لكن ليست مرتبطة بمسار وكيل مراجع",
}
_LOCAL_FEATURES = {
    "bulk_channel_style": ("تغيير أسماء وخطوط الأقسام والقنوات جماعيًا (معاينة وتأكيد)", "rename_channel"),
    "category_style_preview": ("عرض أسماء الأقسام ومعاينة زخرفتها بدون تعديل", "fetch_channels"),
}


def normalize(text):
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    value = re.sub(r"[ـً-ْ]", "", value).translate(str.maketrans("أإآىة", "ااايه"))
    return " ".join(value.strip().rstrip("؟?!.، ").split())


_BROAD = re.compile(
    r"(?:وش|ايش|شو|شنو|شن|ما|ماذا) (?:تقدر تسوي|تقدر تعمل|تستطيع فعله|تقدر عليه|ادواتك|"
    r"قدراتك|مهامك|وظيفتك)(?: (?:بشكل عام|بالضبط|في السيرفر|هنا))?"
    r"|(?:اعرض|عطني|اعطيني|اذكر|ورني) (?:كل |جميع )?(?:ادواتك|قدراتك|مهاراتك)"
    r"|(?:وش تقدر|ايش تقدر|ما هي قدراتك|ما هي ادواتك|what can you do|list your tools)"
)
_CATEGORY = r"(?:ال)?(?:اقسام|قسم|كات[ي]?[قجغ]ور[ي]?(?:ات|يات|جي)?|كاتورجي|قنوات|رومات)"
_RENAME = r"(?:تغير|تغيير|تعدل|تعديل|تزخرف|زخرفه|تعيد تسميه)"
_TARGETED = re.compile(
    rf"(?:هل )?(?:تقدر|ممكن|تستطيع) {_RENAME} (?:كل |جميع )?(?:اسماء |اسامي |خطوط |خط |شكل )?(?:كل |جميع )?{_CATEGORY}"
    r"(?: (?:بالسيرفر|في السيرفر|جماعيا|كلها|بنفس الاسماء))?"
)
_TIMEOUT = re.compile(
    r"(?:هل )?(?:تقدر|ممكن|تستطيع) (?:تعطي|تسوي|تعمل) (?:تايم اوت|timeout)"
    r"(?: (?:للناس|لناس|لاحد|لاعضاء|للاعضاء))?"
)


def query(text):
    """Only standalone, target-free questions; never consume actual commands."""
    value = normalize(text)
    value = re.sub(r"^(?:طيب|تمام|زين)[ ،,:]+", "", value, count=1)
    if _BROAD.fullmatch(value):
        return "all"
    if _TARGETED.fullmatch(value):
        return "bulk_channel_style"
    if _TIMEOUT.fullmatch(value):
        return "timeout_member"
    return None


def snapshot(catalog, config, member, *, registered_actions=None):
    rows = {}
    for key, tool in catalog.items():
        rows[key] = {"name": tool.label, "kind": "read" if tool.skill else "write",
                     "status": agent_tools.availability(tool, config, member)}
    # Future registry entries that have not passed the explicit agent allowlist
    # remain observable, but must not appear in routing offers.
    for key, row in (registered_actions or {}).items():
        if key not in rows:
            rows[key] = {"name": row.get("name", key), "kind": "write", "status": "unlinked"}
    for key, (label, dependency) in _LOCAL_FEATURES.items():
        if dependency in rows:
            rows[key] = {"name": label, "kind": rows[dependency]["kind"],
                         "status": rows[dependency]["status"]}
    return {"state": "known", "tools": rows}


def unavailable():
    return {"state": "unavailable", "tools": {}}


def visible_snapshot(value):
    """Reduce the server-generated snapshot to bounded, non-executable facts."""
    if not isinstance(value, dict) or value.get("state") != "known":
        return unavailable()
    rows = {}
    tools = value.get("tools")
    if not isinstance(tools, dict):
        return unavailable()
    for key, row in list(tools.items())[:60]:
        if (not isinstance(key, str) or not re.fullmatch(r"[a-z_]{1,60}", key)
                or not isinstance(row, dict) or not isinstance(row.get("status"), str)
                or row["status"] not in STATUS or not isinstance(row.get("kind"), str)
                or row["kind"] not in {"read", "write"}):
            continue
        rows[key] = {"name": str(row.get("name", ""))[:160],
                     "kind": row["kind"], "status": row["status"]}
    return {"state": "known", "tools": rows}


def answer(value, requested):
    value = visible_snapshot(value)
    if value["state"] != "known":
        return "تعذّر التحقق من قائمة أدواتي الآن. هذا لا يعني أنها غير موجودة. جرّب بعد قليل."
    tools = value["tools"]
    if requested != "all":
        row = tools.get(requested)
        if row is None:
            return "ما قدرت أتحقق من دعم هذه القدرة في سجل التشغيل الحالي."
        text = row["name"] + ": " + STATUS[row["status"]] + "."
        if requested == "bulk_channel_style" and row["status"] == "enabled":
            text += " أقدر أجهّز معاينة بالأسماء نفسها والخط الجديد بدون حذف أو إنشاء. التنفيذ يحتاج مراجعة وتأكيد وصلاحيات."
        return text
    lines = ["هذه قدراتي المسجّلة حاليًا، وتختلف إتاحتها حسب الإعدادات والصلاحيات:"]
    for status, title in [("enabled", "مفعّلة (التحقق لكل طلب)"), ("disabled", "معطلة"),
                          ("admin_required", "تتطلب إدارة"), ("role_restricted", "مقيدة بالرتب"),
                          ("safety_paused", "متوقفة بسياسة الأمان"), ("unlinked", "مسجلة وغير مرتبطة بالوكيل")]:
        labels = [row["name"] for row in tools.values() if row["status"] == status]
        if labels:
            lines.append(title + ": " + "، ".join(labels) + ".")
    lines.append("الأوامر الخاصة والمهام المجدولة لها مسارات تحقق منفصلة. ما أعتبر وجود أداة موافقة على تنفيذها.")
    return "\n".join(lines)
