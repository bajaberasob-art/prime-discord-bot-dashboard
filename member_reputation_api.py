"""Dashboard API for PRIME's explicit member reputation ledger."""
from __future__ import annotations

import logging
import re

import discord
from aiohttp import web

import member_reputation

logger = logging.getLogger(__name__)


def register_routes(routes, *, authorize, read_json_body, json_error):
    @routes.get("/api/guild/{guild_id}/reputation")
    async def reputation_leaderboard(req: web.Request):
        _, guild = await authorize(req, management_tier="staff")
        try:
            rows = await member_reputation.get_leaderboard(
                guild.id, req.query.get("limit", 20)
            )
        except (TypeError, ValueError):
            return json_error(400, "validation")
        except Exception:
            logger.exception("Could not load reputation leaderboard for guild %s", guild.id)
            return json_error(503, "reputation_unavailable")
        return web.json_response({"leaderboard": rows, "limits": {
            "minimum_score": member_reputation.MIN_SCORE,
            "maximum_score": member_reputation.MAX_SCORE,
        }})

    @routes.get("/api/guild/{guild_id}/reputation/{user_id}")
    async def reputation_member(req: web.Request):
        _, guild = await authorize(req, management_tier="staff")
        raw_id = str(req.match_info.get("user_id", ""))
        if not re.fullmatch(r"[0-9]{15,22}", raw_id):
            return json_error(404, "not_found")
        try:
            result = await member_reputation.get_reputation(guild.id, int(raw_id))
        except Exception:
            logger.exception("Could not load member reputation for guild %s", guild.id)
            return json_error(503, "reputation_unavailable")
        return web.json_response({"reputation": result})

    @routes.post("/api/guild/{guild_id}/reputation")
    async def reputation_adjust(req: web.Request):
        session, guild = await authorize(req, write=True, management_tier="admin")
        try:
            body = await read_json_body(req)
        except (ValueError, UnicodeDecodeError):
            return json_error(400, "invalid_json")
        if not isinstance(body, dict):
            return json_error(400, "validation")
        raw_user_id = str(body.get("user_id", ""))
        if not re.fullmatch(r"[0-9]{15,22}", raw_user_id):
            return json_error(400, "validation", fields={"user_id": "معرّف العضو غير صالح."})
        try:
            target = guild.get_member(int(raw_user_id))
            if target is None:
                target = await guild.fetch_member(int(raw_user_id))
            if target.bot:
                return json_error(400, "validation", fields={"user_id": "لا يمكن تعديل سمعة حساب بوت."})
            result = await member_reputation.adjust_reputation(
                guild.id, target.id, int(session["id"]), body.get("delta"),
                body.get("reason", ""), body.get("idempotency_key", ""),
            )
        except member_reputation.ReputationError as error:
            return json_error(400, "validation", fields={"_": str(error)})
        except discord.NotFound:
            return json_error(400, "member_not_found")
        except discord.Forbidden:
            return json_error(403, "member_unavailable")
        except web.HTTPException:
            raise
        except Exception:
            logger.exception("Could not adjust member reputation in guild %s", guild.id)
            return json_error(503, "reputation_unavailable")
        return web.json_response({"ok": True, "event": result})
