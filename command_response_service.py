"""Shared response formatting and explicit command outcomes.

Keep response presentation separate from the outcome of the actual action.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Any

import discord


# Only short action receipts use the compact factory default. Data views,
# game boards, forms, images and interactive responses retain their layouts.
COMPACT_ACTIONS = frozenset("""
kick ban unban tempban softban massban masskick massmute unbanall clearbans
mute unmute vmute vunmute vkick deafen undeafen vban vunban vmove moveall
disconnectall vlock vunlock timeout untimeout clear_user cleanup nuke lock
unlock lockall unlockall hide show hideall showall emergency thread_lock
thread_unlock clean_commands clean_bots delete_after delete_before block_write
unblock_write hide_member show_member open_chat_member remove_chat_member jail
solo_jail unjail setnick summon delwarn clearwarns give_role take_role strip_roles
role_color note delnote reset_points roleall removeroleall massrole temprole
role_icon sync_perms reset_nicks announce steal_emoji steal_sticker remind
create_channel delete_channel rename_channel move_channel set_topic clone_channel
create_voice delete_voice rename_voice move_voice undo_action
""".split())


# Sensitive moderation notes and data views must remain protected.
PUBLIC_RECEIPT_ACTIONS = (COMPACT_ACTIONS - {"note", "delnote", "summon"}) | {"clear", "lockdown", "warn"}


class CommandOutcome(str, Enum):
    SUCCESS = "success"
    FAILURE = "failure"


def set_command_outcome(interaction: Any, outcome: CommandOutcome) -> None:
    """Report an explicit outcome to text shortcut adapters, including proxies."""
    seen = set()
    current = interaction
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        setter = getattr(current, "set_command_outcome", None)
        if callable(setter):
            setter(outcome)
            return
        current = getattr(current, "_interaction", None)


def render_command_template(template: str, values: dict[str, Any], fallback: str) -> str:
    """Only literal named variables are supported, never attributes or indexing."""
    if not template:
        return fallback
    return re.sub(r"\{([a-zA-Z_][a-zA-Z_0-9]*)\}",
                  lambda match: str(values.get(match[1], match[0])), template)[:2000]


def response_presentation(policy, title, description, *, values=None, failed=False,
                          ephemeral=False, fields=(), has_media=False, command_key=None):
    """Return a safe presentation plan; never let a success template hide an error."""
    leaf = str(command_key or "").strip().lower().split(" ")[-1]
    public_receipt = leaf in PUBLIC_RECEIPT_ACTIONS
    if failed:
        return {"title": title, "description": description, "compact": not fields and not has_media and len(description) <= 1995,
                "content": ("⚠️ " + description)[:2000],
                "ephemeral": not public_receipt, "auto_delete_seconds": 0}
    data = {"text": description, "title": title, **(values or {})}
    rendered = render_command_template(str(policy.get("response_template") or ""), data, description)
    style = str(policy.get("response_style") or "default").lower()
    # Data-rich replies need their fields/media even when compact mode is selected.
    leaf = str(command_key or "").strip().lower().split(" ")[-1]
    action_default = style == "default" and leaf in COMPACT_ACTIONS
    # For factory action receipts, keep the reason and other details in text.
    # Explicit compact mode for data views still preserves rich fields.
    lines = [rendered]
    if action_default:
        lines.extend(f"{name}: {value}" for name, value, _ in fields)
    content = "\n".join(lines)
    compact = not has_media and len(content) <= 2000 and (
        action_default or (style == "compact" and not fields)
    )
    private = bool(ephemeral or style == "silent") and not public_receipt
    try:
        delay = min(300, max(0, int(policy.get("auto_delete_seconds") or 0)))
    except (ValueError, TypeError):
        delay = 0
    return {"title": title, "description": rendered, "compact": compact, "content": content,
            "ephemeral": private, "auto_delete_seconds": 0 if private else delay}


def safe_response_mentions():
    return discord.AllowedMentions.none()
