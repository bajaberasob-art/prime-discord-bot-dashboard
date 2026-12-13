"""Shared response formatting and explicit command outcomes.

Keep response presentation separate from the outcome of the actual action.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Any

import discord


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
                          ephemeral=False, fields=(), has_media=False):
    """Return a safe presentation plan; never let a success template hide an error."""
    if failed:
        return {"title": title, "description": description, "compact": False,
                "ephemeral": True, "auto_delete_seconds": 0}
    data = {"text": description, "title": title, **(values or {})}
    rendered = render_command_template(str(policy.get("response_template") or ""), data, description)
    style = str(policy.get("response_style") or "default").lower()
    # Data-rich replies need their fields/media even when compact mode is selected.
    compact = style == "compact" and not fields and not has_media
    private = bool(ephemeral or style == "silent")
    try:
        delay = min(300, max(0, int(policy.get("auto_delete_seconds") or 0)))
    except (ValueError, TypeError):
        delay = 0
    return {"title": title, "description": rendered, "compact": compact,
            "ephemeral": private, "auto_delete_seconds": 0 if private else delay}


def safe_response_mentions():
    return discord.AllowedMentions.none()
