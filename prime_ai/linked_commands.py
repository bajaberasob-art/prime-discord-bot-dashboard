"""Bridge AI tools to the existing Slash-command implementations and policies."""

from typing import Any

import discord
from routed_command_tree import MOVED_SLASH_PATHS

from .errors import AccessDenied

# Canonical Discord paths for reviewed leaves. Keep leaf policies too, since
# existing guilds and the original cog checks may still use the short names.
GROUPED_COMMANDS = {
    "role_members": "admin role_members",
    "bot_list": "admin bot_list",
    "no_role": "admin no_role",
    "member_stats": "admin member_stats",

    "dossier": "admin dossier",
    "bracket": "tournament bracket",
    "create_channel": "channels create_channel",
    "rename_channel": "channels rename_channel",
    "set_topic": "channels set_topic",
    "rename_voice": "channels rename_voice",
    "delete_channel": "channels delete_channel",
    "give_role": "admin give_role",
    "take_role": "admin take_role",
    "setnick": "admin setnick",
    "lock": "chat lock",
    "unlock": "chat unlock",
    "channel_list": "channels channel_list",
    "channelinfo": "tools channelinfo",
    "serverinfo": "tools serverinfo",
    "roleinfo": "tools roleinfo",
    "roles": "tools roles",
    "userinfo": "tools userinfo",
    "summon": "channels summon",
    "applications_pending": "services applications_pending",
    "application_view": "services application_view",
    "application_forms": "services application_forms",
    "application_form_create": "services application_form_create",
    "application_form_toggle": "services application_form_toggle",
}

_LINKED_COMMANDS = {
    "timeout_member": ("timeout", "Moderation"),
    "kick_member": ("kick", "SanctionsVoiceCog"),
    "ban_member": ("ban", "SanctionsVoiceCog"),
    "unban_member": ("unban", "SanctionsVoiceCog"),
}

# These actions still use PRIME's validated native executor, but have a matching
# Slash command whose per-guild enabled/role/channel policy must also be honored.
# Keep this bridge explicit: a similar-looking command is not automatically safe
# to treat as the same operation.
_COMMAND_POLICY_BINDINGS = {
    "summon_member": "summon",
    "summon_everyone": "summon",
    "create_channel": "create_channel",
    "rename_channel": "rename_channel",
    "set_channel_topic": "set_topic",
    "delete_channel": "delete_channel",
    "set_member_nickname": "setnick",
    "assign_role": "give_role",
    "remove_role": "take_role",
}

# Read-only AI routes share the saved policy of the equivalent Slash command,
# but keep their own bounded, read-only data implementation.
_READ_SKILL_POLICY_BINDINGS = {
    "fetch_channels": "channel_list",
    "fetch_channel": "channelinfo",
    "fetch_server_data": "serverinfo",
    "fetch_roles": "roles",
    "fetch_role": "roleinfo",
    "fetch_member": "userinfo",
}


def read_command_links():
    links = {GROUPED_COMMANDS.get(leaf, leaf): tool for tool, leaf in _READ_SKILL_POLICY_BINDINGS.items()}
    links.update({MOVED_SLASH_PATHS[path]: tool for path, tool in list(links.items()) if path in MOVED_SLASH_PATHS})
    return {**links, "rank": "query_leveling", "top": "query_leveling"}


async def ensure_command_policy_binding(
    guild: Any, actor: Any, channel: Any, command_name: str,
) -> None:
    """Apply the saved per-guild policy for one explicitly reviewed command."""
    from command_policy_service import CommandPolicyDenied, ensure_command_policy

    try:
        channel_id = getattr(channel, "id", None)
        await ensure_command_policy(guild.id, command_name, actor, channel_id)
        qualified = GROUPED_COMMANDS.get(command_name)
        if qualified:
            await ensure_command_policy(guild.id, qualified, actor, channel_id)
    except CommandPolicyDenied as error:
        raise AccessDenied(str(error)) from error


async def ensure_read_skill_command_policy(
    guild: Any, actor: Any, channel: Any, tool: str | None,
) -> None:
    """Apply a Slash policy only to read skills with an explicit reviewed link."""
    command_name = _READ_SKILL_POLICY_BINDINGS.get(str(tool or ""))
    if command_name is None:
        return
    await ensure_command_policy_binding(guild, actor, channel, command_name)


async def preflight_linked_action(
    bot: Any, guild: Any, actor: Any, channel: Any, step: dict, checked: dict,
):
    """Verify a linked policy and callable handler without performing a write."""
    tool = step["tool"]
    args = step["arguments"]
    linked = _LINKED_COMMANDS.get(tool)
    if tool == "set_channel_mode":
        linked = (
            "lock" if args.get("mode") == "read_only" else "unlock", "ChatJailCog",
        )
    policy_command = (
        linked[0] if linked is not None
        else _COMMAND_POLICY_BINDINGS.get(tool)
    )
    if linked is None and policy_command is None:
        return None

    await ensure_command_policy_binding(guild, actor, channel, policy_command)
    if tool == "rename_channel" and isinstance(checked.get("targets", {}).get("channel"), discord.VoiceChannel):
        await ensure_command_policy_binding(guild, actor, channel, "rename_voice")

    # Some PRIME AI tools have no equivalent Slash handler. For those with a
    # matching command above, return to the validated native executor only after
    # the corresponding per-guild Slash command policy has allowed the request.
    if linked is None:
        return None

    command_name, cog_name = linked
    get_cog = getattr(bot, "get_cog", None)
    cog = get_cog(cog_name) if callable(get_cog) else None
    method = {"timeout_member": "execute_timeout_command", "kick_member": "execute_kick_command",
              "ban_member": "execute_ban_command", "unban_member": "_unban_target",
              "set_channel_mode": "execute_channel_mode_command"}.get(tool)
    if cog is None or not callable(getattr(cog, method or "", None)):
        raise AccessDenied("linked_command_handler_unavailable")
    return cog



async def execute_linked_command(
    bot: Any, guild: Any, actor: Any, channel: Any, step: dict, checked: dict,
) -> str | None:
    """Reuse linked handlers where available and preserve matching Slash policies."""
    tool = step["tool"]
    args = step["arguments"]
    cog = await preflight_linked_action(bot, guild, actor, channel, step, checked)
    if cog is None:
        return None
    reason = str(args.get("reason") or "AIGES AI action requested")[:512]
    if tool == "timeout_member":
        target = checked["targets"]["member"]
        expires_at = await cog.execute_timeout_command(
            guild, target, int(args["minutes"]), reason,
        )
        return f"timeout_user={target.id}_until={expires_at.isoformat()}"
    if tool == "kick_member":
        target = checked["targets"]["member"]
        await cog.execute_kick_command(guild, actor, target, reason)
        return f"kicked_user={target.id}"
    if tool == "ban_member":
        target = checked["targets"]["member"]
        await cog.execute_ban_command(
            guild, actor, target, int(args.get("delete_days", 0)), reason,
        )
        return f"banned_user={target.id}"
    if tool == "unban_member":
        target = str(int(args["user_id"]))
        user = await cog._unban_target(guild, target, reason)
        if user is None:
            raise ValueError("ban_not_found")
        return f"unbanned_user={args['user_id']}"
    if tool == "set_channel_mode":
        target = checked["targets"]["channel"]
        await cog.execute_channel_mode_command(
            target, actor, open_channel=args["mode"] == "open",
        )
        return f"set_channel_mode={args['mode']}_channel_id={target.id}"
    return None
