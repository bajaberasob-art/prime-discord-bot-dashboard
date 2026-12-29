"""Resolve the reviewed subset of native Slash parameters in the current guild."""

from . import slash_phrases as phrases
from .agent_security import guard_targets
from .errors import AccessDenied

# A second spelling of an existing action must never bypass its dashboard switch.
EQUIVALENT = {
    "admin setnick": "set_member_nickname",
    "admin massrole": "assign_role", "admin roleall": "assign_role", "admin temprole": "assign_role",
    "admin removeroleall": "remove_role", "admin strip_roles": "remove_role",
    "admin role_color": "edit_role", "admin role_icon": "edit_role",
    "admin summon": "summon_member", "admin reset_nicks": "set_member_nickname",
    "announce": "send_message", "say": "send_message", "lockdown": "set_channel_mode",
    "channels clone_channel": "create_channel", "channels create_voice": "create_channel",
    "channels delete_voice": "delete_channel", "chat nuke": "delete_channel",
    "sanctions massban": "ban_member", "sanctions masskick": "kick_member",
    "sanctions massmute": "timeout_member", "sanctions tempban": "ban_member",
    "sanctions softban": "ban_member", "sanctions unbanall": "unban_member",
    "sanctions clearbans": "unban_member", "clear": "delete_message",
    **{"chat " + key: "delete_message" for key in
       ("clean_bots", "clean_commands", "clear_user", "cleanup", "delete_before", "delete_after")},
    **{"chat " + key: "set_channel_mode" for key in
       ("hide", "show", "lockall", "unlockall", "hideall", "showall", "emergency")},
}

ALL_CHANNELS = {"chat hideall", "chat showall", "chat lockall", "chat unlockall",
                "chat emergency", "jail jail", "jail solo_jail", "jail unjail", "setup_counters"}
ALL_MEMBERS = {"admin massrole", "admin roleall", "admin removeroleall", "admin reset_nicks",
               "admin reset_points", "sanctions clearbans", "sanctions unbanall"}
VOICE = {"sanctions vlock", "sanctions vunlock", "scrim_split", "radio", "scrim_teams", "sanctions disconnectall"}
HISTORY = {"transcript", "summarize", "tools firstmsg", "tools editsnipe", "tools snipe"}
CHOICES = {("memory save", "memory_type"), ("admin massrole", "action"), ("admin massrole", "scope"), ("memory save", "scope"),
           ("services applications_export", "status")}


def equivalent(path, args):
    if path == "admin massrole" and dict(args).get("action") == "remove":
        return "remove_role"
    return EQUIVALENT.get(path, path)


def authorize(guild, channel, actor, path, config):
    route = phrases.ROUTES[path]
    safety = config.get("safety", {})
    owner = actor.id == guild.owner_id
    if route.mode == "owner" and not owner:
        raise AccessDenied("owner_only")
    if route.mode == "admin" and not (owner or actor.guild_permissions.administrator):
        raise AccessDenied("admin_only")
    if path in HISTORY and not channel.permissions_for(actor).read_message_history:
        raise AccessDenied("history")
    access = config.get("access", {})
    if path in ALL_CHANNELS and (safety.get("protected_channel_ids") or access.get("blocked_channels")
                                 or access.get("allowed_channels")):
        raise AccessDenied("protected_channels")
    if path in ALL_MEMBERS and (safety.get("protected_role_ids") or safety.get("instant_role_ids")):
        raise AccessDenied("protected_members")
    if path in {"admin sync_perms", "chat nuke"} and safety.get("protected_role_ids"):
        raise AccessDenied("protected_overwrites")
    if path == "tools mutual" and not (owner or actor.guild_permissions.manage_guild):
        raise AccessDenied("restricted_directory")


async def resolve(command, it, actor, path, args, config, *, edit=False):
    guild, channel = it.guild, it.channel
    route = phrases.ROUTES[path]
    safety = config.get("safety", {})
    values = dict(args)
    extras = set(values) - route.parameters
    allowed = phrases.EXTRA_FIELDS.get(path, set())
    if edit:
        from .slash_edits import FIELDS
        if actor.id != guild.owner_id or path not in FIELDS or (not extras and path != "admin massrole"):
            raise AccessDenied("owner_only")
        allowed = FIELDS[path]
        if path == "announce":
            import prime_ai_runtime as runtime
            if values.get("mention") is not True or not all(
                    channel.permissions_for(m).mention_everyone for m in (actor, guild.me)):
                raise AccessDenied("mention_everyone")
            _, mention_policy, _ = await runtime.action_access(guild, actor, channel, "summon_everyone", config)
            scope = mention_policy.get("allowed_channels")
            if scope and str(values.get("channel", channel.id)) not in scope:
                raise AccessDenied("mention_scope")
    if (len(values) != len(args) or not route.parameters.issubset(values)
            or not extras.issubset(allowed)
            or (len(extras) > 1 and not edit and path not in phrases.OPTIONS and path != "clear")
            or ("bots_only" in extras and values["bots_only"] is not True)):
        raise AccessDenied("invalid_arguments")

    if path == "admin massrole":
        if ((values["scope"] == "role") != ("source_role" in values)
                or values["role"] == values.get("source_role")):
            raise AccessDenied("invalid_scope")
    if path == "memory save":
        scope = "CHANNEL" if "channel" in values else "ROLE" if "role" in values else "SERVER"
        if values.get("scope") != scope or {"role", "channel"} <= extras:
            raise AccessDenied("invalid_scope")
    if path == "report_member" and "evidence_url" in values:
        import re
        if not re.fullmatch(phrases.FORMATS["evidence_url"], values["evidence_url"]):
            raise AccessDenied("invalid_evidence")

    def check_channel(target):
        if not target or target.guild.id != guild.id or not target.permissions_for(actor).view_channel:
            raise AccessDenied("missing_channel")
        access = config.get("access", {})
        if (str(target.id) in access.get("blocked_channels", [])
                or (access.get("allowed_channels") and str(target.id) not in access["allowed_channels"])):
            raise AccessDenied("channel_scope")
        if route.write:
            guard_targets(guild, actor, guild.me, path, {}, target, safety)
        if path.startswith("channels ") and not all(
                target.permissions_for(m).manage_channels for m in (actor, guild.me)):
            raise AccessDenied("target_channel_permissions")

    def check_member(target):
        guard_targets(guild, actor, guild.me, path, {"member": target}, channel, safety)
        if (target.top_role >= guild.me.top_role or
                (actor.id != guild.owner_id and target.top_role >= actor.top_role)):
            raise AccessDenied("hierarchy")

    async def fetch(uid):
        target = await guild.fetch_member(int(uid))
        if target.id != int(uid) or target.guild.id != guild.id:
            raise AccessDenied("member_changed")
        if (route.write or edit) and path not in {"report_member", "pay", "rob", "tournament result"}:
            check_member(target)
            voice = getattr(getattr(target, "voice", None), "channel", None)
            if voice and (path.startswith("sanctions v") or path in {"vkick", "vmute", "vunmute", "deafen", "undeafen"}):
                check_channel(voice)
        return target

    if path in VOICE:
        check_channel(getattr(actor.voice, "channel", None))
    if path == "stop_radio" and guild.voice_client:
        check_channel(guild.voice_client.channel)
    if path == "tools quote" and values["url"].split("/")[4] != str(guild.id):
        raise AccessDenied("other_guild")
    if path in {"unwarn", "admin delwarn", "admin delnote"}:
        import database
        if "warning_id" in values:
            record = await database.get_warning(values["warning_id"])
            if not record or int(record["guild_id"]) != guild.id:
                raise AccessDenied("warning_missing")
            uid = record["user_id"]
        else:
            async with database.connect() as db:
                async with db.execute("SELECT user_id FROM mod_notes WHERE guild_id=? AND id=?",
                                      (guild.id, values["note_id"])) as cursor:
                    row = await cursor.fetchone()
            if not row:
                raise AccessDenied("note_missing")
            uid = row[0]
        await fetch(uid)
    parameters = {item.name: item for item in command.parameters}
    for key, raw in values.items():
        param = parameters[key]
        if key in phrases.MEMBERS:
            values[key] = await fetch(raw)
        elif key == "members":
            for uid in raw:
                await fetch(uid)
            values[key] = " ".join(f"<@{uid}>" for uid in raw)
        elif key in phrases.CHANNELS:
            target = guild.get_channel(int(raw))
            check_channel(target)
            if path == "announce" and not all(
                    target.permissions_for(m).send_messages and target.permissions_for(m).manage_messages
                    for m in (actor, guild.me)):
                raise AccessDenied("announce_target_policy")
            if path == "announce" and values.get("mention") and not all(
                    target.permissions_for(m).mention_everyone for m in (actor, guild.me)):
                raise AccessDenied("mention_everyone")
            if param.channel_types and target.type not in param.channel_types:
                raise AccessDenied("channel_type")
            values[key] = target
        elif key in phrases.ROLES:
            role = guild.get_role(int(raw))
            if not role:
                raise AccessDenied("role_missing")
            if not route.write:
                values[key] = role
                continue
            if key == "accepted_role" and (not actor.guild_permissions.manage_roles or
                    role.permissions.administrator or role.permissions.manage_roles or
                    role.permissions.manage_guild or role.permissions.manage_channels or
                    role.permissions.ban_members or role.permissions.kick_members or role.permissions.moderate_members):
                raise AccessDenied("application_role")
            if (role.managed or role.is_default() or role >= guild.me.top_role
                    or (actor.id != guild.owner_id and role >= actor.top_role)):
                raise AccessDenied("role_hierarchy")
            guard_targets(guild, actor, guild.me, "assign_role", {"role": role}, channel, safety)
            values[key] = role
        elif param.choices:
            choice = next((item for item in param.choices if item.value == raw), None)
            if not choice:
                raise AccessDenied("invalid_choice")
            if (path, key) in CHOICES:
                values[key] = choice
        elif isinstance(raw, int) and not isinstance(raw, bool):
            if ((param.min_value is not None and raw < param.min_value)
                    or (param.max_value is not None and raw > param.max_value)):
                raise AccessDenied("invalid_range")
    if path == "clear" and values.get("bots_only") and "member" in values and not values["member"].bot:
        raise AccessDenied("not_a_bot")
    if path in {"sanctions moveall", "sanctions disconnectall", "scrim_split"}:
        sources = ([values["source"]] if path == "sanctions moveall" else [actor.voice.channel])
        for source in sources:
            check_channel(source)
            for member in source.members:
                if member.id != actor.id:
                    check_member(member)
    if path in EQUIVALENT:
        import prime_ai_runtime as runtime
        from .linked_commands import ensure_command_policy_binding
        tool = equivalent(path, args)
        if path == "admin massrole":
            key = "take_role" if tool == "remove_role" else "give_role"
            await ensure_command_policy_binding(guild, actor, channel, key)
        if path == "announce":
            destination = values.get("channel", channel)
            if destination.id != channel.id:
                await ensure_command_policy_binding(guild, actor, destination, "announce")
            if values.get("mention"):
                await ensure_command_policy_binding(guild, actor, channel, "summon")
                if destination.id != channel.id:
                    await ensure_command_policy_binding(guild, actor, destination, "summon")
        _, policy, _ = await runtime.action_access(guild, actor, channel, tool, config)
        target = values.get("channel", channel)
        if policy.get("allowed_channels") and (str(target.id) not in policy["allowed_channels"]
                                               or path in ALL_CHANNELS):
            raise AccessDenied("action_channel_denied")
        if not runtime.access_allowed(config, actor, target)[0]:
            raise AccessDenied("target_channel_denied")
    return values
