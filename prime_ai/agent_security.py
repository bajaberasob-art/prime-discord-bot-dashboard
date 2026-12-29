"""Server-side safety checks for PRIME actions, independent of provider output."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta

from .errors import AccessDenied


def guard_targets(guild, actor, bot_member, tool, targets, channel, safety):
    if safety.get("p1_paused"):
        raise AccessDenied("p1_paused")
    protected_channels = set(safety.get("protected_channel_ids", []))
    protected_roles = set(safety.get("protected_role_ids", []))
    for attr in ("id", "category_id", "parent_id"):
        if str(getattr(channel, attr, "")) in protected_channels:
            raise AccessDenied("protected_channel")
    role = targets.get("role")
    if role is not None:
        if str(role.id) in protected_roles or str(role.id) in safety.get("instant_role_ids", []):
            raise AccessDenied("protected_role")
        perms = getattr(role, "permissions", None)
        if any(getattr(perms, bit, False) for bit in
               ("administrator", "manage_guild", "manage_roles", "manage_channels",
                "manage_webhooks", "ban_members", "kick_members", "moderate_members")):
            raise AccessDenied("protected_role")
        if tool == "assign_role" and perms is not None:
            for member in (actor, bot_member):
                if member.id == guild.owner_id:
                    continue
                current = getattr(member, "guild_permissions", None)
                if current is None or not perms.is_subset(current):
                    raise AccessDenied("role_permission_escalation")
    member = targets.get("member")
    if member is not None:
        if member.id == guild.owner_id:
            raise AccessDenied("server_owner_protected")
        if member.id in (actor.id, bot_member.id):
            raise AccessDenied("protected_member")
        if getattr(getattr(member, "guild_permissions", None), "administrator", False):
            raise AccessDenied("protected_member")
        if any(str(item.id) in protected_roles for item in getattr(member, "roles", ())):
            raise AccessDenied("protected_member")


def binding(op):
    """Capture the request reviewed by the requester, excluding mutable status."""
    return tuple(str(op.get(k)) for k in (
        "operation_id", "guild_id", "channel_id", "user_id", "message_id",
        "request", "confirmation", "expires_at",
    )) + (json.dumps(op["steps"], sort_keys=True, ensure_ascii=False),)


def dedup_key(steps):
    identities = []
    for step in steps:
        args = dict(step["arguments"])
        if step["tool"] in {"ban_member", "unban_member", "kick_member", "timeout_member"}:
            args = {"user_id": str(int(args["user_id"]))}
        if step["tool"] in {"create_channel", "create_role"}:
            kind = step.get("layout", {}).get("kind", "text" if step["tool"] == "create_channel" else "role")
            args = {"kind": kind, "name": str(args["name"]).strip().casefold()}
        identities.append([step["tool"], args])
    return hashlib.sha256(json.dumps(identities, sort_keys=True).encode()).hexdigest()


async def reserve(db, op, now):
    """Called under BEGIN IMMEDIATE. Never hold a DB lock across Discord I/O."""
    await db.execute(
        "CREATE TABLE IF NOT EXISTS prime_ai_action_claims ("
        "guild_id INTEGER NOT NULL, fingerprint TEXT NOT NULL, operation_id TEXT NOT NULL,"
        "expires_at TEXT NOT NULL, PRIMARY KEY(guild_id, fingerprint))"
    )
    await db.execute(
        "DELETE FROM prime_ai_action_claims WHERE expires_at<=? AND NOT EXISTS ("
        "SELECT 1 FROM prime_ai_operations o WHERE o.operation_id=prime_ai_action_claims.operation_id "
        "AND o.status='RUNNING' AND o.expires_at>?)", (now.isoformat(), now.isoformat())
    )
    for step in op["steps"]:
        cursor = await db.execute(
            "INSERT OR IGNORE INTO prime_ai_action_claims VALUES (?,?,?,?)",
            (int(op["guild_id"]), dedup_key([step]), op["operation_id"],
             (now + timedelta(seconds=30)).isoformat()),
        )
        if cursor.rowcount != 1:
            return False
    return bool(op["steps"])


async def cancel_pending(db, guild_id, now):
    await db.execute("DELETE FROM prime_ai_pending_actions WHERE guild_id=?", (guild_id,))
    await db.execute(
        "UPDATE prime_ai_operations SET status='CANCELLED', error='p1_paused', "
        "updated_at=?, steps_json='[]' WHERE guild_id=? AND status='PENDING' "
        "AND request LIKE 'p1_agent:%'", (now, guild_id)
    )


def explicit_moderation(prompt):
    """Exact, single-target text only. Never infer a ban from 'احضر' or a reply."""
    text = prompt.strip().casefold()
    hit = re.fullmatch(r"(احظر|أحظر|بند|ban|اطرد|kick|تايم اوت|تايم أوت|timeout) +<@!?([0-9]{15,22})>"
                       r"(?: +([0-9٠-٩]{1,5}) *(دقيقة|دقائق|دقايق|د|m|min))?", text)
    if not hit:
        return None
    verb, uid, minutes, _ = hit.groups()
    args = {"user_id": uid}
    if verb in {"timeout", "تايم اوت", "تايم أوت"}:
        if not minutes or not 1 <= int(minutes) <= 10080:
            return None
        tool = "timeout_member"
        args["minutes"] = int(minutes)
    elif minutes:
        return None
    else:
        tool = "kick_member" if verb in {"اطرد", "kick"} else "ban_member"
    return {"tool": tool, "arguments": args}


def instant_allowed(guild, actor, safety, steps):
    if (not safety.get("enabled") or safety.get("dry_run", True) or safety.get("p1_paused")
            or len(steps) != 1 or "delete_days" in steps[0] or steps[0]["tool"] not in {"ban_member", "kick_member", "timeout_member", "rename_channel", "summon_member", "set_channel_mode"}):
        return False
    if actor.id == guild.owner_id:
        return safety.get("instant_owner") is True
    roles = set(safety.get("instant_role_ids", []))
    return any(role.id != guild.id and str(role.id) in roles and not getattr(role, "managed", True) for role in actor.roles)


def ban_history_days(steps, config):
    """A local-only modifier. Discord removes history across the entire guild."""
    if not any("delete_days" in step for step in steps):
        return 0
    days = steps[0].get("delete_days")
    if (len(steps) != 1 or steps[0]["tool"] != "ban_member"
            or type(days) is not int or not 1 <= days <= 7):
        raise AccessDenied("invalid_ban_history")
    access = config.get("access", {})
    policy = config.get("actions", {}).get("ban_member", {})
    if (config.get("safety", {}).get("protected_channel_ids") or access.get("blocked_channels")
            or access.get("allowed_channels") or policy.get("allowed_channels")):
        raise AccessDenied("protected_channels")
    return days
