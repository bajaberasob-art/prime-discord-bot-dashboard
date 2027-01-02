import asyncio
import aiges_icons as art
from aigon import activity_routes as activity
import inspect
import logging
import math
import os
import random
import re
import shlex
import time
import unicodedata
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import discord
import runtime_diagnostics
import regex as safe_regex
from command_response_service import CommandOutcome
from cogs.command_meta import MASTER_COMMANDS_REGISTRY
from server_command_access import can_use
from routed_command_tree import MOVED_SLASH_PATHS
from command_policy_service import resolve_command_policy
from discord import app_commands
from discord.ext import commands

from database import (
    AUTO_RESPONSE_MAX_LENGTH,
    add_warning,
    get_auto_responders,
    get_command_controls,
    get_command_policies,
    get_guild_settings,
    get_shortcuts,
    delete_auto_responder,
    record_auto_responder_execution,
    save_auto_responder,
    set_auto_responder_enabled as update_auto_responder_enabled,
    save_command_control,
    save_command_policy,
    save_shortcut,
)
from interaction_runtime import (
    InteractionProxy, command_manages_response, command_opens_modal,
    defer_if_needed, mark_manual_response, send_interaction_message,
)
from management_access import member_has_management_tier


HUB_NAME = "➕ اضغط للإنشاء"
LOGGER = logging.getLogger("UtilitiesOrchestrator")
MATCH_TYPES = {"exact", "contains", "regex"}
SHORTCUT_TYPES = {"command", "help", "announcement"}
DISCORD_MESSAGE_LIMIT = 2000


def split_discord_message(content: Any, limit: int = DISCORD_MESSAGE_LIMIT) -> list[str]:
    """Split text into Discord-sized messages, preferring line and word boundaries."""
    text = str(content or "")
    if not text:
        return []
    if limit < 1:
        raise ValueError("limit must be a positive integer")

    chunks: list[str] = []
    while len(text) > limit:
        boundary = text.rfind("\n", 0, limit)
        if boundary < limit // 2:
            boundary = text.rfind(" ", 0, limit)
        end = boundary + 1 if boundary >= limit // 2 else limit
        if end <= 0 or end > limit:
            end = limit
        chunks.append(text[:end])
        text = text[end:]
    if text:
        chunks.append(text)
    return chunks
_ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_ROUTE_LEADERS = (
    re.compile(r"^(?:يا\s+)?(?:[أإا]يجوس|aiges|a[1١۱]|a\s+one|[أإا]ي\s*(?:ون|[1١۱]))\b[\s,:;.!؟?_-]*", re.IGNORECASE),
    re.compile(r"^(?:(?:please|kindly)\s+)?(?:run|execute|use|invoke|trigger|call)\b[\s,:;.!؟?_-]*", re.IGNORECASE),
    re.compile(r"^(?:نفّذ|نفذ|شغّل|شغل|استخدم|استعمل|فعّل|فعل|استدع|استدعي|قم\s+بتنفيذ)\b[\s,:;.!؟?_-]*", re.IGNORECASE),
    re.compile(r"^(?:الاختصار|اختصار|الأمر|امر|command|shortcut)\b[\s,:;.!؟?_-]*", re.IGNORECASE),
)


def _normalize_route_text(value: Any) -> str:
    """Normalize Arabic/English command labels while preserving typed arguments."""
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = _ARABIC_DIACRITICS.sub("", text).replace("ـ", "").casefold()
    text = re.sub(r"[_-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t\r\n,،:;.!؟?/")


def _route_text_variant_pairs(value: Any) -> list[tuple[str, str]]:
    """Return normalized match keys paired with the original text and arguments."""
    current = str(value or "").strip()
    variants: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _ in range(6):
        normalized = _normalize_route_text(current)
        if normalized and normalized not in seen:
            variants.append((normalized, current))
            seen.add(normalized)
        match = next((pattern.match(current) for pattern in _ROUTE_LEADERS if pattern.match(current)), None)
        if match is None or match.end() == 0:
            break
        stripped = current[match.end():].strip(" \t\r\n,،:;.!؟?/")
        if not stripped or stripped == current:
            break
        current = stripped
    return variants


def _route_text_variants(value: Any) -> list[str]:
    """Return normalized forms for compatibility with existing callers."""
    return [normalized for normalized, _source in _route_text_variant_pairs(value)]


def _route_arguments_after_prefix(source: str, normalized_prefix: str) -> str:
    """Extract arguments after a normalized prefix without lowercasing user text."""
    target = _normalize_route_text(normalized_prefix)
    for end in range(1, len(source) + 1):
        if _normalize_route_text(source[:end]) == target:
            return source[end:].strip(" \t\r\n,،:;.!؟?/")
    return ""


def _match_leading_key(text: str, mapping: dict[str, Any]) -> tuple[str, str] | None:
    """Match the longest configured trigger at the start and return its arguments."""
    for key in sorted(mapping, key=len, reverse=True):
        if text == key:
            return key, ""
        if text.startswith(key + " "):
            return key, text[len(key):].strip()
    return None


def _build_command_alias_index(
    controls: dict[str, dict[str, Any]],
) -> dict[str, tuple[str, dict[str, Any]]]:
    """Build an unambiguous normalized alias index for a guild."""
    aliases: dict[str, tuple[str, dict[str, Any]]] = {}
    ambiguous: set[str] = set()
    for command_name, policy in controls.items():
        for alias in policy.get("aliases", []):
            key = _normalize_route_text(alias)
            if not key:
                continue
            previous = aliases.get(key)
            if previous and previous[0] != command_name:
                ambiguous.add(key)
            else:
                aliases[key] = (command_name, policy)
    for key in ambiguous:
        aliases.pop(key, None)
        LOGGER.warning("[COMMAND_ALIAS] تجاهل الاختصار الملتبس بعد التطبيع: %s", key)
    return aliases
COMMAND_HELP_LABELS = {
    "warn": "تحذير",
    "timeout": "تايم أوت",
    "untimeout": "فك التايم أوت",
    "warnings": "سجل التحذيرات",
    "unwarn": "إلغاء تحذير",
    "clear": "مسح الرسائل",
    "lockdown": "قفل المحادثة",
    "slowmode": "الوضع البطيء",
}
COMMAND_PERMISSION_LABELS = {
    "warn": "طرد الأعضاء",
    "timeout": "إدارة الأعضاء",
    "untimeout": "إدارة الأعضاء",
    "warnings": "إدارة الرسائل",
    "unwarn": "إدارة الرسائل",
    "clear": "إدارة الرسائل",
    "lockdown": "إدارة القنوات",
    "slowmode": "إدارة القنوات",
}
BOT_ACTION_PERMISSIONS = {
    "timeout": "moderate_members",
    "untimeout": "moderate_members",
    "warn": "moderate_members",
    "clear": "manage_messages",
    "slowmode": "manage_channels",
    "lockdown": "manage_channels",
}
TARGET_HIERARCHY_COMMANDS = {"timeout", "untimeout", "warn"}
COMMAND_PARAMETER_LABELS = {
    "member": "عضو",
    "user": "عضو",
    "reason": "السبب",
    "minutes": "الدقائق",
    "duration": "المدة",
    "channel": "القناة",
    "category": "القسم",
    "question": "السؤال",
}
SENSITIVE_COMMAND_NAMES = {
    "ban",
    "clear",
    "kick",
    "lockdown",
    "mute",
    "nuke",
    "purge",
    "unban",
    "unmute",
    "warn",
}
ADMIN_COMMAND_MODULES = {
    "cogs.admin",
    "cogs.admin_advanced",
    "cogs.security",
}
MODERATOR_COMMAND_MODULES = {
    "cogs.moderation",
    "cogs.sanctions_voice",
}
ADMIN_COMMAND_NAMES = {
    "lockdown",
    "nuke",
    "set_prefix",
    "set_setting",
    "create_channel",
    "delete_channel",
    "rename_channel",
    "move_channel",
    "set_topic",
    "sync_perms",
    "give_points",
    "take_points",
}
STAFF_COMMAND_NAMES = {
    "give_level",
    "take_level",
    "claim",
    "close",
    "reopen",
    "reassign",
    "ticket_claim",
    "ticket_close",
    "ticket_reopen",
    "ticket_reassign",
}


def command_management_tier(command: Any) -> str | None:
    """Classify management commands for the additive per-guild role gate."""
    callback = getattr(command, "callback", None)
    module = str(getattr(callback, "__module__", ""))
    name = str(
        getattr(command, "qualified_name", None)
        or getattr(command, "name", "")
    ).lower().split()[-1]
    if module in ADMIN_COMMAND_MODULES or name in ADMIN_COMMAND_NAMES:
        return "admin"
    if module in MODERATOR_COMMAND_MODULES:
        return "moderator"
    if name in {"lockdown", "nuke"}:
        return "admin"
    if name in SENSITIVE_COMMAND_NAMES:
        return "moderator"
    if name in STAFF_COMMAND_NAMES:
        return "staff"
    if module == "cogs.tools_channels" and name.startswith(
        ("create_", "delete_", "rename_", "move_", "set_", "sync_")
    ):
        return "admin"
    return None


async def dynamic_prefix(
    bot: commands.Bot,
    message: discord.Message,
) -> list[str]:
    """Resolve mentions plus the guild prefix from the shared settings cache."""
    prefix = "!"
    if message.guild is not None:
        try:
            snapshot = await get_guild_settings(message.guild.id)
            configured = snapshot["settings"].get("prefix")
            if isinstance(configured, str) and configured.strip():
                prefix = configured.strip()[:5]
        except Exception:
            LOGGER.exception("[PREFIX] تعذر قراءة بادئة السيرفر %s", message.guild.id)
    prefixes = commands.when_mentioned_or(prefix)(bot, message)
    if message.guild is not None and is_bare_rank_mention(message.content):
        # Keep the no-prefix exception narrowly scoped to the exact Arabic rank
        # alias followed by a Discord member mention.
        return ["", *prefixes]
    return prefixes


def is_bare_rank_mention(content: str | None) -> bool:
    """Match only the requested prefixless ``لفل @member`` message form."""
    return bool(re.fullmatch(r"لفل\s+<@!?[0-9]+>", str(content or "").strip()))


class CommandIntercepted(commands.CheckFailure):
    """A command was intentionally blocked by a guild policy."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class TokenBucket:
    tokens: float
    updated_at: float


def aigon_alias(content):
    """Only exact shortcuts. User-defined routes always take precedence."""
    text = content.strip().casefold()
    if text == "ag":
        return "wallet", ""
    match = re.fullmatch(r"(g|ga|gr) +(<@!?[0-9]{15,20}>) +([0-9٠-٩]{1,10})([km]?)(?: +(?:ag|aigon|آيغون|ايغون))?", text)
    if match:
        amount = int(match[3]) * {"": 1, "k": 1000, "m": 1000000}[match[4]]
        if 0 < amount <= 1_000_000_000:
            return {"g":"pay", "ga":"give_points", "gr":"take_points"}[match[1]], f"{match[2]} {amount}"


class ShortcutInteractionResponse:
    def __init__(self, interaction: "ShortcutInteraction"):
        self.interaction = interaction
        self._done = False

    def is_done(self) -> bool:
        return self._done

    async def defer(self, **kwargs):
        self._done = True

    async def send_message(self, content=None, **kwargs):
        self._done = True
        self.interaction._record_response(content, kwargs)
        return await self.interaction._deliver(content, **kwargs)


class ShortcutFollowup:
    def __init__(self, interaction: "ShortcutInteraction"):
        self.interaction = interaction

    async def send(self, content=None, **kwargs):
        self.interaction._record_response(content, kwargs)
        return await self.interaction._deliver(content, **kwargs)


class ShortcutInteraction:
    """Interaction adapter used when a command is triggered by message text."""

    def __init__(self, message: discord.Message, command=None):
        self.message = message
        self.id = getattr(message, "id", None)
        self.user = message.author
        self.guild = message.guild
        self.guild_id = getattr(self.guild, "id", None)
        self.channel = message.channel
        self.channel_id = message.channel.id
        self.command = command
        self.client = message._state._get_client() if getattr(message, "_state", None) else None
        self.namespace = SimpleNamespace()
        permissions_for = getattr(message.channel, "permissions_for", None)
        self.permissions = (
            permissions_for(message.author) if permissions_for is not None
            else getattr(message.author, "guild_permissions", discord.Permissions.none())
        )
        me = getattr(message.guild, "me", None)
        self.app_permissions = (
            permissions_for(me) if permissions_for is not None and me is not None
            else getattr(me, "guild_permissions", discord.Permissions.none())
        )
        self._shortcut_adapter = True
        self.response_error = False
        self.command_outcome = None
        self._private_reply = False
        self._last_message = None
        self.response_messages: list[tuple[Any, dict[str, Any]]] = []
        self.response = ShortcutInteractionResponse(self)
        self.followup = ShortcutFollowup(self)

    async def _deliver(self, content=None, **kwargs):
        """A text shortcut cannot send an ephemeral Discord interaction reply."""
        private = bool(kwargs.pop("ephemeral", False))
        self._private_reply = private
        kwargs.pop("wait", None)
        kwargs.setdefault("allowed_mentions", discord.AllowedMentions.none())
        if private:
            # Prefix messages cannot create ephemeral interaction responses.
            # Never DM or expose protected data to a public channel.
            self._last_message = None
            path = getattr(self.command, "qualified_name", None) or getattr(self.command, "name", None)
            hint = f"ℹ️ استخدم `/{path}` لعرض الرد لك داخل القناة." if path else "ℹ️ استخدم أمر السلاش لعرض الرد لك داخل القناة."
            await self.channel.send(
                hint,
                delete_after=7, allowed_mentions=discord.AllowedMentions.none(),
            )
            return None
        self._private_reply = False
        try:
            self._last_message = await self.channel.send(content, **kwargs)
        except (discord.Forbidden, discord.HTTPException):
            if self.command_outcome == CommandOutcome.SUCCESS:
                LOGGER.exception("Command succeeded but channel receipt could not be delivered")
                return None
            raise
        return self._last_message

    async def original_response(self):
        return self._last_message

    async def edit_original_response(self, **kwargs):
        if self._last_message is None:
            if self._private_reply:
                return None
            return await self._deliver(**kwargs)
        return await self._last_message.edit(**kwargs)

    def set_command_outcome(self, outcome: CommandOutcome):
        self.command_outcome = outcome

    def _record_response(self, content: Any, kwargs: dict[str, Any]) -> None:
        self.response_messages.append((content, dict(kwargs)))
        embed = kwargs.get("embed")
        values = [str(content or "")]
        if embed is not None:
            values.extend(
                str(getattr(embed, attribute, "") or "")
                for attribute in ("title", "description")
            )
        # Only explicit leading failure language marks a callback as failed.
        # Searching anywhere caused false negatives when success text mentioned
        # prior failures or a phrase such as "تعذر سابقاً".
        failure_prefixes = (
            "❌", "⛔", "⚠️ الاستخدام", "⚠️ تعذر", "⚠️ فشل",
            "غير مسموح", "تعذر تنفيذ", "تعذر إكمال", "فشل تنفيذ",
            "فشل فحص", "لا يمكن تنفيذ", "لا تملك صلاحية",
            "ليس لديك صلاحية", "لم أجد الأمر", "هذا الأمر معطل",
            "الأمر معطل", "الأمر متوقف", "رفض discord",
        )
        response_parts = [str(content or "")]
        if embed is not None:
            response_parts.extend(
                str(getattr(embed, attribute, "") or "")
                for attribute in ("title", "description")
            )
        for part in response_parts:
            normalized = re.sub(r"^\s+", "", part).casefold()
            if any(normalized.startswith(marker) for marker in failure_prefixes):
                self.response_error = True
                break


class VoiceControl(discord.ui.View):
    def __init__(self, channel: discord.VoiceChannel, owner: discord.Member):
        super().__init__(timeout=None)
        self.channel, self.owner = channel, owner

    async def interaction_check(self, itx: discord.Interaction) -> bool:
        if (
            itx.user.id != self.owner.id
            and not itx.user.guild_permissions.administrator
        ):
            await itx.response.send_message(
                "❌ التحكم متاح لمالك الروم فقط!",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.button(
        label=None,
        style=discord.ButtonStyle.secondary,
        emoji="🔒",
    )
    async def lock(
        self,
        itx: discord.Interaction,
        btn: discord.ui.Button,
    ):
        overwrite = self.channel.overwrites_for(itx.guild.default_role)
        overwrite.connect = False
        await self.channel.set_permissions(
            itx.guild.default_role,
            overwrite=overwrite,
        )
        await itx.response.send_message(
            "🔒 تم قفل الروم ومنع الدخول.",
            ephemeral=True,
        )

    @discord.ui.button(
        label=None,
        style=discord.ButtonStyle.secondary,
        emoji="🔓",
    )
    async def unlock(
        self,
        itx: discord.Interaction,
        btn: discord.ui.Button,
    ):
        overwrite = self.channel.overwrites_for(itx.guild.default_role)
        overwrite.connect = None
        await self.channel.set_permissions(
            itx.guild.default_role,
            overwrite=overwrite,
        )
        await itx.response.send_message(
            "🔓 تم فتح الروم للجميع.",
            ephemeral=True,
        )

    @discord.ui.button(
        label=None,
        style=discord.ButtonStyle.secondary,
        emoji="👥",
    )
    async def limit(
        self,
        itx: discord.Interaction,
        btn: discord.ui.Button,
    ):
        await self.channel.edit(user_limit=5)
        await itx.response.send_message(
            "👥 تم ضبط الحد الأقصى إلى 5 أعضاء.",
            ephemeral=True,
        )


class Utilities(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.temp_voice = {}
        self.help_icons = {}
        self.icon_worker = None
        self._help_icon_lock = asyncio.Lock()
        self.auto_responders: dict[int, list[dict[str, Any]]] = {}
        self.shortcuts: dict[int, list[dict[str, Any]]] = {}
        self.command_controls: dict[int, dict[str, dict[str, Any]]] = {}
        self.command_aliases: dict[int, dict[str, tuple[str, dict[str, Any]]]] = {}
        self._cooldowns: dict[tuple[int, int, int], TokenBucket] = {}
        # Message IDs claimed by a command/shortcut route prevent concurrent
        # Utilities and PRIME-AI listeners from executing the same action twice.
        self._dispatch_message_claims: dict[int, float] = {}
        self._check_registered = False
        self._original_tree_check = getattr(self.bot.tree, "interaction_check", None)
        self.bot.tree.interaction_check = self.app_command_interceptor
        self.bot.add_check(self.command_interceptor)
        self._check_registered = True

    async def cog_unload(self):
        if getattr(self, "icon_worker", None):
            self.icon_worker.cancel()
            await asyncio.gather(self.icon_worker, return_exceptions=True)
        if self._check_registered:
            self.bot.remove_check(self.command_interceptor)
            self._check_registered = False
        if self._original_tree_check is not None:
            self.bot.tree.interaction_check = self._original_tree_check

    async def get_guild_commands_status(self, guild_id: int) -> dict[str, Any]:
        """Return command policy state merged with the commands currently loaded."""
        guild_id = int(guild_id)
        controls = await self._load_command_controls(guild_id)
        snapshot = await get_guild_settings(guild_id)
        known = {}
        for command in self.bot.commands:
            if command.hidden:
                continue
            known[command.qualified_name] = {
                "command_name": command.qualified_name,
                "cog": getattr(command, "cog_name", None) or "Commands",
                "enabled": True,
                "allowed_roles": [],
                "allowed_channels": [],
                "configured": False,
                "aliases": list(command.aliases),
                "permission_warnings": [],
            }
        for command in self.bot.tree.walk_commands():
            if getattr(command, "hidden", False):
                continue
            binding = getattr(command, "binding", None)
            known.setdefault(
                command.qualified_name,
                {
                    "command_name": command.qualified_name,
                    "cog": binding.__class__.__name__ if binding else "Slash Commands",
                    "enabled": True,
                    "allowed_roles": [],
                    "allowed_channels": [],
                    "configured": False,
                    "aliases": [],
                    "permission_warnings": [],
                },
            )
        for name, control in controls.items():
            item = known.setdefault(
                name,
                {
                    "command_name": name,
                    "cog": "Configured",
                    "enabled": True,
                    "allowed_roles": [],
                    "allowed_channels": [],
                    "configured": False,
                    "aliases": [],
                    "permission_warnings": [],
                },
            )
            item.update(
                enabled=bool(control["enabled"]),
                allowed_roles=list(control["allowed_roles"]),
                allowed_channels=list(control.get("allowed_channels", [])),
                custom_aliases=list(control.get("aliases", [])),
                auto_delete_seconds=int(control.get("auto_delete_seconds") or 0),
                response_style=str(control.get("response_style") or "default"),
                response_template=str(control.get("response_template") or ""),
                configured=True,
                updated_at=control.get("updated_at"),
            )
        for item in known.values():
            command_name = str(item["command_name"]).lower().split()[-1]
            if (
                item["enabled"]
                and not item["allowed_roles"]
                and not item.get("allowed_channels")
                and command_name in SENSITIVE_COMMAND_NAMES
            ):
                item["permission_warnings"] = [
                    "أمر حساس متاح لجميع الأعضاء؛ قيّده برتبة إدارة أو إشراف."
                ]
        return {
            "guild_id": str(guild_id),
            "prefix": snapshot["settings"].get("prefix", "!"),
            "commands": sorted(known.values(), key=lambda item: item["command_name"]),
        }

    async def _load_command_controls(
        self,
        guild_id: int,
        *,
        refresh: bool = False,
    ) -> dict[str, dict[str, Any]]:
        guild_id = int(guild_id)
        stored = await get_command_policies(guild_id, refresh=refresh)
        controls = {name: policy for name, policy in stored.items() if name not in MOVED_SLASH_PATHS}
        for old, current in MOVED_SLASH_PATHS.items():
            if old in stored:
                controls.setdefault(current, stored[old])
        self.command_controls[guild_id] = controls
        self.command_aliases[guild_id] = _build_command_alias_index(controls)
        return controls

    async def toggle_command(
        self,
        guild_id: int,
        command_name: str,
        enabled: bool,
        allowed_roles: list[int | str] | None = None,
        allowed_channels: list[int | str] | None = None,
        aliases: list[str] | None = None,
        auto_delete_seconds: int | None = None,
        response_style: str | None = None,
        response_template: str | None = None,
    ) -> dict[str, Any]:
        """Persist and publish a command's enabled/role policy."""
        name = str(command_name).strip().lower()
        if not name or len(name) > 100:
            raise ValueError("command_name must be a non-empty command name")
        name = MOVED_SLASH_PATHS.get(name, name)
        roles = [str(role_id) for role_id in (allowed_roles or []) if str(role_id).isdigit()]
        if len(roles) > 25:
            raise ValueError("allowed_roles cannot contain more than 25 roles")
        channels = [str(channel_id) for channel_id in (allowed_channels or []) if str(channel_id).isdigit()]
        if len(channels) > 25:
            raise ValueError("allowed_channels cannot contain more than 25 channels")
        if aliases is not None:
            aliases = [
                str(alias).strip().lstrip("!/")
                for alias in aliases
                if str(alias).strip()
            ]
            if len(aliases) > 20 or any(
                len(alias) > 80 or any(char.isspace() for char in alias)
                for alias in aliases
            ):
                raise ValueError("aliases must contain up to 20 single words")
        controls = await self._load_command_controls(guild_id, refresh=True)
        if aliases is not None:
            requested_keys = {_normalize_route_text(alias) for alias in aliases}
            if "" in requested_keys:
                raise ValueError("الاختصار فارغ بعد التطبيع")
            for other_name, policy in controls.items():
                if other_name == name:
                    continue
                collision = requested_keys & {_normalize_route_text(alias) for alias in policy.get("aliases", [])}
                if collision:
                    raise ValueError(f"الاختصار «{sorted(collision)[0]}» مرتبط بالأمر {other_name}")
        result = await save_command_policy(
            guild_id,
            controls.get(name, {}).get("command_name") or name,
            bool(enabled),
            allowed_roles=roles,
            allowed_channels=channels,
            aliases=aliases,
            auto_delete_seconds=auto_delete_seconds,
            response_style=response_style,
            response_template=response_template,
        )
        result["custom_aliases"] = list(result.get("aliases", []))
        self.command_controls.setdefault(int(guild_id), {})[name] = result
        self.command_aliases[int(guild_id)] = _build_command_alias_index(
            self.command_controls[int(guild_id)]
        )
        return {**result, "command_name": name}

    async def sync_auto_responders(self, guild_id: int) -> dict[str, int]:
        """Refresh the in-memory trigger and shortcut registries for one guild."""
        guild_id = int(guild_id)
        responders = await get_auto_responders(guild_id)
        valid = []
        for responder in responders:
            if responder["match_type"] not in MATCH_TYPES:
                LOGGER.warning("[AUTORESPONDER] نوع مطابقة غير معروف: %s", responder)
                continue
            if responder["match_type"] == "regex":
                try:
                    responder["_compiled"] = safe_regex.compile(
                        responder["trigger"], safe_regex.IGNORECASE
                    )
                except safe_regex.error:
                    LOGGER.warning(
                        "[AUTORESPONDER] Regex غير صالح في السيرفر %s: %s",
                        guild_id,
                        responder["trigger"],
                    )
                    continue
            valid.append(responder)
        self.auto_responders[guild_id] = valid
        self.shortcuts[guild_id] = await get_shortcuts(guild_id)
        self._prune_buckets(guild_id)
        return {
            "responders": len(valid),
            "shortcuts": len(self.shortcuts[guild_id]),
        }

    async def add_auto_responder(
        self,
        guild_id: int,
        trigger: str,
        match_type: str,
        response: str,
        *,
        enabled: bool = True,
        cooldown_seconds: float = 5.0,
        bucket_capacity: int = 1,
        channel_id: int | str | None = None,
        target_type: str = "everyone",
        target_id: int | str | None = 0,
        reaction_emoji: str = "",
    ) -> dict[str, Any]:
        """Management helper for creating a trigger without touching SQL."""
        match_type = str(match_type).strip().lower()
        trigger = str(trigger).strip()
        if match_type not in MATCH_TYPES:
            raise ValueError(f"match_type must be one of {sorted(MATCH_TYPES)}")
        if not trigger or len(trigger) > 500:
            raise ValueError("trigger must contain 1-500 characters")
        if match_type == "regex":
            try:
                safe_regex.compile(trigger, safe_regex.IGNORECASE)
            except safe_regex.error as error:
                raise ValueError(f"Regex غير صالح: {error}") from error
        if len(str(response)) > AUTO_RESPONSE_MAX_LENGTH:
            raise ValueError(
                f"الرد التلقائي يجب ألا يتجاوز {AUTO_RESPONSE_MAX_LENGTH} حرفاً"
            )
        if enabled:
            conflict_probe = {"trigger": trigger, "match_type": match_type}
            if match_type == "regex":
                conflict_probe["_compiled"] = safe_regex.compile(
                    trigger, safe_regex.IGNORECASE
                )
            conflicts = self.find_responder_shortcut_conflicts(
                conflict_probe, await get_shortcuts(guild_id)
            )
            if conflicts:
                shortcut = conflicts[0]
                raise ValueError(
                    f"تعارض مع الاختصار النشط «{shortcut['trigger']}». "
                    "غيّر كلمة الرد التلقائي أو عطّل الاختصار أولاً."
                )
        target_type = str(target_type).strip().lower()
        if target_type not in {"everyone", "role", "user"}:
            raise ValueError("target_type must be one of everyone, role, user")
        try:
            target_id = max(0, int(target_id or 0))
        except (TypeError, ValueError) as error:
            raise ValueError("target_id must be a numeric Discord ID") from error
        if target_type != "everyone" and target_id <= 0:
            raise ValueError("target_id is required for role and user targets")
        item = await save_auto_responder(
            guild_id,
            trigger,
            match_type,
            response,
            enabled=enabled,
            cooldown_seconds=cooldown_seconds,
            bucket_capacity=bucket_capacity,
            channel_id=channel_id,
            target_type=target_type,
            target_id=target_id,
            reaction_emoji=reaction_emoji,
        )
        await self.sync_auto_responders(guild_id)
        return item

    async def delete_auto_responder(self, guild_id: int, rule_id: int) -> bool:
        deleted = await delete_auto_responder(guild_id, rule_id)
        if deleted:
            await self.sync_auto_responders(guild_id)
        return deleted

    async def set_auto_responder_enabled(
        self, guild_id: int, rule_id: int, enabled: bool
    ) -> dict[str, Any] | None:
        if enabled:
            rules = await get_auto_responders(guild_id, include_disabled=True)
            current = next(
                (item for item in rules if int(item["id"]) == int(rule_id)), None
            )
            if current is None:
                return None
            shortcuts = await get_shortcuts(guild_id)
            conflicts = self.find_responder_shortcut_conflicts(current, shortcuts)
            if conflicts:
                shortcut = conflicts[0]
                raise ValueError(
                    f"تعارض مع الاختصار النشط «{shortcut['trigger']}». "
                    "عطّل الاختصار أو غيّر كلمة الرد قبل تفعيل القاعدة."
                )
        rule = await update_auto_responder_enabled(guild_id, rule_id, enabled)
        if rule is not None:
            await self.sync_auto_responders(guild_id)
        return rule

    async def add_shortcut(
        self,
        guild_id: int,
        trigger: str,
        target_type: str,
        *,
        target: str = "",
        announcement: str = "",
        enabled: bool = True,
    ) -> dict[str, Any]:
        target_type = str(target_type).strip().lower()
        trigger = str(trigger).strip()
        if enabled:
            conflicts = await self.find_shortcut_responder_conflicts(guild_id, trigger)
            if conflicts:
                responder = conflicts[0]
                raise ValueError(
                    f"تعارض مع الرد التلقائي «{responder['trigger']}». "
                    "غيّر كلمة الاختصار أو عطّل قاعدة الرد أولاً."
                )
        if target_type not in SHORTCUT_TYPES:
            raise ValueError(f"target_type must be one of {sorted(SHORTCUT_TYPES)}")
        if not trigger or len(trigger) > 100:
            raise ValueError("shortcut trigger must contain 1-100 characters")
        if target_type == "command" and not str(target).strip():
            raise ValueError("command shortcuts need a target command")
        if target_type == "announcement" and not str(announcement).strip():
            raise ValueError("announcement shortcuts need announcement text")
        item = await save_shortcut(
            guild_id,
            trigger,
            target_type,
            target=target,
            announcement=announcement,
            enabled=enabled,
        )
        await self.sync_auto_responders(guild_id)
        return item

    async def _management_access_reason(
        self,
        command: Any,
        member: Any,
        guild: discord.Guild,
    ) -> str | None:
        required_tier = command_management_tier(command)
        if required_tier is None:
            return None
        try:
            snapshot = await get_guild_settings(int(guild.id))
        except Exception:
            LOGGER.exception(
                "[MANAGEMENT_ROLES] تعذر تحميل إعدادات الرتب للسيرفر %s",
                guild.id,
            )
            return "⛔ تعذر التحقق من مستوى إدارة AIGES الآن."
        if member_has_management_tier(
            member,
            guild,
            snapshot.get("settings", {}),
            required_tier,
        ):
            return None
        labels = {
            "staff": "Staff",
            "moderator": "Moderator",
            "admin": "Admin",
        }
        return (
            f"⛔ يتطلب هذا الأمر رتبة AIGES {labels[required_tier]} "
            "أو رتبة أعلى."
        )

    async def command_interceptor(self, ctx: commands.Context) -> bool:
        """Apply the guild command matrix before a prefix command is invoked."""
        if ctx.command is not None and not can_use(ctx.command, ctx.guild, ctx.author):
            raise CommandIntercepted("هذا الأمر للمسؤولين فقط.")
        if ctx.guild is None or ctx.command is None:
            return True
        if not await activity.gate(getattr(self, "bot", None), ctx,
                                   management=command_management_tier(ctx.command) is not None):
            raise activity.Handled()
        guild_id = int(ctx.guild.id)
        reason = await self._management_access_reason(
            ctx.command, ctx.author, ctx.guild
        )
        if reason:
            raise CommandIntercepted(reason)
        controls = self.command_controls.get(guild_id)
        if controls is None:
            controls = await self._load_command_controls(guild_id)
        control = controls.get(ctx.command.qualified_name.lower())
        if not control:
            return True
        member = ctx.author
        if not control["enabled"]:
            raise CommandIntercepted(
                f"الأمر `{ctx.command.qualified_name}` معطّل في هذا السيرفر."
            )
        allowed_channels = {
            str(channel_id) for channel_id in control.get("allowed_channels", [])
        }
        target = activity.destination(ctx)
        if allowed_channels and (str(ctx.channel.id) not in allowed_channels
                                 or (target and str(target.id) not in allowed_channels)):
            raise CommandIntercepted(
                "⚠️ هذا الأمر مخصص للعمل في قنوات محددة فقط."
            )
        allowed_roles = {str(role_id) for role_id in control["allowed_roles"]}
        if allowed_roles:
            member_roles = {
                str(role.id) for role in getattr(member, "roles", [])
            }
            if not member_roles.intersection(allowed_roles):
                raise CommandIntercepted(
                    "⛔ ليس لديك الرتبة المسموح لها باستخدام هذا الأمر."
                )
        return True

    async def app_command_interceptor(self, interaction: discord.Interaction) -> bool:
        """Apply the same policy to Slash Commands before Discord invokes them."""
        if interaction.command is not None and not can_use(interaction.command, interaction.guild, interaction.user):
            await self._send_policy_denial(interaction, "هذا الأمر للمسؤولين فقط.")
            return False
        if interaction.guild is None or interaction.command is None:
            return True
        if not await activity.gate(getattr(self, "bot", None), interaction, slash=True,
                                   management=command_management_tier(interaction.command) is not None):
            return False
        autocomplete = getattr(interaction, "type", None) is discord.InteractionType.autocomplete
        # ACK before loading policy state or touching any guild data. The
        # command runtime will pass a follow-up-aware proxy to the callback.
        deferred = False
        if not autocomplete and not command_manages_response(interaction.command):
            if activity.destination(interaction):
                deferred = await defer_if_needed(interaction, ephemeral=True)
            else:
                deferred = await defer_if_needed(interaction)
        if self._original_tree_check is not None:
            try:
                original_allowed = await self._original_tree_check(
                    InteractionProxy(interaction, deferred=True) if deferred else interaction
                )
            except Exception:
                LOGGER.exception("[COMMAND_POLICY] original interaction check failed")
                return False
            if original_allowed is False:
                return False
        environment_error = None if autocomplete else self._command_environment_error(interaction)
        if environment_error:
            await self._send_policy_denial(interaction, environment_error)
            return False
        guild_id = int(interaction.guild.id)
        command_name = interaction.command.qualified_name.lower()
        leaf_name = str(getattr(interaction.command, "name", "")).lower()
        management_reason = await self._management_access_reason(
            interaction.command,
            interaction.user,
            interaction.guild,
        )
        if management_reason:
            await self._send_policy_denial(interaction, management_reason)
            return False
        controls = self.command_controls.get(guild_id)
        if controls is None:
            controls = await self._load_command_controls(guild_id)
        control = resolve_command_policy(controls, command_name, leaf_name)
        if not control:
            return True
        reason = None
        if not control["enabled"]:
            reason = f"الأمر `/{interaction.command.qualified_name}` معطّل في هذا السيرفر."
        else:
            allowed_channels = {
                str(channel_id) for channel_id in control.get("allowed_channels", [])
            }
            target = activity.destination(interaction)
            if allowed_channels and (str(interaction.channel_id) not in allowed_channels
                                     or (target and str(target.id) not in allowed_channels)):
                reason = (
                    "⚠️ هذا الأمر مخصص للعمل في قنوات محددة فقط. "
                    "غير مسموح في هذه القناة."
                )
            allowed_roles = {str(role_id) for role_id in control["allowed_roles"]}
            member_roles = {
                str(role.id) for role in getattr(interaction.user, "roles", [])
            }
            if not reason and allowed_roles and not member_roles.intersection(allowed_roles):
                reason = (
                    "⛔ ليس لديك الرتبة المسموح لها باستخدام هذا الأمر."
                )
        if reason:
            await self._send_policy_denial(interaction, reason)
            return False
        return True

    @staticmethod
    def _command_environment_error(interaction: discord.Interaction) -> str | None:
        """Check channel bot permissions and target hierarchy before callbacks."""
        command_name = str(
            getattr(getattr(interaction, "command", None), "qualified_name", "")
        ).lower()
        leaf_name = str(getattr(getattr(interaction, "command", None), "name", "")).lower()
        required_permission = BOT_ACTION_PERMISSIONS.get(command_name) or BOT_ACTION_PERMISSIONS.get(leaf_name)
        guild = getattr(interaction, "guild", None)
        channel = getattr(interaction, "channel", None)
        me = getattr(guild, "me", None)
        if required_permission and me is not None and channel is not None:
            try:
                permissions = channel.permissions_for(me)
            except (AttributeError, TypeError):
                permissions = None
            if permissions is not None and not getattr(permissions, required_permission, False):
                return f"❌ البوت لا يملك صلاحية `{required_permission}` في هذه القناة."

        if command_name not in TARGET_HIERARCHY_COMMANDS and leaf_name not in TARGET_HIERARCHY_COMMANDS:
            return None
        namespace = getattr(interaction, "namespace", None)
        target = getattr(namespace, "member", None)
        if target is None or me is None:
            return None
        target_top = getattr(target, "top_role", None)
        bot_top = getattr(me, "top_role", None)
        user_top = getattr(getattr(interaction, "user", None), "top_role", None)
        if target_top is None or bot_top is None:
            return None
        if getattr(target, "id", None) == getattr(me, "id", None):
            return "❌ لا يمكن للبوت تنفيذ هذا الإجراء على نفسه."
        if target_top >= bot_top:
            return "❌ رتبة البوت يجب أن تكون أعلى من رتبة العضو المستهدف."
        guild_owner_id = getattr(guild, "owner_id", None)
        if (
            getattr(interaction.user, "id", None) != guild_owner_id
            and user_top is not None
            and target_top >= user_top
        ):
            return "❌ رتبتك يجب أن تكون أعلى من رتبة العضو المستهدف."
        return None

    @staticmethod
    async def _send_policy_denial(interaction: discord.Interaction, reason: str) -> None:
        try:
            if getattr(interaction, "type", None) is discord.InteractionType.autocomplete:
                await interaction.response.autocomplete([])
                return
            await send_interaction_message(
                interaction, reason, ephemeral=getattr(interaction, "_shortcut_adapter", False) is not True,
            )
        except (discord.Forbidden, discord.HTTPException, discord.NotFound):
            LOGGER.error("[COMMAND_POLICY] تعذر إرسال رسالة الرفض", exc_info=True)

    @commands.Cog.listener("on_ready")
    async def refresh_help_icons(self):
        if self.icon_worker is None or self.icon_worker.done():
            self.icon_worker = asyncio.create_task(self.install_icons())

    async def install_icons(self):
        async with self._help_icon_lock:
            while not self.bot.is_closed():
                try:
                    done = await art.sync(self.bot)
                    self.help_icons = art.help_set()
                    voice = getattr(self.bot, "get_cog", lambda _: None)("TempVoice")
                    if voice and voice.restoring:
                        await asyncio.shield(voice.restoring)
                    if voice and voice.ready and any(k.startswith("room_") for k in art.icons):
                        await voice.sync_icon_panels()
                    if done:
                        return
                except Exception:
                    LOGGER.exception("AIGES icon sync deferred")
                await asyncio.sleep(900)

    @commands.Cog.listener()
    async def on_ready(self):
        for guild in list(self.bot.guilds):
            try:
                await self.sync_auto_responders(guild.id)
                await self.get_guild_commands_status(guild.id)
            except Exception:
                LOGGER.exception(
                    "[ORCHESTRATOR] تعذر مزامنة إعدادات السيرفر %s", guild.id
                )

    @commands.Cog.listener()
    async def on_command_error(self, ctx: commands.Context, error: Exception):
        if isinstance(error, activity.Handled):
            return
        if isinstance(error, CommandIntercepted):
            try:
                await ctx.send(f"⛔ {error.reason}", delete_after=7)
            except (discord.Forbidden, discord.HTTPException):
                LOGGER.debug("[COMMAND_POLICY] تعذر إرسال رسالة الحظر", exc_info=True)
            return
        LOGGER.error(
            "[COMMAND] فشل أمر Prefix %s في السيرفر %s",
            getattr(getattr(ctx, "command", None), "qualified_name", "unknown"),
            getattr(getattr(ctx, "guild", None), "id", None),
            exc_info=(type(error), error, error.__traceback__),
        )
        try:
            await ctx.send(
                "⚠️ تعذر تنفيذ الأمر. تم تسجيل الخطأ للمراجعة.",
                delete_after=7,
            )
        except (discord.Forbidden, discord.HTTPException):
            LOGGER.error("[COMMAND] تعذر إرسال رسالة الخطأ", exc_info=True)

    @commands.Cog.listener()
    @runtime_diagnostics.timed_async("commands.utilities_listener")
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        if is_bare_rank_mention(message.content):
            # The bot's normal prefix-command dispatcher owns this exact
            # built-in alias; do not also route it through dashboard shortcuts.
            return
        # Let a registered Prefix command be handled only by discord.py's normal
        # process_commands path. Intercepting it here could execute it twice.
        try:
            context = await self.bot.get_context(message)
            if bool(getattr(context, "valid", False)):
                return
        except Exception:
            LOGGER.debug(
                "[ORCHESTRATOR] Prefix context check failed; continuing with guarded routes.",
                exc_info=True,
            )
        guild_id = int(message.guild.id)
        if await self._dispatch_policy_alias(message):
            return
        if guild_id not in self.auto_responders or guild_id not in self.shortcuts:
            await self.sync_auto_responders(guild_id)
        content = str(message.content or "")
        if not content.strip():
            return
        if await self._dispatch_shortcut(message):
            return
        if shortcut := aigon_alias(content):
            if self._claim_message_dispatch(message):
                await self._execute_alias_command(message, *shortcut)
            return
        svc = activity.service(getattr(self, "bot", None))
        shortcut = activity.bare(content) if svc else None
        if shortcut and (shortcut[0] == "مهماتي" or svc.config(guild_id)["bare"]):
            if self._claim_message_dispatch(message):
                await self._execute_alias_command(message, *shortcut)
            return
        if content.strip().startswith(".") and not getattr(message, "webhook_id", None):
            custom = getattr(self.bot.get_cog("AITools"), "custom", None)
            if custom and await custom.dispatch(message, self._claim_message_dispatch):
                return
        responder = self._select_priority_responder(
            self._responder_candidates(message, content), message
        )
        if responder is not None:
            # A selected rule consumes the message even when its cooldown is
            # exhausted; never fall through to a lower-priority responder.
            await self._run_auto_responder(message, responder)
        elif svc and not shortcut and not self._is_message_dispatch_claimed(message):
            svc.message(message)

    def _responder_candidates(
        self, message: discord.Message, content: str
    ) -> list[dict[str, Any]]:
        candidates = []
        for responder in self.auto_responders.get(int(message.guild.id), []):
            if (
                responder.get("channel_id") is not None
                and str(responder["channel_id"]) != str(message.channel.id)
            ):
                continue
            if self._matches(responder, content):
                candidates.append(responder)
        return candidates

    async def _run_auto_responder(
        self, message: discord.Message, responder: dict[str, Any]
    ) -> bool:
        """Run a selected responder while keeping cooldown and audit behavior."""
        guild_id = int(message.guild.id)
        if not self._consume_bucket(message, responder):
            return True
        rendered = self.render_response(responder.get("response", ""), message)
        reaction = self._resolve_reaction(responder.get("reaction_emoji", ""))
        if not rendered.strip() and reaction is None:
            return True
        executed = False
        if rendered.strip():
            try:
                for part in split_discord_message(rendered):
                    await message.channel.send(
                        part,
                        allowed_mentions=discord.AllowedMentions(
                            users=True, roles=False, everyone=False
                        ),
                    )
                    executed = True
            except (discord.Forbidden, discord.HTTPException):
                LOGGER.warning(
                    "[AUTORESPONDER] تعذر إرسال أحد أجزاء الرد في السيرفر %s",
                    guild_id, exc_info=True,
                )
        if reaction is not None:
            try:
                await message.add_reaction(reaction)
                executed = True
            except (discord.Forbidden, discord.HTTPException):
                LOGGER.warning(
                    "[AUTORESPONDER] تعذر إضافة التفاعل %s في السيرفر %s",
                    responder.get("reaction_emoji", ""),
                    guild_id, exc_info=True,
                )
        if executed:
            responder["execution_count"] = await record_auto_responder_execution(
                guild_id, int(responder["id"])
            )
        return True

    def _is_message_dispatch_claimed(self, message: discord.Message) -> bool:
        message_id = getattr(message, "id", None)
        if message_id is None:
            return False
        key = int(message_id)
        timestamp = self._dispatch_message_claims.get(key)
        if timestamp is None:
            return False
        if time.monotonic() - timestamp > 120:
            self._dispatch_message_claims.pop(key, None)
            return False
        return True

    def _claim_message_dispatch(self, message: discord.Message) -> bool:
        """Atomically claim a message before any routed action awaits execution."""
        message_id = getattr(message, "id", None)
        if message_id is None:
            return True
        key = int(message_id)
        now = time.monotonic()
        existing = self._dispatch_message_claims.get(key)
        if existing is not None and now - existing <= 120:
            return False
        self._dispatch_message_claims[key] = now
        if len(self._dispatch_message_claims) > 2048:
            cutoff = now - 120
            for old_key, old_timestamp in list(self._dispatch_message_claims.items()):
                if old_timestamp < cutoff:
                    self._dispatch_message_claims.pop(old_key, None)
            while len(self._dispatch_message_claims) > 4096:
                self._dispatch_message_claims.pop(next(iter(self._dispatch_message_claims)))
        return True

    @runtime_diagnostics.timed_async("commands.assistant_route")
    async def dispatch_assistant_prompt(
        self, message: discord.Message, prompt: str
    ) -> bool:
        """Route explicit PRIME prompts through configured commands before AI planning.

        A matching route consumes the message even if it is denied or execution
        fails, avoiding a second attempt through Gemini after an uncertain result.
        """
        if message.guild is None or getattr(message.author, "bot", False):
            return False
        # Utilities may already be dispatching this same Discord message.
        if self._is_message_dispatch_claimed(message):
            return True
        content = str(prompt or "").strip()
        variant_pairs = _route_text_variant_pairs(content)
        if not variant_pairs:
            return False
        guild_id = int(message.guild.id)
        if guild_id not in self.auto_responders or guild_id not in self.shortcuts:
            await self.sync_auto_responders(guild_id)
        if guild_id not in self.command_aliases:
            await self._load_command_controls(guild_id)

        # 1) Policy aliases. Match the longest normalized key and apply the same
        # enabled/role/channel gates as direct dashboard-alias dispatch.
        aliases = self.command_aliases.get(guild_id, {})
        for variant, source_variant in variant_pairs:
            matches = [
                (key, value) for key, value in aliases.items()
                if key and (variant == key or variant.startswith(key + " "))
            ]
            if not matches:
                continue
            alias, (command_name, policy) = max(matches, key=lambda item: len(item[0]))
            if not self._claim_message_dispatch(message):
                return True
            permissions = getattr(message.author, "guild_permissions", None)
            is_admin = bool(permissions and getattr(permissions, "administrator", False))
            allowed_channels = {str(item) for item in policy.get("allowed_channels", [])}
            allowed_roles = {str(item) for item in policy.get("allowed_roles", [])}
            member_roles = {
                str(role.id) for role in getattr(message.author, "roles", [])
            }
            if not policy.get("enabled", True):
                await self._send_alias_denial(
                    message, "⚠️ هذا الأمر معطل حالياً من إعدادات السيرفر."
                )
                return True
            if allowed_channels and str(message.channel.id) not in allowed_channels and not is_admin:
                await self._send_alias_denial(
                    message,
                    "⚠️ هذا الأمر مخصص للعمل في قنوات محددة فقط. "
                    "غير مسموح بهذا الاختصار في هذه القناة.",
                )
                return True
            if allowed_roles and not is_admin and not member_roles.intersection(allowed_roles):
                await self._send_alias_denial(
                    message, "⛔ ليس لديك الرتبة المسموح لها باستخدام هذا الأمر."
                )
                return True
            arguments = _route_arguments_after_prefix(source_variant, alias)
            succeeded = await self._execute_alias_command(message, command_name, arguments)
            return True

        # 2) Saved dashboard shortcuts. Longest trigger wins; preserve arguments.
        shortcuts = [
            item for item in self.shortcuts.get(guild_id, [])
            if item.get("enabled", True)
        ]
        for variant, source_variant in variant_pairs:
            for shortcut in sorted(
                shortcuts,
                key=lambda item: len(_normalize_route_text(item.get("trigger", ""))),
                reverse=True,
            ):
                trigger = _normalize_route_text(shortcut.get("trigger", ""))
                if not trigger or not (
                    variant == trigger or variant.startswith(trigger + " ")
                ):
                    continue
                target_type = shortcut.get("target_type")
                if target_type not in {"command", "help", "announcement"}:
                    continue
                arguments = _route_arguments_after_prefix(source_variant, trigger)
                if target_type in {"help", "announcement"} and arguments:
                    continue
                if not self._claim_message_dispatch(message):
                    return True
                if target_type == "announcement":
                    embed = discord.Embed(
                        description=self.render_response(
                            shortcut.get("announcement", ""), message
                        ),
                        color=0x5865F2,
                    )
                    await message.channel.send(embed=embed)
                    return True
                if target_type == "help":
                    await self._send_command_help(message, shortcut.get("target", ""))
                    return True
                command_name = str(shortcut.get("target", "")).strip().lstrip("!/")
                succeeded = await self._execute_alias_command(
                    message, command_name, arguments
                )
                return True

        # 3) If the raw message matches a responder, let Utilities.on_message
        # execute it. That listener owns cooldowns and the audit counter.
        raw_responder = self._select_priority_responder(
            self._responder_candidates(message, str(message.content or "")),
            message,
        )
        if raw_responder is not None:
            return True

        # 4) Resolve loaded command names, Prefix aliases, and localized labels
        # (for example "قفل المحادثة") locally before asking the model to infer
        # an action. The existing command callback and policy pipeline remain in use.
        command_targets: dict[str, set[str]] = {}
        candidates = []
        tree = getattr(self.bot, "tree", None)
        walker = getattr(tree, "walk_commands", None)
        if callable(walker):
            try:
                candidates.extend(walker())
            except (AttributeError, TypeError):
                LOGGER.debug("[COMMAND_ROUTE] Could not enumerate Slash commands.", exc_info=True)
        candidates.extend(getattr(self.bot, "commands", []) or [])
        for command in candidates:
            if getattr(command, "hidden", False):
                continue
            target = str(
                getattr(command, "qualified_name", "")
                or getattr(command, "name", "")
            ).strip()
            if not target:
                continue
            command_name = str(getattr(command, "name", "")).strip().casefold()
            triggers = {
                target,
                str(getattr(command, "name", "")).strip(),
                *(
                    str(alias).strip()
                    for alias in (getattr(command, "aliases", []) or [])
                ),
            }
            localized = COMMAND_HELP_LABELS.get(command_name)
            if localized:
                triggers.add(localized)
            for trigger in triggers:
                key = _normalize_route_text(trigger)
                if key:
                    command_targets.setdefault(key, set()).add(target)

        for variant, source_variant in variant_pairs:
            matching_targets = [
                (key, targets)
                for key, targets in command_targets.items()
                if variant == key or variant.startswith(key + " ")
            ]
            if not matching_targets:
                continue
            alias, targets = max(matching_targets, key=lambda item: len(item[0]))
            # A conflicting name must never select an arbitrary administrative command.
            if len(targets) != 1:
                LOGGER.warning(
                    "[COMMAND_ROUTE] Ignored ambiguous direct command trigger: %s",
                    alias,
                )
                # Do not let the AI planner guess which administrative action
                # the user meant after local resolution found a collision.
                await message.channel.send(
                    "⚠️ اسم الأمر غير محدد؛ استخدم الاسم الكامل أو اختصاراً فريداً.",
                    delete_after=7,
                )
                return True
            command_name = next(iter(targets))
            if not self._claim_message_dispatch(message):
                return True
            arguments = _route_arguments_after_prefix(source_variant, alias)
            succeeded = await self._execute_alias_command(
                message, command_name, arguments
            )
            return True

        # 5) Otherwise route a responder matched by the de-quoted prompt.
        for variant, _source_variant in variant_pairs:
            responder = self._select_priority_responder(
                self._responder_candidates(message, variant), message
            )
            if responder is not None:
                return await self._run_auto_responder(message, responder)
        return False

    async def _dispatch_policy_alias(self, message: discord.Message) -> bool:
        """Execute a dashboard alias from the O(1) in-memory policy index."""
        if message.guild is None or getattr(message.author, "bot", False):
            return False
        content = str(message.content or "").strip()
        if not content or not getattr(message.channel, "send", None):
            return False
        token = _normalize_route_text(content)
        if not token:
            return False
        guild_id = int(message.guild.id)
        if guild_id not in self.command_aliases:
            await self._load_command_controls(guild_id)
        index = self.command_aliases.get(guild_id, {})
        matched = _match_leading_key(token, index)
        if matched is None:
            return False
        alias_key, _ = matched
        binding = index[alias_key]
        # Claim before the first execution await so the assistant listener cannot
        # run this same message through a natural-language route concurrently.
        if not self._claim_message_dispatch(message):
            return True
        command_name, policy = binding
        if not policy.get("enabled", True):
            await self._send_alias_denial(
                message,
                "⚠️ هذا الأمر معطل حالياً من إعدادات السيرفر.",
            )
            return True

        permissions = getattr(message.author, "guild_permissions", None)
        is_admin = bool(permissions and getattr(permissions, "administrator", False))
        allowed_channels = {str(item) for item in policy.get("allowed_channels", [])}
        if allowed_channels and str(message.channel.id) not in allowed_channels and not is_admin:
            await self._send_alias_denial(
                message,
                "⚠️ هذا الأمر مخصص للعمل في قنوات محددة فقط. "
                "غير مسموح بهذا الاختصار في هذه القناة.",
            )
            return True
        allowed_roles = {str(item) for item in policy.get("allowed_roles", [])}
        member_roles = {
            str(role.id) for role in getattr(message.author, "roles", [])
        }
        if allowed_roles and not is_admin and not member_roles.intersection(allowed_roles):
            await self._send_alias_denial(
                message,
                "⛔ ليس لديك الرتبة المسموح لها باستخدام هذا الأمر.",
            )
            return True

        arguments = _route_arguments_after_prefix(content, alias_key)
        succeeded = await self._execute_alias_command(
            message,
            command_name,
            arguments,
        )
        return True

    @staticmethod
    async def _send_alias_denial(message: discord.Message, content: str) -> None:
        try:
            await message.channel.send(content, delete_after=7)
        except (discord.Forbidden, discord.HTTPException):
            LOGGER.debug("[COMMAND_ALIAS] تعذر إرسال الرفض", exc_info=True)

    async def _execute_alias_command(
        self,
        message: discord.Message,
        command_name: str,
        arguments: str,
        *,
        resolved_member=None,
        purge_before=None,
        resolved_role=None,
    ) -> bool:
        """Resolve and invoke a registered Slash command from message text."""
        # Keep the complete qualified name.  Reducing ``/chat lock`` to
        # ``lock`` can resolve a different top-level command (or its synonym)
        # and bypass the grouped Slash command the dashboard configured.
        requested = str(command_name).strip().lstrip("!/").casefold()
        command = self._registered_command(requested)
        if command is None:
            await self._send_alias_error(
                message, requested, "الأمر المطلوب غير موجود حالياً أو لم تتم مزامنته."
            )
            return False
        svc = activity.service(getattr(self, "bot", None))
        if svc and svc.config(message.guild.id).get("command_channel"):
            if not await activity.message_gate(getattr(self, "bot", None), message, command, preview=True,
                                               management=command_management_tier(command) is not None):
                return False
        if not hasattr(command, "_check_can_run"):
            return await self._execute_prefix_alias(message, command, arguments, requested)

        values, error = await self._parse_alias_arguments(
            message, command, arguments, requested
        )
        if error:
            await self._send_alias_error(message, requested, error, command=command)
            return False

        if resolved_member is not None:
            # Local P1 may supply a freshly fetched member. Do not replace a
            # different target or let a stale cached Member reach the callback.
            if getattr(values.get("member"), "id", None) != resolved_member.id:
                await self._send_alias_error(message, requested, "تعذر التحقق من هوية العضو.", command=command)
                return False
            values["member"] = resolved_member

        if resolved_role is not None:
            if getattr(values.get("role"), "id", None) != resolved_role.id:
                await self._send_alias_error(message, requested, "تعذر التحقق من هوية الرتبة.", command=command)
                return False
            values["role"] = resolved_role
        if not can_use(command, message.guild, message.author):
            await self._send_alias_denial(message, "هذا الأمر للمسؤولين فقط.")
            return False
        interaction = ShortcutInteraction(message, command)
        if requested == "clear" and purge_before is not None:
            interaction._prime_purge_before = discord.Object(id=int(purge_before))
        for name, value in values.items():
            setattr(interaction.namespace, name, value)
        try:
            if not await self.app_command_interceptor(interaction):
                return False
            if not await command._check_can_run(interaction):
                raise app_commands.CheckFailure()
            if command_opens_modal(command):
                await self._send_alias_error(
                    message, requested, f"استخدم `/{command.qualified_name}` لفتح النموذج.",
                    command=command,
                )
                return False
            callback = getattr(command, "callback", None)
            if callback is None:
                raise RuntimeError(f"Slash command /{requested} has no callback")
            binding = getattr(command, "binding", None)
            if binding is not None:
                await callback(binding, interaction, **values)
            else:
                await callback(interaction, **values)
            # The callback owns its user-facing response. Do not send a
            # second failure or success receipt after it has already replied.
            if interaction.command_outcome is not None:
                return interaction.command_outcome == CommandOutcome.SUCCESS
            return not interaction.response_error
        except discord.Forbidden:
            LOGGER.exception("[COMMAND_ALIAS] Discord رفض تنفيذ /%s", requested)
            await self._send_alias_error(
                message,
                requested,
                "❌ رفض Discord العملية؛ تحقق من صلاحيات البوت ورتبته.",
                command=command,
            )
        except discord.HTTPException:
            LOGGER.exception("[COMMAND_ALIAS] طلب Discord فشل أثناء تنفيذ /%s", requested)
            await self._send_alias_error(
                message,
                requested,
                "❌ تعذر إكمال العملية بسبب خطأ من Discord.",
                command=command,
            )
        except app_commands.CheckFailure:
            LOGGER.exception("[COMMAND_ALIAS] فشل فحص الأمر /%s", requested)
            await self._send_alias_error(
                message, requested, "❌ لا تملك صلاحية تنفيذ هذا الأمر.", command=command
            )
        except Exception:
            LOGGER.exception("[COMMAND_ALIAS] خطأ غير متوقع أثناء تنفيذ /%s", requested)
            await self._send_alias_error(
                message,
                requested,
                "⚠️ تعذر تنفيذ الاختصار. تم تسجيل الخطأ للمراجعة.",
                command=command,
            )
        return False

    async def _execute_prefix_alias(self, message, command, arguments, requested):
        """Use the normal Context/check pipeline for legacy prefix commands."""
        get_context = getattr(self.bot, "get_context", None)
        if get_context is None:
            return await self._dispatch_command_shortcut(
                message, f"/{getattr(command, 'qualified_name', requested)}"
            )
        parameters = []
        for name, parameter in (getattr(command, "clean_params", {}) or {}).items():
            annotation = getattr(parameter, "annotation", str)
            annotation_name = str(getattr(annotation, "__name__", annotation)).casefold()
            kind = {
                "int": 4,
                "integer": 4,
                "float": 10,
                "bool": 5,
                "member": 6,
                "user": 6,
                "role": 8,
                "textchannel": 7,
                "voicechannel": 7,
                "categorychannel": 7,
            }.get(annotation_name, 3)
            parameters.append(
                SimpleNamespace(
                    name=name,
                    type=kind,
                    required=parameter.default is inspect.Parameter.empty,
                )
            )
        values, error = await self._parse_alias_arguments(
            message, SimpleNamespace(parameters=parameters), arguments, requested
        )
        if error:
            await self._send_alias_error(message, requested, error)
            return False
        ctx = await get_context(message)
        ctx.command = command
        try:
            # Context.invoke does not run the bot's global checks. Apply PRIME's
            # guild policy/management interceptor explicitly before the prefix
            # callback so dashboard/assistant shortcuts cannot bypass it.
            if not await self.command_interceptor(ctx):
                raise commands.CheckFailure()
            can_run = getattr(command, "can_run", None)
            if can_run is not None and not await can_run(ctx):
                raise commands.CheckFailure()
            await ctx.invoke(command, **values)
            return True
        except discord.Forbidden:
            LOGGER.exception("[COMMAND_ALIAS] Discord رفض تنفيذ prefix %s", requested)
            await self._send_alias_error(
                message, requested, "❌ رفض Discord العملية؛ تحقق من صلاحيات البوت."
            )
        except discord.HTTPException:
            LOGGER.exception("[COMMAND_ALIAS] طلب Discord فشل أثناء prefix %s", requested)
            await self._send_alias_error(
                message, requested, "❌ تعذر إكمال العملية بسبب خطأ من Discord."
            )
        except activity.Handled:
            return True
        except commands.CheckFailure:
            LOGGER.exception("[COMMAND_ALIAS] فشل فحص prefix %s", requested)
            await self._send_alias_error(message, requested, "❌ لا تملك صلاحية تنفيذ هذا الأمر.")
        except Exception:
            LOGGER.exception("[COMMAND_ALIAS] خطأ غير متوقع أثناء prefix %s", requested)
            await self._send_alias_error(
                message, requested, "⚠️ تعذر تنفيذ الاختصار. تم تسجيل الخطأ للمراجعة."
            )
        return False

    def _registered_command(self, requested: str):
        """Resolve exact callable leaves first; never guess between two actions."""
        normalized = str(requested or "").strip().lstrip("!/").casefold()
        normalized = MOVED_SLASH_PATHS.get(normalized, normalized)
        synonyms = {"purge": "clear", "mute": "timeout", "unmute": "untimeout",
                    "lock": "lockdown", "unlock": "lockdown", "قفل": "lockdown",
                    "voice_mute": "vmute", "voice_unmute": "vunmute",
                    "voice_move": "vmove", "voice_disconnect": "vkick"}
        tree = getattr(self.bot, "tree", None)
        getter = getattr(tree, "get_command", None)
        walker = getattr(tree, "walk_commands", None)
        candidates = list(walker()) if walker else []
        def leaf(command):
            return command is not None and not isinstance(command, app_commands.Group) and not (hasattr(command, "commands") and not callable(getattr(command, "callback", None)))
        candidates = [command for command in candidates if leaf(command)]
        prefixes = list(getattr(self.bot, "commands", []) or [])
        def resolve(name):
            exact = [command for command in candidates
                     if str(getattr(command, "qualified_name", "")).casefold() == name]
            if len(exact) == 1:
                return exact[0]
            direct = getter(name) if getter else None
            if leaf(direct):
                return direct
            matches = [command for command in candidates
                       if str(getattr(command, "name", "")).casefold() == name]
            if matches:
                return matches[0] if len(matches) == 1 else None
            matches = [command for command in prefixes if leaf(command) and name in {
                str(getattr(command, "name", "")).casefold(),
                str(getattr(command, "qualified_name", "")).casefold(),
                *(str(alias).casefold() for alias in getattr(command, "aliases", ()) or ()),
            }]
            return matches[0] if len(matches) == 1 else None
        found = resolve(normalized)
        if found is not None:
            return found
        # An ambiguous real leaf must not fall through to a different action.
        if any(str(getattr(command, "name", "")).casefold() == normalized for command in candidates):
            return None
        fallback = synonyms.get(normalized)
        return resolve(fallback) if fallback else None

    @staticmethod
    def _parameter_kind(parameter) -> str:
        value = getattr(getattr(parameter, "type", None), "value", getattr(parameter, "type", None))
        return {
            3: "string",
            4: "integer",
            5: "boolean",
            6: "member",
            7: "channel",
            8: "role",
            10: "number",
        }.get(value, "string")

    async def _parse_alias_arguments(self, message, command, arguments, requested):
        try:
            tokens = shlex.split(str(arguments or ""))
        except ValueError:
            return {}, "⚠️ تعذر قراءة الوسائط؛ استخدم علامات اقتباس متوازنة."
        values, index = {}, 0
        parameters = list(getattr(command, "parameters", []) or [])
        for position, parameter in enumerate(parameters):
            name = str(getattr(parameter, "name", "") or "").strip()
            if not name:
                continue
            required = bool(getattr(parameter, "required", False))
            kind = self._parameter_kind(parameter)
            remaining = tokens[index:]
            if kind == "member" and position == 0:
                reference = getattr(message, "reference", None)
                replied = getattr(getattr(reference, "resolved", None), "author", None)
                if replied is not None and (not remaining or (self._resolve_alias_member(message, remaining[0]) is None and not re.match(r"^(?:<@|\d+$)", remaining[0]))):
                    # A reply can supply the first target without consuming a duration or reason.
                    if getattr(replied, "guild", None) == message.guild:
                        values[name] = replied
                        continue
            if kind == "string":
                if name in {"members", "users", "targets"} and remaining:
                    count = 0
                    while count < len(remaining) and re.fullmatch(r"(?:<@!?\d+>|\d+)[,،]?", remaining[count]):
                        count += 1
                    if count:
                        values[name] = " ".join(remaining[:count])
                        index += count
                        continue
                value = " ".join(remaining).strip() if position == len(parameters) - 1 else (remaining[0] if remaining else "")
                if value:
                    values[name], index = value, (len(tokens) if position == len(parameters) - 1 else index + 1)
                elif required:
                    return {}, self._alias_usage(command, requested)
                continue
            if not remaining:
                if required and kind == "boolean" and name.casefold() == "lock":
                    values[name] = requested not in {"unlock"}
                elif required:
                    return {}, self._alias_usage(command, requested)
                continue
            token = remaining[0]
            if kind == "boolean":
                parsed = self._parse_boolean(token)
                if parsed is None:
                    if required:
                        return {}, f"⚠️ قيمة `{name}` يجب أن تكون نعم/لا أو true/false."
                    continue
                values[name], index = parsed, index + 1
                continue
            if kind in {"integer", "number"}:
                parsed = self._parse_numeric(token, name, kind)
                if parsed is None:
                    if required:
                        return {}, f"⚠️ قيمة `{name}` يجب أن تكون رقماً صالحاً."
                    continue
                values[name], index = parsed, index + 1
                continue
            resolver = {
                "member": self._resolve_alias_member,
                "role": self._resolve_alias_role,
                "channel": self._resolve_alias_channel,
            }.get(kind)
            entity = resolver(message, token) if resolver else None
            if entity is None:
                if required:
                    label = COMMAND_PARAMETER_LABELS.get(name, name)
                    return {}, f"⚠️ لم أجد {label}: `{token}`."
                continue
            values[name], index = entity, index + 1
        if index < len(tokens):
            return {}, self._alias_usage(command, requested)
        for parameter in parameters:
            name = getattr(parameter, "name", "")
            if name not in values:
                continue
            value = values[name]
            kind = self._parameter_kind(parameter)
            minimum = getattr(parameter, "min_value", None)
            maximum = getattr(parameter, "max_value", None)
            measured = len(value) if kind == "string" else value if kind in {"integer", "number"} else None
            if measured is not None and ((minimum is not None and measured < minimum) or (maximum is not None and measured > maximum)):
                return {}, f"⚠️ قيمة `{name}` خارج النطاق المسموح."
            choices = getattr(parameter, "choices", None) or []
            if choices and value not in [choice.value for choice in choices]:
                return {}, f"⚠️ قيمة `{name}` ليست ضمن الخيارات المسموحة."
            channel_types = getattr(parameter, "channel_types", None) or []
            if kind == "channel" and channel_types and getattr(value, "type", None) not in channel_types:
                return {}, f"⚠️ نوع القناة غير مناسب لـ `{name}`."
        return values, None

    @staticmethod
    def _parse_boolean(value):
        value = str(value).strip().casefold()
        if value in {"true", "1", "yes", "y", "on", "نعم", "صح", "قفل"}:
            return True
        if value in {"false", "0", "no", "n", "off", "لا", "خطأ", "فتح"}:
            return False
        return None

    @staticmethod
    def _parse_numeric(value, name, kind):
        match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)(s|sec|m|min|h|d)?", str(value).strip().casefold())
        if not match:
            return None
        raw, unit = match.groups()
        if not unit and kind == "integer" and "." not in raw:
            return int(raw)
        number = float(raw)
        if not math.isfinite(number):
            return None
        if unit:
            multiplier = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "d": 86400}[unit]
            if name.casefold() in {"minutes", "minute", "duration"}:
                number = number * multiplier / 60
            elif name.casefold() in {"seconds", "second", "slowmode"}:
                number *= multiplier
            else:
                return None
        if kind == "integer":
            return int(number) if number.is_integer() else None
        return number

    @staticmethod
    def _entity_id(value, pattern):
        match = re.fullmatch(pattern, str(value).strip())
        if match:
            return int(match.group(1))
        return int(value) if str(value).isdigit() else None

    @staticmethod
    def _resolve_alias_member(message, value):
        guild = message.guild
        member_id = Utilities._entity_id(value, r"<@!?(\d+)>")
        getter = getattr(guild, "get_member", None)
        if member_id is not None and getter:
            member = getter(member_id)
            if member is not None:
                return member
        query = str(value).casefold()
        for member in getattr(message, "mentions", []) or []:
            if query in {str(getattr(member, "mention", "")).casefold(), str(getattr(member, "id", "")).casefold()}:
                return member
        matches = [
            member for member in getattr(guild, "members", []) or []
            if query in {
                str(getattr(member, "name", "")).casefold(),
                str(getattr(member, "display_name", "")).casefold(),
                str(getattr(member, "global_name", "")).casefold(),
            }
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _resolve_alias_role(message, value):
        guild = message.guild
        role_id = Utilities._entity_id(value, r"<@&(\d+)>")
        getter = getattr(guild, "get_role", None)
        if role_id is not None and getter:
            role = getter(role_id)
            if role is not None:
                return role
        query = str(value).lstrip("#").casefold()
        return next(
            (role for role in getattr(guild, "roles", []) or [] if str(getattr(role, "name", "")).casefold() == query),
            None,
        )

    @staticmethod
    def _resolve_alias_channel(message, value):
        guild = message.guild
        channel_id = Utilities._entity_id(value, r"<#(\d+)>")
        getter = getattr(guild, "get_channel", None)
        if channel_id is not None and getter:
            channel = getter(channel_id)
            if channel is not None:
                return channel
        query = str(value).lstrip("#").casefold()
        return next(
            (channel for channel in getattr(guild, "channels", []) or [] if str(getattr(channel, "name", "")).casefold() == query),
            None,
        )

    @staticmethod
    def _alias_usage(command, requested):
        syntax = Utilities._command_argument_text(command)
        return f"⚠️ الاستخدام: `{requested}{(' ' + syntax) if syntax else ''}`"

    async def _send_alias_error(self, message, command_name, detail, *, command=None):
        embed = discord.Embed(
            title="تعذر تنفيذ الاختصار",
            description=detail,
            color=0xEF4444,
            timestamp=discord.utils.utcnow(),
        )
        syntax = self._command_argument_text(command) if command is not None else ""
        if syntax:
            embed.add_field(name="الصيغة", value=f"`{command_name} {syntax}`", inline=False)
        try:
            await message.channel.send(detail, embed=embed, delete_after=7)
        except (discord.Forbidden, discord.HTTPException):
            LOGGER.exception("[COMMAND_ALIAS] تعذر إرسال خطأ الاختصار")

    async def _send_alias_confirmation(
        self,
        message: discord.Message,
        alias: str,
        command_name: str,
        *,
        details: str = "بدون وسائط إضافية",
    ) -> None:
        embed = discord.Embed(
            title=f"✅ تم تنفيذ الأمر {command_name} بنجاح",
            description=(
                f"الاختصار المستخدم: **{alias}**. الأمر المنفّذ: "
                f"**{command_name}**، بواسطة {message.author.mention}."
            ),
            color=0x10B981,
            timestamp=discord.utils.utcnow(),
        )
        embed.add_field(name="تفاصيل العملية", value=f"`{details[:1000]}`", inline=False)
        embed.add_field(
            name="المسؤول عن التنفيذ",
            value=f"{message.author.mention} (`{message.author.id}`)",
            inline=False,
        )
        try:
            await message.channel.send(embed=embed, reference=message)
        except (discord.Forbidden, discord.HTTPException):
            LOGGER.warning("[COMMAND_ALIAS] تعذر إرسال تأكيد التنفيذ", exc_info=True)

    @staticmethod
    def _matches(responder: dict[str, Any], content: str) -> bool:
        trigger = str(responder.get("trigger", ""))
        match_type = responder.get("match_type")
        if match_type == "exact":
            return _normalize_route_text(content) == _normalize_route_text(trigger)
        if match_type == "contains":
            return _normalize_route_text(trigger) in _normalize_route_text(content)
        if match_type == "regex":
            compiled = responder.get("_compiled")
            if compiled is None:
                return False
            try:
                # Regex is configured from the dashboard and is inspected for
                # every incoming message. A short timeout prevents one pattern
                # from blocking the asyncio loop for the entire bot/dashboard.
                return bool(compiled.search(str(content or "")[:2000], timeout=0.005))
            except TimeoutError:
                LOGGER.warning(
                    "[AUTORESPONDER] Regex exceeded 5ms and was skipped (rule_id=%s).",
                    responder.get("id", "unknown"),
                )
                return False
            except safe_regex.error:
                LOGGER.warning(
                    "[AUTORESPONDER] Regex evaluation failed (rule_id=%s).",
                    responder.get("id", "unknown"),
                )
                return False
        return False

    @staticmethod
    def find_responder_shortcut_conflicts(
        responder: dict[str, Any],
        shortcuts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Return active shortcut triggers that consume messages matching this rule."""
        probe = dict(responder)
        if probe.get("match_type") == "regex" and probe.get("_compiled") is None:
            try:
                probe["_compiled"] = safe_regex.compile(
                    str(probe.get("trigger", "")), safe_regex.IGNORECASE
                )
            except safe_regex.error:
                return []
        conflicts = []
        for shortcut in shortcuts:
            if not shortcut.get("enabled", True):
                continue
            shortcut_trigger = str(shortcut.get("trigger", "")).strip()
            if shortcut_trigger and Utilities._matches(probe, shortcut_trigger):
                conflicts.append({
                    "id": shortcut.get("id"),
                    "trigger": shortcut_trigger,
                    "target_type": shortcut.get("target_type", "command"),
                    "target": shortcut.get("target", ""),
                })
        return conflicts

    async def p1_command_conflict(self, guild_id: int, name: str) -> bool:

        trigger = _normalize_route_text(name)
        if not trigger or self._text_command_for_trigger(trigger) or self.bot.get_command(name[1:]):
            return True
        await self._load_command_controls(guild_id, refresh=True)
        if _match_leading_key(trigger, self.command_aliases.get(guild_id, {})):
            return True
        if await self.find_shortcut_responder_conflicts(guild_id, name):
            return True
        if any(_normalize_route_text(row.get("trigger", "")) == trigger
               for row in self.shortcuts.get(guild_id, [])):
            return True
        settings = await get_guild_settings(guild_id)
        prefix = str(settings.get("settings", {}).get("prefix") or "!").strip()
        if prefix == ".":
            for meta in MASTER_COMMANDS_REGISTRY.values():
                if any(_normalize_route_text(a) == trigger for a in meta.get("default_aliases", ())):
                    return True
        return False

    async def find_shortcut_responder_conflicts(
        self, guild_id: int, trigger: str
    ) -> list[dict[str, Any]]:
        """Return active responder rules that would match a new shortcut trigger."""
        await self.sync_auto_responders(guild_id)
        return [
            {
                "id": responder.get("id"),
                "trigger": responder.get("trigger", ""),
                "match_type": responder.get("match_type", "exact"),
            }
            for responder in self.auto_responders.get(int(guild_id), [])
            if self._matches(responder, str(trigger or ""))
        ]

    @staticmethod
    def _target_matches(responder: dict[str, Any], message: discord.Message) -> bool:
        target_type = responder.get("target_type", "everyone")
        target_id = int(responder.get("target_id") or 0)
        if target_type == "everyone":
            return True
        if target_type == "user":
            return int(message.author.id) == target_id
        if target_type == "role":
            return any(int(role.id) == target_id for role in message.author.roles)
        return False

    @staticmethod
    def _select_priority_responder(
        candidates: list[dict[str, Any]],
        message: discord.Message,
    ) -> dict[str, Any] | None:
        """Choose exactly one matching rule using member > role > everyone."""
        if not candidates:
            return None
        author_id = int(message.author.id)
        user_rules = [
            item for item in candidates
            if item.get("target_type", "everyone") == "user"
            and int(item.get("target_id") or 0) == author_id
        ]
        if user_rules:
            return user_rules[0]

        member_roles = {
            int(role.id): getattr(role, "position", 0)
            for role in getattr(message.author, "roles", [])
        }
        role_rules = [
            item for item in candidates
            if item.get("target_type", "everyone") == "role"
            and int(item.get("target_id") or 0) in member_roles
        ]
        if role_rules:
            return max(
                role_rules,
                key=lambda item: (
                    member_roles[int(item.get("target_id") or 0)],
                    -int(item.get("id") or 0),
                ),
            )

        return next(
            (item for item in candidates if item.get("target_type", "everyone") == "everyone"),
            None,
        )

    @staticmethod
    def _parse_reaction(value: Any):
        raw = str(value or "").strip()
        if not raw:
            return None
        custom = re.fullmatch(r"<(a?):([A-Za-z0-9_~]+):(\d+)>", raw)
        if custom:
            return discord.PartialEmoji(
                name=custom.group(2),
                id=int(custom.group(3)),
                animated=bool(custom.group(1)),
            )
        if raw.startswith("<") and raw.endswith(">"):
            return None
        return raw

    def _resolve_reaction(self, value: Any):
        parsed = self._parse_reaction(value)
        if isinstance(parsed, discord.PartialEmoji) and parsed.id:
            return self.bot.get_emoji(parsed.id) or parsed
        return parsed

    def _consume_bucket(
        self,
        message: discord.Message,
        responder: dict[str, Any],
    ) -> bool:
        trigger_id = int(responder.get("id") or hash(responder.get("trigger", "")))
        key = (int(message.guild.id), trigger_id, int(message.author.id))
        now = time.monotonic()
        capacity = max(1, int(responder.get("bucket_capacity", 1)))
        refill = max(0.0, float(responder.get("cooldown_seconds", 5.0)))

        # A configured zero explicitly disables rate limiting. Drop any older
        # bucket too, so changing the rule back to a positive cooldown cannot
        # revive stale state from before the zero-cooldown period.
        if refill == 0:
            self._cooldowns.pop(key, None)
            return True

        bucket = self._cooldowns.get(key)
        if bucket is None:
            bucket = TokenBucket(float(capacity), now)
        else:
            bucket.tokens = min(
                float(capacity),
                bucket.tokens + ((now - bucket.updated_at) / refill),
            )
        bucket.updated_at = now
        if bucket.tokens < 1:
            self._cooldowns[key] = bucket
            return False
        bucket.tokens -= 1
        self._cooldowns[key] = bucket
        if len(self._cooldowns) > 20000:
            self._prune_buckets()
        return True

    def _prune_buckets(self, guild_id: int | None = None) -> None:
        now = time.monotonic()
        for key, bucket in list(self._cooldowns.items()):
            if guild_id is not None and key[0] != int(guild_id):
                continue
            if now - bucket.updated_at > 3600:
                self._cooldowns.pop(key, None)
        if len(self._cooldowns) > 20000:
            oldest = sorted(
                self._cooldowns.items(), key=lambda item: item[1].updated_at
            )[:5000]
            for key, _ in oldest:
                self._cooldowns.pop(key, None)

    @staticmethod
    def render_response(template: str, message: discord.Message) -> str:
        guild = message.guild
        channel = message.channel
        values = {
            "user": getattr(message.author, "mention", f"<@{message.author.id}>"),
            "channel": getattr(channel, "mention", f"#{getattr(channel, 'name', 'channel')}"),
            "server": getattr(guild, "name", "السيرفر"),
            "members": f"{getattr(guild, 'member_count', 0):,}",
        }
        rendered = str(template or "")
        for key, value in values.items():
            rendered = rendered.replace("{" + key + "}", str(value))

        def choose(match: re.Match) -> str:
            options = [item.strip() for item in match.group(1).split("|") if item.strip()]
            return random.choice(options) if options else ""

        return re.sub(r"\{random:([^{}|]+(?:\|[^{}|]+)+)\}", choose, rendered)

    async def _dispatch_shortcut(self, message: discord.Message) -> bool:
        trigger = _normalize_route_text(message.content)
        candidates = sorted(
            self.shortcuts.get(int(message.guild.id), []),
            key=lambda item: len(_normalize_route_text(item.get("trigger", ""))),
            reverse=True,
        )
        for shortcut in candidates:
            if not shortcut.get("enabled", True):
                continue
            key = _normalize_route_text(shortcut.get("trigger", ""))
            if not key or not (
                trigger == key or (
                    shortcut.get("target_type") == "command"
                    and trigger.startswith(key + " ")
                )
            ):
                continue
            if not self._claim_message_dispatch(message):
                return True
            if shortcut["target_type"] == "announcement":
                embed = discord.Embed(
                    description=self.render_response(shortcut["announcement"], message),
                    color=0x5865F2,
                )
                await message.channel.send(embed=embed)
                return True
            if shortcut["target_type"] == "help":
                await self._send_command_help(message, shortcut["target"])
                return True
            arguments = _route_arguments_after_prefix(str(message.content or "").strip(), key)
            await self._execute_alias_command(message, shortcut["target"], arguments)
            # A matched shortcut consumes the message even if its target reports
            # an error; do not route the same trigger into an auto-response or AI.
            return True
        if await self._dispatch_factory_alias(message):
            return True
        command = self._text_command_for_trigger(trigger)
        if command is None:
            return False
        if not self._claim_message_dispatch(message):
            return True
        target = f"/{command.qualified_name}"
        required = [
            parameter
            for parameter in getattr(command, "parameters", []) or []
            if getattr(parameter, "required", False)
        ]
        if required:
            await self._send_command_help(message, target)
            return True
        return await self._dispatch_command_shortcut(message, target)

    async def _dispatch_factory_alias(self, message):
        """Built-in aliases work with the configured prefix, not ordinary chat.

        Saved aliases and native prefix commands retain their existing priority.
        Never advertise or execute an alias whose target is not loaded.
        """
        content = str(message.content or "").strip()
        if not content:
            return False
        settings = await get_guild_settings(message.guild.id)
        prefix = str(settings.get("settings", {}).get("prefix") or "!").strip()
        if not prefix or not content.startswith(prefix):
            return False
        source = content[len(prefix):].strip()
        normalized = _normalize_route_text(source)
        if not normalized:
            return False
        routes = {}
        conflicts = set()
        for key, metadata in MASTER_COMMANDS_REGISTRY.items():
            command = self._registered_command(key)
            if command is None or not callable(getattr(command, "callback", None)):
                continue
            target = str(getattr(command, "qualified_name", "") or key)
            # Do not invent a fallback for disabled or missing native features.
            for alias in metadata.get("default_aliases", ()):
                normalized_alias = _normalize_route_text(alias)
                if not normalized_alias:
                    continue
                if normalized_alias in routes and routes[normalized_alias] != target:
                    conflicts.add(normalized_alias)
                else:
                    routes[normalized_alias] = target
        for alias in conflicts:
            routes.pop(alias, None)
        match = _match_leading_key(normalized, routes)
        if match is None:
            return False
        key, _ = match
        if not self._claim_message_dispatch(message):
            return True
        await self._execute_alias_command(message, routes[key], _route_arguments_after_prefix(source, key))
        return True

    def _text_command_for_trigger(self, trigger: str):
        """Resolve a bare chat keyword to a loaded Slash/Prefix command."""
        candidates = []
        tree = getattr(self.bot, "tree", None)
        if tree and hasattr(tree, "walk_commands"):
            candidates.extend(tree.walk_commands())
        candidates.extend(getattr(self.bot, "commands", []) or [])
        arabic_labels = {
            label.casefold(): name
            for name, label in COMMAND_HELP_LABELS.items()
        }
        for command in candidates:
            if getattr(command, "hidden", False):
                continue
            names = {
                str(getattr(command, "name", "")).casefold(),
                str(getattr(command, "qualified_name", "")).casefold(),
            }
            names.update(
                str(alias).strip().casefold()
                for alias in getattr(command, "aliases", []) or []
            )
            command_name = str(getattr(command, "name", "")).casefold()
            if arabic_labels.get(trigger) == command_name:
                return command
            if trigger in names:
                return command
        return None
        return False

    def _command_for_target(self, target: str):
        command_target = str(target).strip().lstrip("!/").lower()
        command_name = command_target.split()[0] if command_target else ""
        if not command_name:
            return None
        slash_command = self._registered_command(command_target)
        if slash_command is None and command_target != command_name:
            slash_command = self._registered_command(command_name)
        prefix_command = self.bot.get_command(command_name) if hasattr(self.bot, "get_command") else None
        return slash_command or prefix_command

    @staticmethod
    def _command_argument_text(command) -> str:
        values = []
        for parameter in getattr(command, "parameters", []) or []:
            name = str(getattr(parameter, "name", "")).lower()
            label = COMMAND_PARAMETER_LABELS.get(name, name.replace("_", " "))
            if not label:
                continue
            required = bool(getattr(parameter, "required", False))
            values.append(f"<{label}>" if required else f"[{label}]")
        return " ".join(values)

    async def _send_command_help(self, message: discord.Message, target: str):
        command = self._command_for_target(target)
        target_name = str(target).strip().lstrip("!/").casefold()
        command_name = target_name.split()[0] if target_name else ""
        resolved_name = str(
            getattr(command, "qualified_name", "") or target_name or command_name
        ).casefold()
        if command is None:
            await message.channel.send(f"⚠️ الأمر `{command_name}` غير موجود حالياً.")
            return
        if not can_use(command, message.guild, message.author):
            return
        if not await activity.message_gate(getattr(self, "bot", None), message, management=command_management_tier(command) is not None):
            return
        current_alias = message.content.strip()
        label = COMMAND_HELP_LABELS.get(
            command_name,
            str(getattr(command, "name", command_name)).replace("_", " ").title(),
        )
        description = getattr(command, "description", None) or "لا يوجد وصف لهذا الأمر بعد."
        arguments = self._command_argument_text(command)
        syntax = f"{current_alias}{(' ' + arguments) if arguments else ''}"
        aliases = [
            str(item["trigger"])
            for item in self.shortcuts.get(int(message.guild.id), [])
            if item.get("target_type") == "help"
            and str(item.get("target", "")).lstrip("!/").casefold() == resolved_name
            and str(item.get("trigger", "")).casefold() != current_alias.casefold()
        ]
        aliases.extend(str(item) for item in getattr(command, "aliases", []) if item)
        permission = COMMAND_PERMISSION_LABELS.get(command_name, "صلاحيات Discord الخاصة بالأمر")
        dashboard_path = (
            (os.getenv("DASHBOARD_BASE_PATH") or "/").strip().rstrip("/")
            + "/?view=commands"
        )

        embed = discord.Embed(
            title=f"{label} 📖",
            description=f"{description}\n\nاستخدم الصيغة التالية لتنفيذ الأمر من البادئة الحالية.",
            color=0xF3A6C7,
        )
        embed.add_field(name="الصيغة ⌨️", value=f"`{syntax}`", inline=False)
        example = f"{current_alias} @أحمد {('لغة غير لائقة' if command_name == 'warn' else '10')}".strip()
        embed.add_field(name="مثال ✅", value=f"`{example}`", inline=False)
        embed.add_field(
            name="تكتبه أيضاً 🔀",
            value="، ".join(f"`{item}`" for item in aliases[:12]) if aliases else "لا توجد اختصارات أخرى",
            inline=False,
        )
        embed.add_field(name="الصلاحية المطلوبة 🛡️", value=permission, inline=False)
        embed.add_field(name="⚙️ إعدادات الأمر في الداشبورد", value=f"[فتح مركز الأوامر]({dashboard_path})", inline=False)
        embed.set_footer(text="مساعد الأوامر الذكي · اكتب أي اختصار لعرض الشرح")
        await message.channel.send(embed=embed, reference=message)

    async def _dispatch_command_shortcut(
        self,
        message: discord.Message,
        target: str,
    ) -> bool:
        """Dispatch a dashboard shortcut through the same guarded command path."""
        target = str(target).strip()
        command_target = target.lstrip("!/").strip() if target else ""
        if not command_target:
            return False

        # Do not call Slash callbacks directly here: that skips command-local
        # checks. _execute_alias_command handles qualified groups, argument
        # validation, the global policy interceptor, and native command checks.
        return await self._execute_alias_command(message, command_target, "")

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        mem: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ):
        # The upgraded persistent cog owns temp voice events; keep fallback for
        # installations which intentionally load Utilities alone.
        if self.bot.get_cog("TempVoice"):
            return
        # 1. إنشاء روم صوتي مؤقت مع لوحة التحكم
        if after.channel and after.channel.name == HUB_NAME:
            guild, category = mem.guild, after.channel.category
            new_channel = await guild.create_voice_channel(
                name=f"🔊・{mem.display_name}",
                category=category,
                user_limit=10,
            )
            self.temp_voice[new_channel.id] = mem.id
            try:
                await mem.move_to(new_channel)
                embed = discord.Embed(
                    title="🎛️ تحكم برومك الصوتي",
                    description=(
                        "يمكنك إدارة وتأمين الروم عبر الأزرار أدناه:"
                    ),
                    color=0x2ECC71,
                )
                await new_channel.send(
                    f"{mem.mention}",
                    embed=embed,
                    view=VoiceControl(new_channel, mem),
                )
            except Exception:
                LOGGER.exception("Failed to create temporary voice room")

        # Keep rooms alive when their occupants leave. Removal must be an
        # explicit owner action in the room controls or an admin dashboard action.

    @app_commands.command(
        name="setup_voice",
        description="تهيئة رومات صوتية مؤقتة ذاتية الإدارة",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def setup_voice(self, itx: discord.Interaction):
        upgraded = self.bot.get_cog("TempVoice")
        if upgraded:
            await itx.response.defer(ephemeral=True)
            import temp_voice_store
            snap = await temp_voice_store.get_config(itx.guild.id)
            try:
                await upgraded.setup_system(itx.guild, snap["revision"])
            except (ValueError, discord.HTTPException) as error:
                await itx.followup.send(f"تعذر التجهيز: {error}", ephemeral=True)
                return
            await itx.followup.send("تم تجهيز نظام الرومات المؤقتة ونشر لوحة التحكم.", ephemeral=True)
            return
        category = discord.utils.get(itx.guild.categories, name="🔊 القنوات التفاعلية")
        if category is None:
            category = await itx.guild.create_category("🔊 القنوات التفاعلية")
        hub = discord.utils.get(category.voice_channels, name=HUB_NAME)
        if hub is None:
            hub = await itx.guild.create_voice_channel(
                name=HUB_NAME,
                category=category,
            )
        await itx.response.send_message(
            f"✅ نظام الرومات المؤقتة جاهز: {hub.mention}",
            ephemeral=True,
        )

    @app_commands.command(
        name="help",
        description="عرض دليل أوامر AIGES حسب الأقسام",
    )
    @app_commands.describe(category="القسم المطلوب، اتركه فارغاً لعرض الأقسام")
    @mark_manual_response
    async def help_command(
        self,
        itx: discord.Interaction,
        category: str = None,
    ):
        from cogs.help_center import HelpCenter, resolve_section, visible_sections

        selected = resolve_section(category)
        if selected is None:
            return await itx.response.send_message(
                "❌ القسم غير معروف. استخدم /help لعرض الأقسام المتاحة.",
                ephemeral=True,
            )
        if selected not in ("home", "about") and selected not in visible_sections(self.bot, itx.guild, itx.user):
            return await itx.response.send_message(
                "لا توجد أوامر متاحة لك في هذا القسم حالياً. استخدم /help لاستكشاف الأقسام.",
                ephemeral=True,
            )
        voice = getattr(self.bot, "get_cog", lambda _: None)("TempVoice")
        cfg = getattr(voice, "configs", {}).get(itx.guild.id, {}) if itx.guild else {}
        icons = art.help_set(cfg.get("help_icon_map")) or self.help_icons
        view = HelpCenter(self.bot, itx.guild, itx.user, selected, icons=icons)
        await itx.response.send_message(view=view, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    @app_commands.command(
        name="status",
        description="عرض صحة البوت والاتصال والخدمات",
    )
    async def status(self, itx: discord.Interaction):
        websocket = round(self.bot.latency * 1000) if self.bot.latency != float("inf") else 0
        embed = discord.Embed(title="🛰️ حالة AIGES", color=0x2ECC71)
        embed.add_field(name="Discord Gateway", value=f"🟢 متصل · `{websocket}ms`", inline=True)
        embed.add_field(name="السيرفرات", value=f"`{len(self.bot.guilds)}`", inline=True)
        embed.add_field(name="الأعضاء", value=f"`{sum(g.member_count or 0 for g in self.bot.guilds):,}`", inline=True)
        embed.add_field(name="الأوامر", value=f"`{len(list(self.bot.tree.walk_commands()))}` أمر Slash", inline=True)
        await itx.response.send_message(embed=embed, ephemeral=True)

    async def ping(self, itx: discord.Interaction):
        started_at = time.perf_counter()
        await itx.response.defer()
        finished_at = time.perf_counter()
        websocket_latency = round(self.bot.latency * 1000)
        api_latency = round((finished_at - started_at) * 1000)

        embed = discord.Embed(
            title="🏓 استجابة النظام",
            color=0x2ECC71,
        )
        embed.add_field(
            name="بوابة ديسكورد (WebSocket)",
            value=f"`{websocket_latency}ms`",
            inline=True,
        )
        embed.add_field(
            name="معالجة الأوامر (API/DB)",
            value=f"`{api_latency}ms`",
            inline=True,
        )
        await itx.followup.send(embed=embed)

    @app_commands.command(
        name="radio",
        description="تشغيل إذاعة القرآن الكريم المباشرة في الروم الصوتي",
    )
    @app_commands.checks.has_permissions(connect=True)
    async def radio(self, itx: discord.Interaction):
        if not itx.user.voice or not itx.user.voice.channel:
            return await itx.response.send_message(
                "❌ يجب أن تكون متواجداً في روم صوتي أولاً!",
                ephemeral=True,
            )

        channel = itx.user.voice.channel
        await itx.response.defer()
        try:
            voice_client = itx.guild.voice_client or await channel.connect()
            if voice_client.channel != channel:
                await voice_client.move_to(channel)
            if voice_client.is_playing():
                voice_client.stop()

            stream_url = "https://backup.qurango.net/radio/tarteel"
            voice_client.play(discord.FFmpegPCMAudio(stream_url))
            await itx.followup.send(
                f"📻 تم بدء البث الصوتي المباشر في: {channel.mention}"
            )
        except Exception as error:
            await itx.followup.send(
                f"⚠️ تعذر تشغيل الراديو: {error}",
                ephemeral=True,
            )

    @app_commands.command(
        name="stop_radio",
        description="إيقاف البث ومغادرة الروم الصوتي",
    )
    @app_commands.checks.has_permissions(connect=True)
    async def stop_radio(self, itx: discord.Interaction):
        if voice_client := itx.guild.voice_client:
            await voice_client.disconnect()
            await itx.response.send_message(
                "⏹️ تم إيقاف البث ومغادرة الروم."
            )
        else:
            await itx.response.send_message(
                "❌ البوت غير متصل بأي روم صوتي.",
                ephemeral=True,
            )

    @app_commands.command(
        name="ask",
        description="طرح سؤال أو طلب مساعدة ذكية من البوت",
    )
    async def ask(self, itx: discord.Interaction, question: str):
        ai_cog = self.bot.get_cog("AITools")
        if ai_cog is not None:
            await ai_cog.answer_ai(itx, question)
            return
        await itx.response.send_message(
            "⚠️ محرك الذكاء الاصطناعي غير متاح حالياً. جرّب لاحقاً.",
            ephemeral=True,
        )

    async def serverinfo(self, itx: discord.Interaction):
        guild = itx.guild
        embed = discord.Embed(
            title=f"📊 إحصائيات: {guild.name}",
            color=0x3498DB,
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.add_field(
            name="👑 المالك",
            value=guild.owner.mention if guild.owner else "غير معروف",
            inline=True,
        )
        embed.add_field(
            name="👥 الأعضاء",
            value=f"`{guild.member_count}`",
            inline=True,
        )
        embed.add_field(
            name="💬 الرومات",
            value=f"`{len(guild.channels)}`",
            inline=True,
        )
        embed.add_field(
            name="🛡️ الرتب",
            value=f"`{len(guild.roles)}`",
            inline=True,
        )
        embed.add_field(
            name="🚀 مستوى التعزيز",
            value=(
                f"`Tier {guild.premium_tier}` "
                f"({guild.premium_subscription_count} Boosts)"
            ),
            inline=True,
        )
        embed.add_field(
            name="📅 تاريخ الإنشاء",
            value=f"<t:{int(guild.created_at.timestamp())}:D>",
            inline=True,
        )
        await itx.response.send_message(embed=embed)

    async def avatar(
        self,
        itx: discord.Interaction,
        member: discord.Member = None,
    ):
        target = member or itx.user
        embed = discord.Embed(
            title=f"🖼️ صورة: {target.display_name}",
            color=0x2ECC71,
        )
        embed.set_image(url=target.display_avatar.url)
        await itx.response.send_message(embed=embed)

    @app_commands.command(
        name="say",
        description="إرسال رسالة رسمية باسم البوت",
    )
    @app_commands.checks.has_permissions(manage_messages=True)
    async def say(self, itx: discord.Interaction, text: str):
        await itx.channel.send(text)
        await itx.response.send_message(
            "✅ تم الإرسال بنجاح.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Utilities(bot))
