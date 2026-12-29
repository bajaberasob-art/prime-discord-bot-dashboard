"""Explicit, local, non-destructive bulk channel styling and bounded review pages."""
import re
from datetime import datetime, timedelta, timezone

import discord

from . import category_preview

PREFIX = "p1:bulk-style:"
_VERB = r"(?:اعد تسمية|اعيد تسمية|اعادة تسمية|غير(?: اسماء)?|تغير(?: اسماء)?|عدل(?: اسماء)?|تعدل(?: اسماء)?|زخرف|تزخرف)"
_STYLE_WORDS = r"(?:بهذا الخط|لهذا الخط|بنفس الخط|بهاذ[ا]? الخط|بهذا النمط|بالخط الجديد|بهالخط|لهالخط|للخط هذا)"
_REQUEST_START = r"(?:(?:ابي|ابغى|ابغي|بدي|اريد|ودي)\s+)?"
REQUEST = re.compile(
    rf"^(?:لا\s+)?{_REQUEST_START}{_VERB}\s+"
    r"(?:كل|جميع)\s+(?:اسماء\s+)?(?P<scope>القنوات والاقسام|الاقسام والقنوات|القنوات|الرومات|الاقسام|"
    r"الكات[ي]?[قجغ]ور(?:يات|ات|جي)?|الكات[ي]?[قجغ]وري(?:ات|جي)?|الكاتورجي)\s+"
    rf"{_STYLE_WORDS}(?:\s+(?P<sample>.+))?$"
)
# Context is accepted only after the same actor received an actual category
# listing. A passive reference is never an approved action or an inherited target.
FOLLOWUP = re.compile(
    rf"^(?:قصدي\s+)?{_REQUEST_START}(?:غير|تغير|عدل|تعدل|زخرف|تزخرف)\s+"
    r"(?:شكلهم(?:\s+كلهم)?|هم كلهم|اسماءهم|(?:على |ع)?القائم[هة]|(?:على |ع)?القايم[هة])"
    r"(?:\s+بنفس الاسماء)?(?:\s+بس)?\s+"
    rf"{_STYLE_WORDS}(?:\s+(?P<sample>.+))?$"
)


def followup(text):
    if "?" in text or "؟" in text:
        return None
    normalized = " ".join(str(text).translate(str.maketrans("أإآى", "اااي")).split())
    if match := FOLLOWUP.fullmatch(normalized):
        return "categories", category_preview.sample_style(match["sample"] or "")
    return None


def parse(text):
    normalized = " ".join(str(text).translate(str.maketrans("أإآى", "اااي")).split())
    if ("?" in text or "؟" in text
            or re.match(r"^لا\s+(?:تغير|تعدل|تزخرف|تعيد)\b", normalized)):
        return None
    match = REQUEST.fullmatch(normalized)
    if not match:
        return None
    scope = match["scope"]
    scope = "all" if "وال" in scope else "channels" if scope in {"القنوات", "الرومات"} else "categories"
    # Sample characters are deliberately untouched by Arabic normalization.
    return scope, category_preview.sample_style(match["sample"] or "")

def pending_scope(pending):
    if isinstance(pending, str) and pending.startswith(PREFIX):
        value = pending[len(PREFIX):]
        if value in {"all", "categories", "channels"}:
            return value
    return None

PARTIAL_NOTICE = "تعذر قراءة كل أنواع القنوات من ديسكورد؛ الخطة تشمل الأسماء المعروفة التي تم التحقق منها فقط."


def _in_scope(target, scope):
    category = isinstance(target, discord.CategoryChannel)
    return not ((scope == "categories" and not category)
                or (scope == "channels" and category))


async def fetch_targets(guild, scope):
    """Prefer a live listing; recover known targets if a new channel type breaks decoding.

    A partial snapshot is explicitly marked. Never use an unverified cached
    name or permission, and never bypass a forbidden/failed list request.
    """
    try:
        channels = await guild.fetch_channels()
    except discord.InvalidData as error:
        if "unknown channel type" not in str(error).lower():
            raise
    else:
        return [target for target in channels if _in_scope(target, scope)], 0, False

    targets, skipped = [], 0
    seen = set()
    supported = (discord.CategoryChannel, discord.TextChannel, discord.VoiceChannel,
                 discord.StageChannel, discord.ForumChannel)
    for cached in tuple(guild.channels):
        if not isinstance(cached, supported):
            continue
        if not _in_scope(cached, scope) or cached.id in seen:
            continue
        seen.add(cached.id)
        try:
            fresh = await guild.fetch_channel(cached.id)
        except (discord.NotFound, discord.Forbidden, discord.InvalidData):
            skipped += 1
            continue
        if (fresh.id != cached.id or getattr(getattr(fresh, "guild", None), "id", None) != guild.id
                or not isinstance(fresh, supported) or not _in_scope(fresh, scope)):
            skipped += 1
            continue
        targets.append(fresh)
    return targets, skipped, True


def style_name(old, style, text_channel=False):
    """Apply Unicode lettering, preserving Arabic, meaning and existing symbols."""
    family, prefix = style
    # Avoid stacking the same marker across repeat requests, including text separators.
    if prefix:
        existing = prefix.replace(" ", "-") if text_channel else prefix
        if existing and old.startswith(existing):
            old = old[len(existing):]
        elif old.startswith(prefix):
            old = old[len(prefix):]
    new = category_preview.styled(old, (family, prefix))
    if text_channel:
        new = new.replace(" ", "-")
    if not new.strip() or len(new) > 100 or not all(c.isprintable() for c in new):
        raise ValueError("invalid_styled_name")
    return new

def make_step(channel_id, old, style, text_channel=False):
    new = style_name(old, style, text_channel)
    if new == old:
        return None
    return {"tool": "rename_channel", "arguments": {"channel_id": str(channel_id), "name": new},
            "target": {"channel_id": str(channel_id)}, "status": "PENDING",
            "restore_expected": old,
            "style_rename": {"family": style[0], "prefix": style[1], "text_channel": text_channel}}

def exact_name(step, expected):
    """The approved deterministic conversion must match verbatim, not a provider guess."""
    marker = step.get("style_rename")
    if (step.get("tool") != "rename_channel" or not isinstance(marker, dict)
            or set(marker) != {"family", "prefix", "text_channel"}
            or not isinstance(marker["family"], str) or not isinstance(marker["prefix"], str)
            or type(marker["text_channel"]) is not bool or not isinstance(expected, str)):
        raise ValueError("invalid_style_rename")
    if len(marker["family"]) > 40 or len(marker["prefix"]) > 8:
        raise ValueError("invalid_style_rename")
    name = style_name(expected, (marker["family"], marker["prefix"]), marker["text_channel"])
    if name != step["arguments"]["name"]:
        raise ValueError("style_rename_mismatch")
    return name

def page(remaining, completed, skipped, config, *, now=None, partial_snapshot=False):
    rate = config.get("rate_limits", {}).get("action", {})
    limit = min(5, max(1, int(config.get("safety", {}).get("max_action_count", 3))),
                max(1, int(rate.get("limit", 3))))
    current = [dict(step, confirmation_required=True) for step in remaining[:limit]]
    state = {"remaining": remaining[limit:], "completed": completed, "skipped": skipped}
    if partial_snapshot:
        state["partial_snapshot"] = True
    if completed:
        now = now or datetime.now(timezone.utc)
        state["after"] = (now + timedelta(seconds=int(rate.get("window_seconds", 60)) + 1)).isoformat()
    current[0]["rename_state"] = state
    return current

def wait_seconds(steps):
    after = steps[0].get("rename_state", {}).get("after") if steps else None
    return max(0, int((datetime.fromisoformat(after) - datetime.now(timezone.utc)).total_seconds()) + 1) if after else 0

def preview(steps):
    state = steps[0]["rename_state"]
    total = state["completed"] + len(steps) + len(state["remaining"])
    lines = [f"إعادة تسمية فقط · {state['completed'] + 1}–{state['completed'] + len(steps)} من {total}",
             "لا حذف ولا إنشاء ولا تغيير للصلاحيات."]
    if state.get("partial_snapshot"):
        lines.append(PARTIAL_NOTICE)
    if state["skipped"]:
        lines.append(f"مستثنى من الخطة: {state['skipped']} (محمي، بلا صلاحية، غير قابل للتعديل أو مطابق).")
    for step in steps:
        lines.append(f"<#{step['arguments']['channel_id']}>: {step['restore_expected']} ← {step['arguments']['name']}")
    return "\n".join(lines)
