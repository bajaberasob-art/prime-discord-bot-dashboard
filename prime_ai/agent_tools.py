"""P1 tool discovery. Command inventory is descriptive, never executable."""
from __future__ import annotations

import re

from .agent_actions import LOCAL_ONLY
from dataclasses import dataclass

# Only explicit, reviewed IDs. An extra dashboard row cannot install a handler.
WRITES = frozenset("""
summon_member summon_everyone send_message reply_message edit_message delete_message add_reaction
create_channel rename_channel set_channel_topic delete_channel set_channel_mode set_member_nickname
create_role edit_role delete_role assign_role remove_role
timeout_member kick_member ban_member unban_member
""".split())

READS = {
    "fetch_server_data": ("SERVER_INFO", "معلومات السيرفر"),
    "fetch_member": ("MEMBER_INFO", "معلومات عضو"),
    "fetch_members": ("MEMBER_INFO", "قائمة الأعضاء"),
    "fetch_role": ("ROLE_INFO", "معلومات رتبة"),
    "fetch_roles": ("ROLE_INFO", "قائمة الرتب"),
    "fetch_channel": ("CHANNEL_INFO", "معلومات قناة"),
    "fetch_channels": ("CHANNEL_INFO", "قائمة القنوات"),
    "query_leveling": ("CHECK_LEVEL", "المستوى والخبرة"),
    "query_streak": ("CHECK_STREAK", "الستريك"),
    "query_subscription": ("CHECK_SUBSCRIPTION", "الاشتراك"),
    "query_analytics": ("SERVER_ANALYTICS", "تحليلات السيرفر"),
}


@dataclass(frozen=True)
class Tool:
    key: str
    label: str
    risk: str
    permissions: tuple[str, ...]
    arguments: tuple[tuple[str, str], ...]
    enabled: bool
    skill: str = ""

    def summary(self):
        return {"name": self.label, "inputs": dict(self.arguments), "risk": self.risk,
                "permissions": list(self.permissions)}


def catalog(actions, schemas, skills, config):
    result = {}
    for key, row in actions.items():
        if key not in WRITES or key not in schemas or row.get("handler") != key:
            continue
        policy = config.get("actions", {}).get(key, {})
        result[key] = Tool(
            key, row["name"], row["risk"],
            (row["discord_permission"], *row.get("additional_discord_permissions", [])),
            tuple(schemas[key].items()), policy.get("enabled") is True,
        )
    for skill in skills:
        for key in skill["actions"]:
            if key not in READS:
                continue
            permissions = (skill["required_permission"], skill["action_permissions"].get(key))
            inputs = {"limit": "optional_integer"} if key == "fetch_members" else schemas[key]
            result[key] = Tool(
                key, READS[key][1], "READ", tuple(dict.fromkeys(filter(None, permissions))),
                tuple(inputs.items()), skill["enabled"] is True and skill.get("available", True) and key in skill["allowed_actions"],
                skill["key"],
            )
    return result


def availability(tool, config, member):
    """Describe preflight eligibility; never replace per-target authorization."""
    from server_command_access import administrator
    if not tool.enabled:
        return "disabled"
    # Reads retain their existing skill policy/permission checks at execution.
    if tool.skill:
        return "enabled"
    if not administrator(getattr(member, "guild", None), member):
        return "admin_required"
    roles = {str(role.id) for role in member.roles}
    allowed = config.get("actions", {}).get(tool.key, {}).get("allowed_roles")
    if allowed and not roles.intersection(allowed):
        return "role_restricted"
    safety = config.get("safety", {})
    if (not safety.get("enabled") or safety.get("p1_paused")
            or not safety.get("prompt_injection_protection", True)
            or not safety.get("mass_action_protection", True)):
        return "safety_paused"
    return "enabled"


def offers(tools, config, member):
    """Pre-filter obvious denials. Target permissions are checked after resolution."""
    writes, reads = {}, {}
    for key, tool in tools.items():
        if key in LOCAL_ONLY or availability(tool, config, member) != "enabled":
            continue
        if tool.skill:
            reads[key] = tool.label
        else:
            writes[key] = tool.summary()
    return writes, reads


def read_request(tool, text, detected, *, reply_id=None):
    """Keep richer local rank/top queries. Never let the model supply a target."""
    if not tool.enabled or not tool.skill or tool.key not in READS:
        return None
    key = tool.key
    patterns = {"fetch_member": r"<@!?(\d{15,22})>", "fetch_role": r"<@&(\d{15,22})>",
                "fetch_channel": r"<#(\d{15,22})>"}
    member_queries = {"query_leveling", "query_subscription", "query_streak"}
    pattern = patterns.get(key, patterns["fetch_member"] if key in member_queries else None)
    ids = set(re.findall(pattern, text)) if pattern else set()
    if len(ids) > 1:
        return None
    if reply_id and key == "fetch_member":
        if ids and ids != {str(reply_id)}:
            return None
        if not ids and not (detected or {}).get("arguments", {}).get("target_query"):
            return {"intent": READS[key][0], "skill_key": tool.skill, "tool": key,
                    "arguments": {"entity_id": str(reply_id)}}
    if detected and detected.get("tool") == key and detected.get("skill_key") == tool.skill:
        return detected
    args = {}
    if key in patterns:
        if len(ids) != 1:
            return None
        args["entity_id"] = ids.pop()
    elif key in member_queries:
        if ids:
            args["user_id"] = ids.pop()
        else:
            args["scope"] = "self"
    return {"intent": READS[key][0], "skill_key": tool.skill, "tool": key, "arguments": args}


def inventory(bot, guild, reviewed):
    """Include loaded global and guild commands plus prefix commands and aliases."""
    from .linked_commands import read_command_links
    from .agent_services import SERVICE_LINKS
    links = {name: "خدمة · " + label for name, label in SERVICE_LINKS.items()}
    links.update(read_command_links())
    links.update({row.get("qualified_name", row["command_name"]): row["tool"] for row in reviewed})
    rows = set()
    for scope in (None, guild):
        label = "guild" if scope else "global"
        for command in bot.tree.walk_commands(guild=scope):
            if hasattr(command, "commands"):
                continue
            name = command.qualified_name
            link = links.get(name) if scope is None else None
            rows.add(f"{label} /{name}" + (f" → {link}" if link else ""))
        if callable(getattr(bot.tree, "get_commands", None)):
            for command in bot.tree.get_commands(guild=scope):
                kind = getattr(getattr(command, "type", None), "name", "")
                if kind in {"user", "message"}:
                    rows.add(f"{label} {kind} {command.name}")
    for command in bot.walk_commands():
        aliases = ", ".join(command.aliases)
        rows.add(f"text {command.qualified_name}" + (f" ({aliases})" if aliases else ""))
    return sorted(rows)


def page(rows, number):
    pages = max(1, (len(rows) + 9) // 10)
    index = min(pages, max(1, number))
    return "\n".join([f"{len(rows)} · {index}/{pages}", *(
        row[:170] for row in rows[(index - 1) * 10:index * 10]
    )])


def matches_result(step, result):
    """Reject missing or mismatched executor receipts before reporting success."""
    if not isinstance(result, str):
        return False
    tool = step["tool"]
    args = step["arguments"]
    created = {
        "summon_member": "summoned_message_id", "summon_everyone": "summoned_message_id",
        "send_message": "sent_message_id", "reply_message": "replied_message_id",
        "create_channel": "created_channel_id", "create_role": "created_role_id",
    }
    if tool in created:
        return bool(re.fullmatch(created[tool] + r"=[1-9][0-9]*", result))
    if tool == "timeout_member":
        return bool(re.fullmatch(r"timeout_user=" + re.escape(str(args["user_id"])) + r"_until=.+", result))
    if tool in {"assign_role", "remove_role"}:
        return result == f"{tool}_user={args['user_id']}_role={args['role_id']}"
    if tool == "set_channel_mode":
        return result == f"set_channel_mode={args['mode']}_channel_id={args['channel_id']}"
    fields = {
        "edit_message": ("edited_message_id", "message_id"),
        "delete_message": ("deleted_message_id", "message_id"),
        "add_reaction": ("reacted_message_id", "message_id"),
        "rename_channel": ("renamed_channel_id", "channel_id"),
        "set_channel_topic": ("updated_topic_channel_id", "channel_id"),
        "delete_channel": ("deleted_channel_id", "channel_id"),
        "set_member_nickname": ("changed_member_nickname", "user_id"),
        "edit_role": ("edited_role_id", "role_id"),
        "delete_role": ("deleted_role_id", "role_id"),
        "kick_member": ("kicked_user", "user_id"),
        "ban_member": ("banned_user", "user_id"),
        "unban_member": ("unbanned_user", "user_id"),
    }
    if tool not in fields:
        return False
    prefix, key = fields[tool]
    return result == f"{prefix}={args[key]}"
