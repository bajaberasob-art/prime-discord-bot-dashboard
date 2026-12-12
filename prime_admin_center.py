"""Unified read-only PRIME administration center built from existing subsystems."""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timezone

import aiosqlite
import discord
import prime_operations_automation as automation
from aiohttp import web

import prime_ai_knowledge
from database import connect, get_guild_settings, get_recent_warnings, get_ticket_overview_metrics

logger = logging.getLogger(__name__)


async def _safe(label, awaitable, fallback):
    try:
        return await awaitable
    except Exception:
        logger.exception("Admin center component %s is unavailable", label)
        return fallback


async def _ticket_sla_watch(guild_id: int, threshold_minutes: int = 60):
    """Read-only first-response watch; never closes or modifies a ticket."""
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            """SELECT id, user_id, subject, priority, opened_at
               FROM tickets
               WHERE guild_id = ? AND status != 'closed'
                 AND first_response_at IS NULL
                 AND opened_at <= datetime('now', ?)
               ORDER BY CASE priority
                   WHEN 'urgent' THEN 0 WHEN 'high' THEN 1
                   WHEN 'normal' THEN 2 ELSE 3 END,
                   opened_at ASC
               LIMIT 10""",
            (int(guild_id), f"-{int(threshold_minutes)} minutes"),
        ) as cursor:
            rows = [dict(row) for row in await cursor.fetchall()]
        async with db.execute(
            """SELECT COUNT(*) FROM tickets
               WHERE guild_id = ? AND status != 'closed'
                 AND first_response_at IS NULL
                 AND opened_at <= datetime('now', ?)""",
            (int(guild_id), f"-{int(threshold_minutes)} minutes"),
        ) as cursor:
            count = int((await cursor.fetchone())[0] or 0)
    return {"threshold_minutes": int(threshold_minutes), "overdue_count": count, "items": rows}


def register_routes(routes, *, authorize, json_error, management_check=None):
    @routes.get("/api/guild/{guild_id}/operations-config")
    async def operations_config(req):
        _, guild = await authorize(req, management_tier="admin")
        config = await automation.get_config(guild.id)
        config["channel_id"] = str(config["channel_id"])
        config["guild_id"] = str(guild.id)
        return web.json_response({"config": config, "channels": [
            {"id": str(ch.id), "name": ch.name} for ch in guild.text_channels
            if guild.me and ch.permissions_for(guild.me).view_channel
            and ch.permissions_for(guild.me).send_messages
        ]})

    @routes.post("/api/guild/{guild_id}/operations-config")
    async def update_operations_config(req):
        _, guild = await authorize(req, write=True, management_tier="admin")
        try:
            data = await req.json()
            enabled = data["enabled"]
            channel_id = int(data["channel_id"])
            sla = int(data["sla_minutes"])
            alert = int(data["alert_minutes"])
            report = int(data["report_hours"])
            if type(enabled) is not bool or sla not in (15,30,60,120,240) or alert not in (30,60,120,240,1440) or report not in (24,168):
                raise ValueError()
        except (ValueError, TypeError, KeyError, AttributeError):
            return json_error(400, "invalid_operations_config")
        channel = guild.get_channel(channel_id)
        if enabled and (not isinstance(channel, discord.TextChannel) or not guild.me
            or not channel.permissions_for(guild.me).view_channel
            or not channel.permissions_for(guild.me).send_messages
            or channel.permissions_for(guild.default_role).view_channel):
            return json_error(400, "private_operations_channel_required")
        if not enabled:
            channel_id = channel_id if isinstance(channel, discord.TextChannel) else 0
        await automation.save_config(guild.id, channel_id, enabled, sla, alert, report)
        return web.json_response({"ok": True})

    @routes.get("/api/guild/{guild_id}/control-center")
    async def control_center(req: web.Request):
        session, guild = await authorize(req, management_tier="staff")
        try:
            threshold = int(req.query.get("sla_minutes", "60"))
        except (TypeError, ValueError):
            raise web.HTTPBadRequest(text="Invalid SLA threshold")
        if threshold not in (15, 30, 60, 120, 240):
            raise web.HTTPBadRequest(text="Invalid SLA threshold")
        unavailable = []

        async def component(label, awaitable, fallback):
            try:
                return await awaitable
            except Exception:
                logger.exception("Admin center component %s is unavailable", label)
                unavailable.append(label)
                return fallback

        can_manage_templates = bool(
            await management_check(session, guild, "admin")
        ) if management_check else False

        async def applications():
            from community_applications_store import get_application_statistics
            return await get_application_statistics(guild.id)

        async def reports():
            from cogs.community_reports import list_open_reports
            return await list_open_reports(guild.id, 10)

        async def tickets():
            return await get_ticket_overview_metrics(guild.id)

        async def knowledge():
            return await prime_ai_knowledge.list_sources(guild.id)

        settings_snapshot, apps, open_reports, ticket_data, sources, warnings, sla = await asyncio.gather(
            component("settings", get_guild_settings(guild.id), {"revision": 0}),
            component("applications", applications(), {}),
            component("reports", reports(), []),
            component("tickets", tickets(), {}),
            component("knowledge", knowledge(), []),
            component("warnings", get_recent_warnings(guild.id, 10), []),
            component("ticket_sla", _ticket_sla_watch(guild.id, threshold), {"threshold_minutes": threshold, "overdue_count": 0, "items": []}),
        )
        latency = getattr(req.app.get("bot"), "latency", None)
        latency_ms = round(float(latency) * 1000) if latency is not None and math.isfinite(float(latency)) else None
        alerts = []
        if "ticket_sla" not in unavailable and sla["overdue_count"]:
            alerts.append({"key": "sla", "severity": "warning", "count": sla["overdue_count"], "label": "تذاكر تجاوزت مهلة الرد"})
        pending = int(apps.get("pending", 0) or 0) + int(apps.get("reviewing", 0) or 0)
        if "applications" not in unavailable and pending:
            alerts.append({"key": "applications", "severity": "info", "count": pending, "label": "طلبات تنتظر المراجعة"})
        if "reports" not in unavailable and open_reports:
            alerts.append({"key": "reports", "severity": "warning", "count": len(open_reports), "label": "بلاغات مفتوحة ضمن آخر عشرة سجلات"})
        if unavailable:
            alerts.append({"key": "health", "severity": "warning", "count": len(unavailable), "label": "أنظمة لم تستجب"})
        return web.json_response({
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "alerts": alerts,
            "unavailable_components": sorted(unavailable),
            "settings_revision": int(settings_snapshot.get("revision", 0) or 0),
            "can_manage_templates": can_manage_templates,
            "guild": {
                "id": str(guild.id),
                "name": guild.name,
                "members": int(getattr(guild, "member_count", 0) or 0),
                "channels": len(getattr(guild, "channels", ())),
                "roles": max(0, len(getattr(guild, "roles", ())) - 1),
            },
            "tickets": {
                "active": int(ticket_data.get("active_tickets", 0) or 0),
                "total": int(ticket_data.get("total_tickets", 0) or 0),
                "average_rating": ticket_data.get("average_rating"),
                "average_response_seconds": (ticket_data.get("overview") or {}).get("avg_response"),
                "staff": ticket_data.get("staff_leaderboard", [])[:5],
            },
            "applications": apps,
            "reports": {"open": len(open_reports), "recent": open_reports[:5]},
            "ticket_sla": sla,
            "knowledge": {
                "total": len(sources),
                "enabled": sum(1 for item in sources if item.get("enabled")),
            },
            "warnings": {"recent": len(warnings), "items": warnings[:5]},
            "runtime": {
                "latency_ms": latency_ms,
                "status": "online" if latency_ms is not None else "unknown",
            },
        })
