"""Safely upsert selected Discord command groups without replacing unrelated commands."""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from routed_command_tree import SLASH_COMMAND_GROUPS

logger = logging.getLogger("CommandRegistration")

# Explicit allowlist for safe selective publication when broad Discord sync is
# disabled. Keep new feature commands here so they are not silently omitted
# from production registrations.
PRIME_SELECTIVE_COMMANDS = (
    "tools", "channels", "clean", "apply", "services", "manage", "sanctions", "event_create", "events", "event_cancel",
    "event_reward", "report_member", "reports_pending", "report_view",
)

RETIRED_GAME_COMMANDS = frozenset({
    "game", "arcade", "rob", "tournament", "mafia", "musical_chairs", "roulette_royale",
    "uno_visual", "buckshot", "bank_heist", "blind_vaults", "connect4_power",
    "scrim_open", "scrim_close", "scrim_split", "scrim_teams", "map_randomizer",
    "tournament_open", "tournament_close", "match_record", "standings", "bracket", "result",
})


async def remove_retired_game_commands(bot, guild=None):
    for command in await bot.tree.fetch_commands(guild=guild):
        if command.name in RETIRED_GAME_COMMANDS and command.to_dict().get("type", 1) == 1:
            if bot.tree.get_command(command.name) is None:
                await command.delete()


_SIGNATURE_FIELDS = (
    "name",
    "description",
    "type",
    "options",
    "default_member_permissions",
    "dm_permission",
)


def _option_signature(value):
    if isinstance(value, list):
        return [_option_signature(item) for item in value]
    if not isinstance(value, dict):
        return value
    defaults = {"required": False, "autocomplete": False, "options": [],
                "choices": [], "channel_types": [], "name_localizations": None,
                "description_localizations": None}
    result = {}
    for key, item in value.items():
        if key in defaults and (item == defaults[key] or item is None
                                 or (key.endswith("_localizations") and item == {})):
            continue
        result[key] = _option_signature(item)
    return result


def _signature(payload: dict[str, Any]) -> tuple[Any, ...]:
    permission = payload.get("default_member_permissions")
    return (
        payload.get("name"), payload.get("description"), payload.get("type", 1),
        _option_signature(payload.get("options") or []),
        None if permission is None else str(permission),
        payload.get("dm_permission") is not False,
    )


async def publish_command_groups(
    bot,
    command_names: Sequence[str],
    *,
    guild=None,
    refresh_existing: bool = False,
) -> bool:
    """Upsert only named local commands, preserving all unrelated Discord registrations."""
    try:
        local_commands = {}
        for raw_name in command_names:
            name = str(raw_name).strip()
            if not name:
                raise ValueError("command names must be non-empty")
            command = bot.tree.get_command(name)
            if command is None:
                raise RuntimeError(f"local /{name} command group is missing")
            local_commands[name] = command

        remote = await bot.tree.fetch_commands(guild=guild)
        existing = {command.name: command for command in remote
                    if command.to_dict().get("type", 1) == 1}
        if refresh_existing:
            # Refresh metadata for commands already published, without adding
            # unrelated roots or deleting unknown remote registrations.
            for name in existing:
                command = bot.tree.get_command(name)
                if command is not None and command.to_dict(bot.tree).get("type", 1) == 1:
                    local_commands.setdefault(name, command)
        updated = 0

        async def upsert(payload):
            if guild is None:
                return await bot.http.upsert_global_command(bot.application_id, payload)
            return await bot.http.upsert_guild_command(bot.application_id, int(guild.id), payload)

        # Only migrate explicitly routed children of these published groups.
        migrating = {}
        for groups in SLASH_COMMAND_GROUPS.values():
            for root, children in groups.items():
                if root not in {"services", "manage", "sanctions"} or root not in local_commands:
                    continue
                command = local_commands[root]
                declared = {child.name for child in getattr(command, "commands", [])}
                migrating.setdefault(root, set()).update(
                    child for child in children & declared
                    if child in existing and bot.tree.get_command(child) is None
                )

        for name in sorted(local_commands, key=lambda key: (key != "manage", key not in migrating)):
            command = local_commands[name]
            payload = command.to_dict(bot.tree)
            previous = existing.get(name)
            obsolete = sorted(migrating.get(name, ()))
            changed = not previous or _signature(previous.to_dict()) != _signature(payload)
            evicted = None
            if changed:
                # A full remote tree cannot accept a new root. Release only a
                # child whose replacement exists locally; restore on failure.
                if previous is None and len(existing) >= 100 and obsolete:
                    evicted = existing.pop(obsolete.pop(0))
                    await evicted.delete()
                try:
                    await upsert(payload)
                except Exception:
                    if evicted is not None:
                        old = evicted.to_dict()
                        await upsert({key: old[key] for key in (*_SIGNATURE_FIELDS, "nsfw", "integration_types", "contexts") if key in old})
                    raise
                updated += 1
                existing[name] = command
            # The grouped root now exists remotely; clean its obsolete roots.
            for child in obsolete:
                await existing[child].delete()
                existing.pop(child, None)

        logger.info(
            "AIGES selected command groups are registered (%s updated)",
            updated,
        )
        return True
    except Exception:
        logger.exception(
            "Cannot register selected AIGES command groups; unrelated remote commands are untouched"
        )
        return False

async def command_registration_report(bot, *, guild=None) -> dict[str, Any]:
    """Read-only comparison of local slash roots and their remote schemas."""
    local = {command.name: command for command in bot.tree.get_commands()
             if command.to_dict(bot.tree).get("type", 1) == 1}
    remote = {command.name: command for command in await bot.tree.fetch_commands(guild=guild)
              if command.to_dict().get("type", 1) == 1}
    common = local.keys() & remote.keys()
    changed = sorted(name for name in common
                     if _signature(local[name].to_dict(bot.tree)) != _signature(remote[name].to_dict()))
    return {
        "scope": "guild" if guild is not None else "global",
        "local_count": len(local), "remote_count": len(remote), "root_limit": 100,
        "missing": sorted(local.keys() - remote.keys()),
        "remote_only": sorted(remote.keys() - local.keys()),
        "changed": changed,
        "matched": sorted(common - set(changed)),
    }
