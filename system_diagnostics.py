"""Read-only health summaries and narrow, explicitly requested recovery actions."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import runtime_diagnostics


def resources():
    rss, peak = runtime_diagnostics._process_memory_mb()
    try:
        free_mb = round(shutil.disk_usage(Path.cwd()).free / (1024 * 1024))
    except OSError:
        free_mb = None
    metrics = runtime_diagnostics.snapshot(window_seconds=300)
    lag = metrics["timings"].get("event_loop.lag", {}).get("p95_ms")
    queue = metrics["gauges"].get("analytics.queue_depth")
    # CPU is measured during the latest completed monitor interval.
    cpu = metrics["gauges"].get("process.cpu_percent")
    return {"memory_mb": rss, "peak_memory_mb": peak, "cpu_percent": cpu,
            "event_loop_p95_ms": lag, "analytics_queue": queue, "disk_free_mb": free_mb}


def report(*, connected, latency_ms, database_ok, provider_routes, permissions, resource_values, ai_enabled):
    """Fixed issue codes, no raw exceptions, token values, or Discord contents."""
    checks = []
    def add(code, title, state, detail, action=None):
        checks.append({"id": code, "title": title, "status": state, "detail": detail, "action": action})
    add("discord", "اتصال Discord", "ok" if connected else "error",
        f"زمن الاستجابة {latency_ms} ms." if connected and latency_ms is not None else
        "الاتصال قائم." if connected else "البوت غير متصل؛ افحص الاستضافة ورمز البوت من إعداداتها.")
    add("database", "قاعدة البيانات", "ok" if database_ok else "error",
        "استعلام القراءة نجح." if database_ok else "استعلام القراءة فشل؛ افحص التخزين والاتصال دون حذف البيانات.")
    missing = [label for label, value in permissions.items() if value is False]
    add("permissions", "صلاحيات البوت", "unknown" if not permissions else "warning" if missing else "ok",
        "تعذر التحقق من صلاحيات البوت." if not permissions else "صلاحيات ناقصة: " + "، ".join(missing) if missing else "الصلاحيات الأساسية متاحة. صلاحيات القنوات تُراجع حسب الميزة.",
        "security" if missing else None)
    if not ai_enabled:
        add("providers", "محرك الذكاء A1", "warning", "الذكاء غير مفعّل على هذا السيرفر.", "ai")
    elif not provider_routes:
        add("providers", "محرك الذكاء A1", "warning", "لا توجد قياسات مزودين بعد؛ اختبر الاتصال من صفحة A1.", "ai")
    else:
        cooling = sum(1 for p in provider_routes.values() if p.get("health") == "cooldown")
        add("providers", "محرك الذكاء A1", "warning" if cooling else "ok",
            f"{len(provider_routes)} مسار مقاس، {cooling} في فترة التهدئة. لا يُرسل الفحص طلبات مدفوعة.", "ai")
    lag = resource_values.get("event_loop_p95_ms")
    add("runtime", "استجابة المعالج", "unknown" if lag is None else "warning" if lag >= 250 else "ok",
        "لا توجد عينات حديثة." if lag is None else f"تأخر حلقة التشغيل (P95): {lag} ms.")
    disk = resource_values.get("disk_free_mb")
    add("disk", "مساحة التخزين", "unknown" if disk is None else "warning" if disk < 256 else "ok",
        "تعذر قياس المساحة." if disk is None else f"المتاح: {disk} MB. مساحة النظام ليست ضمان تخزين دائم.", "backup")
    summary = {state: sum(c["status"] == state for c in checks) for state in ("ok", "warning", "error", "unknown")}
    return {"checks": checks, "summary": summary, "resources": resource_values,
            "checked_at": int(time.time()), "provider_count": len(provider_routes)}
