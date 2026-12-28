"""Shared command-policy checks for Slash commands and PRIME AI actions."""

from database import get_command_policies
from routed_command_tree import LEGACY_SLASH_PATHS, MOVED_SLASH_PATHS


class CommandPolicyDenied(PermissionError):
    """A command is disabled or outside its configured role/channel scope."""


def resolve_command_policy(policies, name, fallback=None):
    name = str(name or "").lower()
    name = MOVED_SLASH_PATHS.get(name, name)
    return policies.get(name) or policies.get(LEGACY_SLASH_PATHS.get(name)) or policies.get(fallback) or {}


async def command_response_policy(interaction, leaf: str) -> dict:
    policies = await get_command_policies(interaction.guild.id)
    name = getattr(getattr(interaction, "command", None), "qualified_name", None)
    return resolve_command_policy(policies, name, leaf)


async def ensure_command_policy(
    guild_id: int,
    command_name: str,
    actor,
    channel_id: int | None,
) -> None:
    policy = resolve_command_policy(await get_command_policies(int(guild_id)), command_name)
    if not policy:
        return
    if not policy.get("enabled", True):
        raise CommandPolicyDenied("command_disabled")
    role_ids = {
        int(getattr(role, "id", 0))
        for role in getattr(actor, "roles", ())
        if getattr(role, "id", None) is not None
    }
    allowed_roles = {
        int(role_id) for role_id in policy.get("allowed_roles", ())
    }
    if allowed_roles and not role_ids.intersection(allowed_roles):
        raise CommandPolicyDenied("command_role_restricted")
    allowed_channels = {
        int(item) for item in policy.get("allowed_channels", ())
    }
    if allowed_channels and int(channel_id or 0) not in allowed_channels:
        raise CommandPolicyDenied("command_channel_restricted")
