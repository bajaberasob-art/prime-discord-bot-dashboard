"""Additive chat management, channel blacklist, and jail execution engine."""

from __future__ import annotations

import contextlib
import asyncio
from types import SimpleNamespace
import json
import logging
import re
from collections import defaultdict
from typing import Any, Iterable

import discord
from command_response_service import CommandOutcome, response_presentation, set_command_outcome, safe_response_mentions
from discord import app_commands
from discord.ext import commands

from cogs.sanctions_voice import sanctions_policy_check
from command_policy_service import CommandPolicyDenied, ensure_command_policy
from database import (
    add_channel_restriction,
    delete_chat_visibility_backup,
    get_chat_visibility_backups,
    get_channel_restrictions,
    get_guild_settings,
    get_command_policies,
    get_jailed_user,
    get_jail_layout,
    get_logging_channels,
    jail_user,
    list_jailed_users,
    save_chat_visibility_backup,
    update_jail_snapshot,
    remove_channel_restriction,
    unjail_user,
)


logger = logging.getLogger("ChatJailCog")
MESSAGE_ID_RE = re.compile(r"(?:/channels/\d+/\d+/)?(\d{15,22})")
PROTECTED_NAME_PARTS = (
    "log",
    "audit",
    "staff",
    "admin",
    "management",
    "سجل",
    "إدارة",
)


async def chat_policy_check(interaction: discord.Interaction) -> bool:
    """Check command_policies locally in addition to the global interceptor."""
    if interaction.guild is None:
        raise app_commands.NoPrivateMessage()
    command = getattr(interaction, "command", None)
    name = str(getattr(command, "name", "") or "").lower()
    try:
        await ensure_command_policy(
            interaction.guild.id,
            name,
            interaction.user,
            interaction.channel_id,
        )
    except CommandPolicyDenied as error:
        raise app_commands.CheckFailure(str(error)) from error
    return True


class _SafeValues(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


class ChatJailCog(commands.Cog):
    """Execution layer for the 27 Step 3 commands not already registered."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._delete_tasks: set[Any] = set()
        self._jail_locks = defaultdict(asyncio.Lock)
        self._visibility_locks = defaultdict(asyncio.Lock)

    def cog_unload(self) -> None:
        for task in tuple(self._delete_tasks):
            task.cancel()
        self._delete_tasks.clear()

    async def _policy(self, guild_id: int, command_name: str) -> dict[str, Any]:
        return (await get_command_policies(int(guild_id))).get(command_name.lower(), {})

    @staticmethod
    def _render(template: str, values: dict[str, Any], fallback: str) -> str:
        if not template:
            return fallback
        try:
            return template.format_map(
                _SafeValues({key: str(value) for key, value in values.items()})
            )[:2000]
        except (KeyError, ValueError, IndexError):
            return fallback

    async def _delete_later(self, message: Any, delay: int) -> None:
        if not message or delay <= 0 or not hasattr(message, "delete"):
            return
        try:
            await message.delete(delay=delay)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            logger.debug("Unable to auto-delete chat management response", exc_info=True)

    async def _respond(
        self,
        interaction: discord.Interaction,
        command_name: str,
        title: str,
        description: str,
        *,
        categories: Iterable[str],
        color: int = 0x5865F2,
        fields: Iterable[tuple[str, str, bool]] = (),
        values: dict[str, Any] | None = None,
        ephemeral: bool = False,
        failed: bool = False,
    ) -> Any:
        set_command_outcome(interaction, CommandOutcome.FAILURE if failed else CommandOutcome.SUCCESS)
        try:
            policy = await self._policy(interaction.guild.id, command_name)
        except Exception:
            logger.exception("Unable to load response policy for %s", command_name)
            policy = {}
        field_values = list(fields)
        context = {"actor": getattr(interaction.user, "mention", ""), "guild": getattr(interaction.guild, "name", ""), **(values or {})}
        plan = response_presentation(policy, title, description, values=context, failed=failed,
                                     ephemeral=ephemeral, fields=field_values, command_key=command_name)
        rendered = plan["description"]
        embed = discord.Embed(
            title=title,
            description=rendered,
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        for name, value, inline in field_values:
            embed.add_field(name=str(name)[:256], value=str(value)[:1024], inline=inline)
        if plan["compact"]:
            payload: dict[str, Any] = {"content": plan["content"]}
        else:
            payload = {"embed": embed}
        ephemeral = plan["ephemeral"]
        payload["ephemeral"] = ephemeral
        payload["allowed_mentions"] = safe_response_mentions()
        message = None
        try:
            if interaction.response.is_done():
                message = await interaction.followup.send(wait=True, **payload)
            else:
                await interaction.response.send_message(**payload)
                with contextlib.suppress(discord.NotFound, discord.HTTPException):
                    message = await interaction.original_response()
        except (discord.NotFound, discord.HTTPException, discord.InteractionResponded):
            logger.debug("Unable to deliver chat management response", exc_info=True)
        delay = plan["auto_delete_seconds"]
        if message is not None and delay > 0 and not ephemeral:
            task = discord.utils.MISSING
            try:
                import asyncio
                task = asyncio.create_task(self._delete_later(message, delay))
                self._delete_tasks.add(task)
                task.add_done_callback(self._delete_tasks.discard)
            except RuntimeError:
                logger.debug("No event loop available for auto-delete", exc_info=True)
        analytics = self.bot.get_cog("Analytics")
        if analytics is not None:
            for category in dict.fromkeys(categories):
                try:
                    await analytics._log(
                        interaction.guild,
                        category,
                        title,
                        description,
                        author=interaction.user,
                        fields=field_values,
                        color=color,
                        event_type="command_action",
                    )
                except Exception:
                    logger.debug("Unable to write %s audit", category, exc_info=True)
        return message

    async def _error(self, interaction: discord.Interaction, command_name: str, text: str):
        return await self._respond(
            interaction,
            command_name,
            "تعذر تنفيذ الإجراء",
            text,
            categories=("log_sanctions",),
            color=0xEF4444,
            ephemeral=True,
            failed=True,
        )

    @staticmethod
    def _text_channel(channel: Any) -> bool:
        return isinstance(channel, (discord.TextChannel, discord.Thread, discord.VoiceChannel))

    @staticmethod
    def _overwrite_channel(channel: Any, role_or_member: Any, **values: Any):
        overwrite = channel.overwrites_for(role_or_member)
        for key, value in values.items():
            setattr(overwrite, key, value)
        return overwrite

    async def _set_everyone(self, channel: Any, reason: str, **values: Any) -> None:
        overwrite = self._overwrite_channel(channel, channel.guild.default_role, **values)
        await channel.set_permissions(
            channel.guild.default_role,
            overwrite=overwrite,
            reason=reason,
        )

    async def execute_channel_mode_command(
        self,
        channel: discord.TextChannel,
        actor: discord.Member,
        *,
        open_channel: bool,
    ) -> None:
        values = (
            {"send_messages": True, "send_messages_in_threads": True}
            if open_channel
            else {"send_messages": False, "send_messages_in_threads": False}
        )
        command = "unlock" if open_channel else "lock"
        guild = channel.guild
        async with self._visibility_locks[guild.id]:
            current = await guild.fetch_channel(channel.id)
            await self._set_everyone(current, f"{command} by {actor}", **values)
            fresh = await guild.fetch_channel(channel.id)
        permissions = fresh.overwrites_for(guild.default_role)
        if (
            permissions.send_messages is not open_channel
            or permissions.send_messages_in_threads is not open_channel
        ):
            raise RuntimeError("discord_channel_mode_not_confirmed")

    async def _managed_text_channels(self, guild: discord.Guild) -> list[discord.TextChannel]:
        routes = await get_logging_channels(guild.id)
        protected_ids = {int(value) for value in routes.values() if value}
        channels = []
        for channel in guild.text_channels:
            category_name = str(getattr(getattr(channel, "category", None), "name", "")).casefold()
            full_name = f"{channel.name} {category_name}".casefold()
            if channel.id in protected_ids or any(part in full_name for part in PROTECTED_NAME_PARTS):
                continue
            channels.append(channel)
        return channels

    async def _bulk_channel_permissions(
        self,
        guild: discord.Guild,
        *,
        send_messages: bool | None = None,
        hide: bool = False,
        reason: str,
    ) -> tuple[int, int]:
        success = failed = 0
        values = {}
        if send_messages is not None:
            values = dict(send_messages=send_messages, send_messages_in_threads=send_messages)
        async with self._visibility_locks[guild.id]:
            for channel in await self._managed_text_channels(guild):
                try:
                    if hide:
                        success += await self._hide_channel(guild, channel.id, reason, bulk=True, **values)
                    else:
                        current = await guild.fetch_channel(channel.id)
                        await self._set_everyone(current, reason, **values)
                        success += 1
                except discord.HTTPException:
                    failed += 1
        return success, failed

    async def _hide_channel(
        self, guild, channel_id, reason: str, *, bulk: bool = False, **other_permissions
    ) -> bool:
        channel = await guild.fetch_channel(channel_id)
        role = guild.default_role
        overwrite = channel.overwrites_for(role)
        if overwrite.view_channel is not False and channel.permissions_for(role).view_channel:
            # Record the original before touching Discord, including when a hide is retried.
            await save_chat_visibility_backup(
                guild.id, channel.id, overwrite.view_channel, had_overwrite=role in channel.overwrites,
                category_id=channel.category_id, was_synced=channel.permissions_synced, bulk=bulk,
            )
            other_permissions["view_channel"] = False
        if not other_permissions:
            return False
        await self._set_everyone(channel, reason, **other_permissions)
        return True

    async def _restore_channel_visibility(self, guild, channel_id, backup, reason: str) -> bool:
        channel = await guild.fetch_channel(channel_id)
        role = guild.default_role
        overwrite = channel.overwrites_for(role)
        original = backup["view_channel"]
        original = None if original is None else bool(original)
        if overwrite.view_channel is original:
            await delete_chat_visibility_backup(guild.id, channel.id)
            return False
        if overwrite.view_channel is not False or channel.category_id != backup["category_id"]:
            raise RuntimeError("channel_visibility_changed")
        overwrite.view_channel = original
        if backup["was_synced"] and channel.category_id is not None:
            category = await guild.fetch_channel(channel.category_id)
            overrides = {
                target: perms.view_channel for target, perms in channel.overwrites.items()
                if target != role and perms.view_channel is not None
            }
            if original is not None:
                overrides[role] = original
            category_overrides = {
                target: perms.view_channel for target, perms in category.overwrites.items()
                if perms.view_channel is not None
            }
            if overrides != category_overrides:
                raise RuntimeError("category_visibility_changed")
        await channel.set_permissions(
            role, overwrite=None if overwrite.is_empty() and not backup["had_overwrite"] else overwrite,
            reason=reason,
        )
        await delete_chat_visibility_backup(guild.id, channel.id)
        return True

    async def _restore_bulk_visibility(self, guild, reason: str) -> tuple[int, int]:
        restored = failed = 0
        async with self._visibility_locks[guild.id]:
            backups = await get_chat_visibility_backups(guild.id)
            for channel in await self._managed_text_channels(guild):
                backup = backups.get(channel.id)
                if not backup or not backup["bulk"]:
                    continue
                try:
                    restored += await self._restore_channel_visibility(guild, channel.id, backup, reason)
                except (discord.HTTPException, RuntimeError):
                    failed += 1
        return restored, failed

    @staticmethod
    def _message_id(value: str) -> int | None:
        matches = MESSAGE_ID_RE.findall(str(value or ""))
        return int(matches[-1]) if matches else None

    async def _purge_relative(self, channel: Any, message_id: int, *, before: bool) -> int:
        anchor = await channel.fetch_message(message_id)
        total = 0
        for _ in range(100):
            kwargs = {"before": anchor} if before else {"after": anchor}
            deleted = await channel.purge(limit=100, **kwargs)
            total += len(deleted)
            if len(deleted) < 100:
                break
            anchor = deleted[-1] if before else deleted[0]
        return total

    async def _jail_role(self, guild: discord.Guild) -> discord.Role | None:
        # Do not reuse the anti-raid quarantine role: its lifecycle differs.
        return discord.utils.find(
            lambda item: item.name.casefold() in {"jail", "jailed", "سجن", "جيل"},
            guild.roles,
        )

    @staticmethod
    def _saved_roles(member: discord.Member) -> list[int]:
        return [role.id for role in member.roles if not role.is_default() and not role.managed]

    @staticmethod
    def _room_mode(channel, layout):
        if (not isinstance(channel, discord.TextChannel)
                or channel.category_id != layout["category"]
                or channel.overwrites_for(channel.guild.default_role).view_channel is not False):
            return None
        return layout["rooms"].get(str(channel.id))

    async def _general_jail_channel(self, guild, reason, layout=None):
        if layout:
            for key, mode in layout["rooms"].items():
                if self._room_mode(guild.get_channel(int(key)), layout) != mode:
                    raise RuntimeError("Configured jail room missing, moved or public")
            return guild.get_channel(layout["main"])
        channel = discord.utils.find(
            lambda item: item.name == "prime-jail"
            and item.overwrites_for(guild.default_role).view_channel is False,
            guild.text_channels,
        )
        if channel is None:
            channel = await guild.create_text_channel(
                "prime-jail",
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    guild.me: discord.PermissionOverwrite(
                        view_channel=True, send_messages=True, read_message_history=True
                    ),
                },
                reason=reason,
            )
        return channel

    @staticmethod
    def _jail_channels(guild):
        # Categories are intentionally not edited. Individual member overwrites
        # override @everyone and all role allows, including on voice/forum channels.
        return [ch for ch in guild.channels if not isinstance(ch, discord.CategoryChannel)]

    @staticmethod
    def _jail_snapshot(channel, member):
        overwrite = channel.overwrites_for(member)
        return {
            "view_channel": overwrite.view_channel,
            "send_messages": overwrite.send_messages,
            "send_messages_in_threads": overwrite.send_messages_in_threads,
            "create_public_threads": overwrite.create_public_threads,
            "create_private_threads": overwrite.create_private_threads,
            "connect": overwrite.connect,
            "speak": overwrite.speak,
            "read_message_history": overwrite.read_message_history,
        }

    @staticmethod
    async def _restrict_jail_channel(channel, member, jail_channel_id, reason, layout=None):
        mode = ChatJailCog._room_mode(channel, layout) if layout else (
            "chat" if channel.id == jail_channel_id else None
        )
        allowed = mode in {"chat", "read"}
        overwrite = channel.overwrites_for(member)
        values = {
            "view_channel": allowed,
            "send_messages": mode == "chat",
            "send_messages_in_threads": False,
            "connect": False,
            "speak": False,
            "read_message_history": allowed,
        }
        if mode == "read":
            values.update(create_public_threads=False, create_private_threads=False)
        if all(getattr(overwrite, key) is value for key, value in values.items()):
            return
        for key, value in values.items():
            setattr(overwrite, key, value)
        await channel.set_permissions(member, overwrite=overwrite, reason=reason)

    async def _restore_jail_permissions(self, guild, member, record, reason):
        snapshot = json.loads(record.get("permission_snapshot") or "{}")
        for channel_id, previous in snapshot.items():
            channel = guild.get_channel(int(channel_id))
            if channel is None:
                continue
            overwrite = channel.overwrites_for(member)
            for key, value in previous.items():
                setattr(overwrite, key, value)
            await channel.set_permissions(
                member, overwrite=None if overwrite.is_empty() else overwrite, reason=reason
            )

    async def _restore_jail_roles(self, guild, member, record, reason):
        role_id = int(record.get("jail_role_id") or 0)
        jail_role = guild.get_role(role_id) if role_id else await self._jail_role(guild)
        if not role_id:
            settings = await get_guild_settings(guild.id)
            old_id = settings.get("settings", {}).get("quarantine_role_id")
            old_role = guild.get_role(int(old_id)) if old_id else None
            if old_role and old_role in member.roles:
                jail_role = old_role
        roles = [guild.get_role(int(role_id)) for role_id in json.loads(record.get("saved_roles") or "[]")]
        roles = [role for role in roles if role is not None and not role.managed and role != jail_role]
        if any(role >= guild.me.top_role for role in roles):
            raise RuntimeError("saved roles are no longer manageable")
        if jail_role and jail_role in member.roles:
            await member.remove_roles(jail_role, reason=reason)
        if roles:
            await member.add_roles(*roles, reason=reason)

    async def _apply_jail_roles(
        self, interaction, member, reason, jail_type, private_channel_id=0, private_channel=None,
    ):
        guild = interaction.guild
        bot_member = guild.me
        if bot_member is None or member.id == guild.owner_id or member.bot:
            return None
        if member.top_role >= bot_member.top_role:
            return None
        if interaction.user.id != guild.owner_id and interaction.user.id != bot_member.id:
            if member.top_role >= interaction.user.top_role:
                return None
        if any(role.managed and role.permissions.administrator for role in member.roles):
            return None
        jail_role = await self._jail_role(guild)
        if jail_role is None:
            jail_role = await guild.create_role(name="Jailed", reason=reason)
        if jail_role >= bot_member.top_role or jail_role.managed or jail_role.permissions.administrator:
            return None
        layout = None if private_channel_id else await get_jail_layout(guild.id)
        jail_channel = ((private_channel or guild.get_channel(private_channel_id)) if private_channel_id
                        else await self._general_jail_channel(guild, reason, layout))
        if jail_channel is None:
            raise RuntimeError("jail channel unavailable")
        saved = [role_id for role_id in self._saved_roles(member) if role_id != jail_role.id]
        channels = self._jail_channels(guild)
        if all(channel.id != jail_channel.id for channel in channels):
            channels.append(jail_channel)
        snapshot = {str(channel.id): self._jail_snapshot(channel, member) for channel in channels}
        # Persist recovery state before making any Discord mutations.
        await jail_user(guild.id, member.id, interaction.user.id, json.dumps(saved),
                        jail_type, private_channel_id, json.dumps(snapshot),
                        jail_channel.id, jail_role.id)
        try:
            for channel in channels:
                await self._restrict_jail_channel(channel, member, jail_channel.id, reason, layout)
            manageable = [role for role in member.roles if role.id in saved]
            if manageable:
                await member.remove_roles(*manageable, reason=reason)
            if jail_role not in member.roles:
                await member.add_roles(jail_role, reason=reason)
            if member.voice and member.voice.channel:
                await member.move_to(None, reason=reason)
        except Exception:
            # Preserve the DB recovery record if compensation cannot complete.
            record = await get_jailed_user(guild.id, member.id)
            try:
                await self._restore_jail_permissions(guild, member, record, "rollback jail")
                await self._restore_jail_roles(guild, member, record, "rollback jail")
                await unjail_user(guild.id, member.id)
            except Exception:
                logger.exception("Jail rollback incomplete for %s; recovery record retained", member.id)
            raise
        return saved

    async def _enforce_jail_channel(self, channel, member, record, *, layouts=None):
        if isinstance(channel, discord.CategoryChannel):
            return
        snapshot = json.loads(record.get("permission_snapshot") or "{}")
        if str(channel.id) not in snapshot:
            snapshot[str(channel.id)] = self._jail_snapshot(channel, member)
            await update_jail_snapshot(member.guild.id, member.id, json.dumps(snapshot))
        main = int(record.get("jail_channel_id") or record.get("private_channel_id") or 0)
        layout = None
        if not record.get("private_channel_id") and record.get("jail_type") == "general":
            if layouts is None:
                layouts = {}
            if member.guild.id not in layouts:
                layouts[member.guild.id] = await get_jail_layout(member.guild.id)
            configured = layouts[member.guild.id]
            if configured and main == configured["main"]:
                layout = configured
        await self._restrict_jail_channel(channel, member, main, "AIGES jail isolation", layout)

    async def _reconcile_member_jail(self, member):
        key = (member.guild.id, member.id)
        async with self._jail_locks[key]:
            record = await get_jailed_user(*key)
            if record is None:
                role = await self._jail_role(member.guild)
                if role and role in member.roles:
                    await self._apply_jail_roles(
                        SimpleNamespace(guild=member.guild, user=member.guild.me),
                        member, "AIGES jail reconciliation", "general",
                    )
                return
            # Older records did not save channel permissions. Preserve their
            # original role snapshot while migrating the isolation metadata.
            if not record.get("jail_channel_id"):
                guild = member.guild
                channel_id = int(record.get("private_channel_id") or 0)
                channel = guild.get_channel(channel_id) if channel_id else await self._general_jail_channel(guild, "AIGES jail migration")
                if channel is None:
                    logger.warning("Legacy jail channel missing for %s", member.id)
                    return
                role = await self._jail_role(guild)
                settings = await get_guild_settings(guild.id)
                old_id = settings.get("settings", {}).get("quarantine_role_id")
                old_role = guild.get_role(int(old_id)) if old_id else None
                if old_role and old_role in member.roles:
                    role = old_role
                await jail_user(
                    guild.id, member.id, record["jailed_by"], record["saved_roles"],
                    record["jail_type"], channel_id, "{}", channel.id, role.id if role else 0,
                )
                record = await get_jailed_user(*key)
            guild = member.guild
            jail_role = guild.get_role(int(record.get("jail_role_id") or 0))
            if jail_role is None:
                jail_role = await self._jail_role(guild)
            if guild.me is None or member.id == guild.owner_id or member.top_role >= guild.me.top_role:
                logger.warning("Cannot reconcile jail hierarchy for %s", member.id)
                return
            if jail_role and (jail_role.managed or jail_role >= guild.me.top_role or jail_role.permissions.administrator):
                logger.warning("Jail role is not safely manageable for %s", member.id)
                return
            # Keep the original role snapshot unchanged. Remove newly acquired
            # manageable roles so they cannot bypass the ongoing restriction.
            extra_roles = [role for role in member.roles
                           if not role.is_default() and not role.managed and role != jail_role]
            if extra_roles:
                await member.remove_roles(*extra_roles, reason="AIGES jail reconciliation")
            if jail_role and jail_role not in member.roles:
                await member.add_roles(jail_role, reason="AIGES jail reconciliation")
            if any(role.managed and role.permissions.administrator for role in member.roles):
                logger.warning("Managed administrator role prevents jail isolation for %s", member.id)
                return
            layouts = {}
            for channel in self._jail_channels(member.guild):
                await self._enforce_jail_channel(channel, member, record, layouts=layouts)
                # Keep the accumulated snapshot when more than one channel is new.
                record = await get_jailed_user(*key)

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in self.bot.guilds:
            role = await self._jail_role(guild)
            members = {member.id: member for member in (role.members if role else [])}
            for record in await list_jailed_users(guild.id):
                member = guild.get_member(int(record["user_id"]))
                if member is not None:
                    members[member.id] = member
            for member in members.values():
                try:
                    await self._reconcile_member_jail(member)
                except Exception:
                    logger.exception("Unable to reconcile jailed member %s", member.id)

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if await get_jailed_user(member.guild.id, member.id):
            try:
                await self._reconcile_member_jail(member)
            except Exception:
                logger.exception("Unable to restore jail isolation for returning member %s", member.id)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        for record in await list_jailed_users(channel.guild.id):
            if not record.get("jail_channel_id"):
                continue
            member = channel.guild.get_member(int(record["user_id"]))
            if member is None:
                continue
            async with self._jail_locks[(channel.guild.id, member.id)]:
                current = await get_jailed_user(channel.guild.id, member.id)
                if current:
                    try:
                        await self._enforce_jail_channel(channel, member, current)
                    except Exception:
                        logger.exception("Could not isolate new channel for jailed member %s", member.id)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        if (before.overwrites == after.overwrites
                and getattr(before, "category_id", None) == getattr(after, "category_id", None)):
            return
        # Category synchronisation can replace a child's member overwrite.
        channels = list(after.channels) if isinstance(after, discord.CategoryChannel) else [after]
        for record in await list_jailed_users(after.guild.id):
            member = after.guild.get_member(int(record["user_id"]))
            if member is None or not record.get("jail_channel_id"):
                continue
            key = (after.guild.id, member.id)
            if self._jail_locks[key].locked():
                continue
            async with self._jail_locks[key]:
                for channel in channels:
                    current = await get_jailed_user(*key)
                    if not current:
                        break
                    try:
                        await self._enforce_jail_channel(channel, member, current)
                    except Exception:
                        logger.exception("Unable to reapply jail overwrite for %s", member.id)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.roles == after.roles or after.bot:
            return
        key = (after.guild.id, after.id)
        if self._jail_locks[key].locked():
            return
        try:
            if await get_jailed_user(*key):
                await self._reconcile_member_jail(after)
                return
            role = await self._jail_role(after.guild)
            if role and role in after.roles and role not in before.roles:
                await self._reconcile_member_jail(after)
        except Exception:
            logger.exception("Unable to reconcile jail role changes for %s", after.id)

    async def _channel_response(
        self,
        interaction: discord.Interaction,
        command_name: str,
        title: str,
        description: str,
        *,
        color: int = 0x10B981,
        fields: Iterable[tuple[str, str, bool]] = (),
        failed: bool = False,
    ):
        return await self._respond(
            interaction,
            command_name,
            title,
            description,
            categories=("log_channel",),
            color=color,
            fields=fields,
            failed=failed,
        )

    @app_commands.command(name="clear_user", description="حذف رسائل عضو")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clear_user(self, interaction: discord.Interaction, member: discord.Member, limit: app_commands.Range[int, 1, 100] = 50):
        deleted = await interaction.channel.purge(limit=int(limit), check=lambda message: message.author.id == member.id)
        return await self._respond(interaction, "clear_user", "🧹 مسح رسائل عضو", f"تم حذف **{len(deleted)}** رسالة من {member.mention}.", categories=("log_message",), color=0xEF4444, fields=[("الحد المبدئي", str(limit), True)])

    @app_commands.command(name="cleanup", description="تنظيف الشات")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def cleanup(self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 100] = 100):
        deleted = await interaction.channel.purge(limit=int(limit))
        return await self._respond(interaction, "cleanup", "🧹 تنظيف القناة", f"تم تطهير **{len(deleted)}** رسالة.", categories=("log_message",), color=0xEF4444)

    @app_commands.command(name="nuke", description="إعادة إنشاء القناة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def nuke(self, interaction: discord.Interaction, reason: str = "تطهير القناة"):
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            return await self._error(interaction, "nuke", "هذا الأمر متاح في القنوات النصية فقط.")
        try:
            position = channel.position
            new_channel = await channel.clone(reason=reason)
            await new_channel.edit(position=position, reason=reason)
            await channel.delete(reason=reason)
            await new_channel.send(embed=discord.Embed(title="💥 تم تطهير القناة", description=f"نفذ الإجراء: {interaction.user.mention}", color=0xEF4444))
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "nuke", "تعذر استنساخ القناة أو حذفها.")
        return await self._channel_response(interaction, "nuke", "💥 نيوك القناة", f"تم استنساخ {new_channel.mention} وحذف النسخة القديمة.", fields=[("السبب", reason, False)])

    @app_commands.command(name="lock", description="قفل الشات")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def lock(self, interaction: discord.Interaction):
        try:
            await self.execute_channel_mode_command(
                interaction.channel, interaction.user, open_channel=False
            )
        except (discord.Forbidden, discord.HTTPException, RuntimeError):
            return await self._error(interaction, "lock", "تعذر قفل القناة.")
        return await self._channel_response(interaction, "lock", "🔒 قفل القناة", f"تم قفل {interaction.channel.mention}.", color=0xEF4444)

    @app_commands.command(name="unlock", description="فتح الشات")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def unlock(self, interaction: discord.Interaction):
        try:
            await self.execute_channel_mode_command(
                interaction.channel, interaction.user, open_channel=True
            )
        except (discord.Forbidden, discord.HTTPException, RuntimeError):
            return await self._error(interaction, "unlock", "تعذر فتح القناة.")
        return await self._channel_response(interaction, "unlock", "🔓 فتح القناة", f"تم فتح {interaction.channel.mention}.", color=0x22C55E)

    @app_commands.command(name="lockall", description="قفل الشاتات العامة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def lockall(self, interaction: discord.Interaction):
        success, failed = await self._bulk_channel_permissions(interaction.guild, send_messages=False, reason=f"lockall by {interaction.user}")
        return await self._channel_response(interaction, "lockall", "🔒 قفل الكل", f"تم قفل **{success}** قناة وفشل **{failed}**.", color=0xEF4444)

    @app_commands.command(name="unlockall", description="فتح الشاتات العامة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def unlockall(self, interaction: discord.Interaction):
        success, failed = await self._bulk_channel_permissions(interaction.guild, send_messages=True, reason=f"unlockall by {interaction.user}")
        return await self._channel_response(interaction, "unlockall", "🔓 فتح الكل", f"تم فتح **{success}** قناة وفشل **{failed}**.", color=0x22C55E)

    @app_commands.command(name="hide", description="إخفاء القناة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def hide(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.abc.GuildChannel):
            return await self._error(interaction, "hide", "استخدم الأمر داخل قناة في السيرفر.")
        try:
            async with self._visibility_locks[interaction.guild.id]:
                changed = await self._hide_channel(
                    interaction.guild, interaction.channel.id, f"hide by {interaction.user}",
                )
        except discord.HTTPException:
            return await self._error(interaction, "hide", "تعذر إخفاء القناة.")
        detail = f"تم إخفاء {interaction.channel.mention} عن الرتبة العامة." if changed else "القناة مخفية بالفعل عن الرتبة العامة."
        return await self._channel_response(interaction, "hide", "🙈 إخفاء القناة", detail, color=0xF59E0B)

    @app_commands.command(name="show", description="استعادة إذن رؤية القناة قبل إخفائها")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def show(self, interaction: discord.Interaction):
        try:
            async with self._visibility_locks[interaction.guild.id]:
                channel_id = interaction.channel_id
                backup = (await get_chat_visibility_backups(interaction.guild.id, channel_id)).get(channel_id)
                changed = bool(backup) and await self._restore_channel_visibility(
                    interaction.guild, channel_id, backup, f"show by {interaction.user}",
                )
        except (discord.HTTPException, RuntimeError):
            return await self._error(interaction, "show", "تعذرت استعادة إذن الرؤية. راجع صلاحيات القناة والفئة في ديسكورد.")
        detail = "تمت استعادة إذن الرؤية السابق." if changed else "لا يوجد إذن رؤية محفوظ يحتاج إلى استعادة."
        return await self._channel_response(interaction, "show", "👁️ استعادة الرؤية", detail, color=0x22C55E)

    @app_commands.command(name="hideall", description="إخفاء الشاتات")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def hideall(self, interaction: discord.Interaction):
        success, failed = await self._bulk_channel_permissions(interaction.guild, hide=True, reason=f"hideall by {interaction.user}")
        return await self._channel_response(
            interaction, "hideall", "🙈 إخفاء الكل",
            f"تم إخفاء **{success}** قناة وفشل **{failed}**.", color=0xF59E0B, failed=failed > 0,
        )

    @app_commands.command(name="showall", description="استعادة إذن رؤية الشاتات التي أخفاها البوت")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def showall(self, interaction: discord.Interaction):
        restored, failed = await self._restore_bulk_visibility(interaction.guild, f"showall by {interaction.user}")
        return await self._channel_response(
            interaction, "showall", "👁️ استعادة رؤية القنوات",
            f"استُعيد إذن الرؤية في **{restored}** قناة، وتعذرت الاستعادة في **{failed}**.",
            color=0x22C55E, failed=failed > 0,
        )

    @app_commands.command(name="emergency", description="تفعيل وضع الطوارئ")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    async def emergency(self, interaction: discord.Interaction, reason: str = "وضع الطوارئ"):
        success, failed = await self._bulk_channel_permissions(
            interaction.guild,
            send_messages=False,
            hide=True,
            reason=f"emergency by {interaction.user}",
        )
        try:
            await interaction.guild.edit(verification_level=discord.VerificationLevel.highest, reason=reason)
        except (discord.Forbidden, discord.HTTPException):
            failed += 1
        return await self._channel_response(interaction, "emergency", "🚨 وضع الطوارئ", f"تم تأمين **{success}** قناة، وفشل **{failed}** إجراء.", color=0xDC2626, fields=[("السبب", reason, False)])

    @app_commands.command(name="thread_lock", description="قفل الموضوع")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_threads=True)
    async def thread_lock(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.Thread):
            return await self._error(interaction, "thread_lock", "استخدم الأمر داخل موضوع.")
        try:
            await interaction.channel.edit(locked=True, archived=True, reason=f"thread_lock by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "thread_lock", "تعذر قفل الثريد.")
        return await self._channel_response(interaction, "thread_lock", "🔒 قفل Thread", "تم قفل وأرشفة الثريد.", color=0xEF4444)

    @app_commands.command(name="thread_unlock", description="فتح الموضوع")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_threads=True)
    async def thread_unlock(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.Thread):
            return await self._error(interaction, "thread_unlock", "استخدم الأمر داخل موضوع.")
        try:
            await interaction.channel.edit(locked=False, archived=False, reason=f"thread_unlock by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "thread_unlock", "تعذر فتح الثريد.")
        return await self._channel_response(interaction, "thread_unlock", "🔓 فتح Thread", "تم فتح الثريد.", color=0x22C55E)

    @app_commands.command(name="clean_commands", description="تنظيف رسائل الأوامر")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clean_commands(self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 100] = 100):
        prefixes = ("!", "/", "-", ".")
        deleted = await interaction.channel.purge(
            limit=int(limit),
            check=lambda message: message.content.lstrip().startswith(prefixes) or message.author.bot,
        )
        return await self._respond(interaction, "clean_commands", "🧹 تنظيف الأوامر", f"تم حذف **{len(deleted)}** رسالة.", categories=("log_message",), color=0xEF4444)

    @app_commands.command(name="clean_bots", description="حذف رسائل البوتات")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def clean_bots(self, interaction: discord.Interaction, limit: app_commands.Range[int, 1, 100] = 100):
        deleted = await interaction.channel.purge(limit=int(limit), check=lambda message: message.author.bot)
        return await self._respond(interaction, "clean_bots", "🤖 حذف رسائل البوتات", f"تم حذف **{len(deleted)}** رسالة بوت.", categories=("log_message",), color=0xEF4444)

    @app_commands.command(name="delete_after", description="حذف الرسائل بعد رسالة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def delete_after(self, interaction: discord.Interaction, message: str):
        message_id = self._message_id(message)
        if message_id is None:
            return await self._error(interaction, "delete_after", "أرسل رابط الرسالة أو معرّفها.")
        try:
            count = await self._purge_relative(interaction.channel, message_id, before=False)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "delete_after", "تعذر العثور على الرسالة أو حذف ما بعدها.")
        return await self._respond(interaction, "delete_after", "🗑️ حذف ما بعد الرسالة", f"تم حذف **{count}** رسالة.", categories=("log_message",), color=0xEF4444)

    @app_commands.command(name="delete_before", description="حذف الرسائل قبل رسالة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def delete_before(self, interaction: discord.Interaction, message: str):
        message_id = self._message_id(message)
        if message_id is None:
            return await self._error(interaction, "delete_before", "أرسل رابط الرسالة أو معرّفها.")
        try:
            count = await self._purge_relative(interaction.channel, message_id, before=True)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "delete_before", "تعذر العثور على الرسالة أو حذف ما قبلها.")
        return await self._respond(interaction, "delete_before", "🗑️ حذف ما قبل الرسالة", f"تم حذف **{count}** رسالة.", categories=("log_message",), color=0xEF4444)

    async def _restriction_response(
        self,
        interaction: discord.Interaction,
        command_name: str,
        title: str,
        description: str,
        *,
        member: discord.Member,
        color: int,
    ):
        return await self._respond(
            interaction,
            command_name,
            title,
            description,
            categories=("log_sanctions", "log_automod"),
            color=color,
            fields=[("👤 العضو", f"{member.mention} (`{member.id}`)", True), ("📍 القناة", interaction.channel.mention, True)],
        )

    @app_commands.command(name="block_write", description="منع عضو من الكتابة في القناة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def block_write(self, interaction: discord.Interaction, member: discord.Member):
        try:
            overwrite = self._overwrite_channel(interaction.channel, member, send_messages=False, send_messages_in_threads=False)
            await interaction.channel.set_permissions(member, overwrite=overwrite, reason=f"block_write by {interaction.user}")
            await add_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "write_block")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "block_write", "تعذر منع العضو من الكتابة.")
        return await self._restriction_response(interaction, "block_write", "✋ حظر كتابة", f"تم منع {member.mention} من الكتابة.", member=member, color=0xF97316)

    @app_commands.command(name="unblock_write", description="رفع حظر الكتابة عن عضو")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def unblock_write(self, interaction: discord.Interaction, member: discord.Member):
        try:
            await interaction.channel.set_permissions(member, overwrite=None, reason=f"unblock_write by {interaction.user}")
            await remove_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "write_block")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "unblock_write", "تعذر رفع حظر الكتابة.")
        return await self._restriction_response(interaction, "unblock_write", "✅ رفع حظر الكتابة", f"عاد {member.mention} للوضع الطبيعي.", member=member, color=0x22C55E)

    @app_commands.command(name="hide_member", description="إخفاء القناة عن عضو محدد")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def hide_member(self, interaction: discord.Interaction, member: discord.Member):
        try:
            overwrite = self._overwrite_channel(interaction.channel, member, view_channel=False)
            await interaction.channel.set_permissions(member, overwrite=overwrite, reason=f"hide_member by {interaction.user}")
            await add_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "hide_member")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "hide_member", "تعذر إخفاء القناة عن العضو.")
        return await self._restriction_response(interaction, "hide_member", "🙈 إخفاء عضو", f"تم إخفاء القناة عن {member.mention}.", member=member, color=0xF97316)

    @app_commands.command(name="show_member", description="إظهار القناة لعضو محدد")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def show_member(self, interaction: discord.Interaction, member: discord.Member):
        try:
            await interaction.channel.set_permissions(member, overwrite=None, reason=f"show_member by {interaction.user}")
            await remove_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "hide_member")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "show_member", "تعذر إظهار القناة للعضو.")
        return await self._restriction_response(interaction, "show_member", "👁️ إظهار عضو", f"تم إظهار القناة لـ {member.mention}.", member=member, color=0x22C55E)

    @app_commands.command(name="open_chat_member", description="منح عضو صلاحية الرؤية والكتابة")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def open_chat_member(self, interaction: discord.Interaction, member: discord.Member):
        try:
            overwrite = self._overwrite_channel(
                interaction.channel,
                member,
                view_channel=True,
                send_messages=True,
                read_message_history=True,
            )
            await interaction.channel.set_permissions(member, overwrite=overwrite, reason=f"open_chat_member by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "open_chat_member", "تعذر فتح الشات للعضو.")
        return await self._restriction_response(interaction, "open_chat_member", "🔓 فتح شات لعضو", f"تم منح {member.mention} صلاحية الرؤية والكتابة.", member=member, color=0x22C55E)

    @app_commands.command(name="remove_chat_member", description="إزالة صلاحيات العضو الاستثنائية")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def remove_chat_member(self, interaction: discord.Interaction, member: discord.Member):
        try:
            await interaction.channel.set_permissions(member, overwrite=None, reason=f"remove_chat_member by {interaction.user}")
            await remove_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "write_block")
            await remove_channel_restriction(interaction.guild.id, interaction.channel.id, member.id, "hide_member")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "remove_chat_member", "تعذر إزالة صلاحيات العضو.")
        return await self._restriction_response(interaction, "remove_chat_member", "↩️ إزالة عضو من الشات", f"تمت إعادة مزامنة صلاحيات {member.mention}.", member=member, color=0x22C55E)

    async def _jail_result(
        self,
        interaction: discord.Interaction,
        command_name: str,
        member: discord.Member,
        saved: list[int] | None,
        title: str,
        description: str,
    ):
        if saved is None:
            return await self._error(interaction, command_name, "لا يمكن سجن هذا العضو بسبب ترتيب الرتب أو ملكية السيرفر.")
        return await self._respond(
            interaction,
            command_name,
            title,
            description,
            categories=("log_sanctions", "log_automod"),
            color=0x7C3AED,
            fields=[("الرتب المحفوظة", str(len(saved)), True)],
        )

    @app_commands.command(name="jail", description="سجن عضو")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    async def jail(self, interaction: discord.Interaction, member: discord.Member, reason: str = "سجن عام"):
        async with self._jail_locks[(interaction.guild.id, member.id)]:
            existing = await get_jailed_user(interaction.guild.id, member.id)
            if existing:
                return await self._error(interaction, "jail", "العضو مسجون بالفعل. استخدم فك السجن إذا كانت هناك مشكلة.")
            try:
                saved = await self._apply_jail_roles(interaction, member, reason, "general")
            except Exception:
                logger.exception("Jail failed for member %s", member.id)
                return await self._error(interaction, "jail", "تعذر تطبيق العزل الكامل. تحقق من صلاحيات البوت وترتيب الرتب.")
        return await self._jail_result(interaction, "jail", member, saved, "🔒 سجن عام", f"تم نقل {member.mention} إلى السجن العام.",)

    @app_commands.command(name="solo_jail", description="سجن فردي")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    async def solo_jail(self, interaction: discord.Interaction, member: discord.Member, reason: str = "سجن فردي"):
        async with self._jail_locks[(interaction.guild.id, member.id)]:
            if await get_jailed_user(interaction.guild.id, member.id):
                return await self._error(interaction, "solo_jail", "العضو مسجون بالفعل.")
            private_channel = None
            try:
                private_channel = await interaction.guild.create_text_channel(
                    f"🔒-سجن-{member.name}"[:100],
                    overwrites={
                        interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
                        interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
                        interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
                    },
                    reason=reason,
                )
                saved = await self._apply_jail_roles(interaction, member, reason, "solo", private_channel.id, private_channel)
                if saved is None:
                    raise RuntimeError("member cannot be jailed")
            except Exception:
                logger.exception("Solo jail failed for %s", member.id)
                if private_channel and not await get_jailed_user(interaction.guild.id, member.id):
                    with contextlib.suppress(discord.HTTPException):
                        await private_channel.delete(reason="تعذر تطبيق السجن الفردي")
                return await self._error(interaction, "solo_jail", "تعذر إنشاء السجن الفردي أو تطبيق العزل.")
            with contextlib.suppress(discord.HTTPException):
                await private_channel.send(embed=discord.Embed(title="🔒 سجن فردي", description=f"{member.mention}\\nالسبب: {reason}", color=0x7C3AED), allowed_mentions=discord.AllowedMentions.none())
        return await self._jail_result(interaction, "solo_jail", member, saved, "🔒 سجن فردي", f"تم إنشاء {private_channel.mention} للعضو {member.mention}.")

    @app_commands.command(name="unjail", description="فك السجن")
    @app_commands.check(chat_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    async def unjail(self, interaction: discord.Interaction, member: discord.Member):
        async with self._jail_locks[(interaction.guild.id, member.id)]:
            record = await get_jailed_user(interaction.guild.id, member.id)
            if record is None:
                return await self._error(interaction, "unjail", "لا يوجد سجل سجن لهذا العضو.")
            try:
                await self._restore_jail_permissions(interaction.guild, member, record, "انتهاء السجن")
                await self._restore_jail_roles(interaction.guild, member, record, "انتهاء السجن")
                private_channel_id = int(record.get("private_channel_id") or 0)
                if private_channel_id:
                    private_channel = interaction.guild.get_channel(private_channel_id)
                    if private_channel:
                        await private_channel.delete(reason="انتهاء السجن الفردي")
                await unjail_user(interaction.guild.id, member.id)
            except Exception:
                logger.exception("Failed to restore jailed member %s", member.id)
                return await self._error(interaction, "unjail", "تعذر استرجاع كل الصلاحيات أو الرتب؛ بقي سجل السجن محفوظاً للمحاولة مرة أخرى.")
        return await self._respond(interaction, "unjail", "🔓 فك السجن", f"تم فك السجن عن {member.mention} واسترجاع الرتب المحفوظة.", categories=("log_sanctions", "log_automod"), color=0x22C55E)


async def setup(bot: commands.Bot):
    await bot.add_cog(ChatJailCog(bot))
