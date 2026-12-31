"""Discord visibility and server-side checks for server management commands."""
import discord

# Discord applies default permissions at the root of a command group.
ADMIN_GROUPS = {"clean", "admin", "channels", "chat", "jail", "manage", "memory", "sanctions", "security", "subscription"}
ADMIN_COMMANDS = {
    "announce", "backup_structure", "give_points", "take_points", "اعطاء_نقاط", "سحب_نقاط",
    "give_level", "take_level", "giveaway", "event_create", "event_reward", "event_cancel",
    "match_record", "tournament_open", "tournament_close", "scrim_split", "scrim_open", "scrim_teams", "setup_voice",
    "setup_roles", "setup_rules", "take_level", "application_panel", "applications_export",
    "application_forms", "application_view", "steal_emoji", "steal_sticker",
    "slowmode", "timeout", "untimeout", "warnings", "deafen", "undeafen", "mute", "unmute",
    "vkick", "vmute", "vunmute",
    "setup_tickets", "setup_counters", "setup_captcha", "set_leaderboard_channel",
    "summon", "summon_everyone", "set_prefix", "set_setting", "say", "radio", "stop_radio",
    "p1channel", "p1security", "p1commands", "p1jobs", "p1check",
    "application_form_create", "application_form_toggle", "applications_pending",
    "report_view", "reports_pending", "report_close", "report_resolve",
    "tournament_match", "lockdown", "clear", "nuke", "purge", "warn", "unwarn",
}
ADMIN_MODULES = {
    "cogs.admin", "cogs.admin_advanced", "cogs.moderation", "cogs.sanctions_voice",
    "cogs.security", "cogs.chat_jail",
}
MANAGEMENT_PERMISSIONS = (
    "administrator", "manage_guild", "manage_channels", "manage_roles", "manage_messages",
    "manage_webhooks", "manage_threads", "manage_nicknames", "manage_events", "manage_expressions",
    "ban_members", "kick_members", "moderate_members", "move_members", "mute_members", "deafen_members",
    "view_audit_log",
)


def administrator(guild, member):
    if guild is None or member is None:
        return False
    owner = getattr(guild, "owner_id", None)
    return (owner is not None and getattr(member, "id", None) == owner
            or bool(getattr(getattr(member, "guild_permissions", None), "administrator", False)))


def admin_path(path):
    root, _, leaf = path.partition(" ")
    return (root in ADMIN_GROUPS or (leaf or root) in ADMIN_COMMANDS
            or path in {"memory save", "memory delete", "memory edit",
                        "subscription settings", "subscription template", "tournament result"})


def restricted(command):
    name = str(getattr(command, "qualified_name", None) or getattr(command, "name", "")).lower()
    if admin_path(name):
        return True
    callback = getattr(command, "callback", None)
    if getattr(callback, "__module__", "") in ADMIN_MODULES:
        return True
    permissions = getattr(command, "default_permissions", None)
    return isinstance(permissions, discord.Permissions) and any(
        getattr(permissions, bit) for bit in MANAGEMENT_PERMISSIONS
    )


def restrict_visibility(tree):
    """Give mixed groups the strictest visibility of their children."""
    for command in tree.walk_commands():
        if restricted(command):
            root = getattr(command, "root_parent", None) or command
            root.default_permissions = discord.Permissions(administrator=True)
            root.guild_only = True


def can_use(command, guild, member):
    root = getattr(command, "root_parent", None)
    return not (restricted(command) or (root and restricted(root))) or administrator(guild, member)
