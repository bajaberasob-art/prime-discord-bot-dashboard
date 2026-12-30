"""Explicit, local, non-destructive bulk channel styling and bounded review pages."""
import re
from datetime import datetime, timedelta, timezone

import discord

from . import category_preview

PREFIX = "p1:bulk-style:"
_VERB = r"(?:اعد تسمية|اعيد تسمية|اعادة تسمية|غير(?: اسماء| خط)?|تغير(?: اسماء| خط)?|عدل(?: اسماء| خط)?|تعدل(?: اسماء| خط)?|زخرف|تزخرف|بدل(?: خط)?)"
_STYLE_WORDS = r"(?:بهذا الخط|لهذا الخط|بنفس الخط|بهاذ[ا]? الخط|بهذا النمط|بالخط الجديد|بهالخط|لهالخط|للخط هذا|لهذي الزخرف[هة]|بهذي الزخرف[هة]|بنفس الزخرف[هة])(?:\s*[:：])?"
_REQUEST_START = r"(?:(?:ابي|ابغى|ابغي|بدي|اريد|ودي)\s+)?"
REQUEST = re.compile(
    rf"^(?:لا\s+)?{_REQUEST_START}{_VERB}\s+"
    r"(?:كل|جميع|كافة)\s+(?:اسماء\s+)?(?P<scope>القنوات والاقسام|الاقسام والقنوات|القنوات|الرومات|الاقسام|"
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
    normalized = " ".join(re.sub(r"[\u064b-\u0652]", "", str(text).translate(str.maketrans("أإآى", "اااي"))).replace("ـ", "").split())
    if match := FOLLOWUP.fullmatch(normalized):
        return "categories", category_preview.sample_style(match["sample"] or "")
    return None


def parse(text):
    normalized = " ".join(re.sub(r"[\u064b-\u0652]", "", str(text).translate(str.maketrans("أإآى", "اااي"))).replace("ـ", "").split())
    if ("?" in text or "؟" in text
            or re.match(r"^لا\s+(?:تغير|تعدل|تزخرف|تعيد)\b", normalized)):
        return None
    if plain := re.fullmatch(r"(?:رجع|ارجع|استعد) (?:كل|جميع) (?:اسماء )?(القنوات والاقسام|الاقسام والقنوات|القنوات|الرومات|الاقسام) (?:للخط العادي|للخط الطبيعي|بدون زخرفة|بدون زخرفه)", normalized):
        scope = "all" if "وال" in plain[1] else "channels" if plain[1] in {"القنوات", "الرومات"} else "categories"
        return scope, ("PLAIN", "")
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
    # The library may reject the whole list when Discord adds a new type.
    # Recover IDs from the raw list where that library capability exists;
    # every supported target must still pass a fresh Discord read.
    ids = [cached.id for cached in tuple(guild.channels)
           if isinstance(cached, supported) and _in_scope(cached, scope)]
    raw_list = getattr(getattr(getattr(guild, '_state', None), 'http', None), 'get_all_guild_channels', None)
    if callable(raw_list):
        rows = await raw_list(guild.id)
        for row in rows:
            kind = row.get('type')
            if (scope == 'categories' and kind != 4) or (scope == 'channels' and kind == 4):
                continue
            if kind not in {0, 2, 4, 5, 13, 15, 16}:
                skipped += 1
                continue
            ids.append(int(row['id']))
    for identifier in ids:
        if identifier in seen:
            continue
        seen.add(identifier)
        try:
            fresh = await guild.fetch_channel(identifier)
        except (discord.NotFound, discord.Forbidden, discord.InvalidData):
            skipped += 1
            continue
        if (fresh.id != identifier or getattr(getattr(fresh, "guild", None), "id", None) != guild.id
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
    if not new.strip() or len(new) > 100 or not all(c.isprintable() or c in "\u200c\u200d" for c in new):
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

# Full review is separately bounded; the old page format stays readable for
# already-issued confirmation messages. Each actual write is rate limited.
MAX_REVIEW = 100
FULL_READY = "الخطة جاهزة. راجع الملف واضغط تأكيد جميع الأسماء مرة واحدة. لم يبدأ التنفيذ."

def full_plan(steps, skipped, *, partial_snapshot=False, reasons=None):
    if not 1 <= len(steps) <= MAX_REVIEW:
        raise ValueError("invalid_bulk_count")
    result = [dict(step, confirmation_required=True) for step in steps]
    result[0]["rename_state"] = {"remaining": [], "completed": 0, "skipped": skipped,
        "partial_snapshot": partial_snapshot, "full_review": True, "reasons": list(reasons or [])}
    return result

def is_full(steps):
    return bool(steps and steps[0].get("rename_state", {}).get("full_review") is True)

def valid_full(steps):
    if not is_full(steps) or not 1 <= len(steps) <= MAX_REVIEW:
        return False
    ids = set()
    try:
        for step in steps:
            if step.get("confirmation_required") is not True:
                return False
            exact_name(step, step["restore_expected"])
            cid = step["arguments"]["channel_id"]
            if cid in ids:
                return False
            ids.add(cid)
    except (ValueError, KeyError, TypeError):
        return False
    return True

def report(steps):
    state = steps[0]["rename_state"]
    lines = [f"إعادة تسمية {len(steps)} عنصرًا · تأكيد واحد لجميع الأسماء المدرجة",
             "لا حذف ولا إنشاء ولا تعديل لصلاحيات القنوات.",
             "التنفيذ يتدرج تلقائيًا حسب حدود السيرفر."]
    if state.get("partial_snapshot"):
        lines.append(PARTIAL_NOTICE)
    lines.extend(f"{i}. {step['restore_expected']} → {step['arguments']['name']} (ID {step['arguments']['channel_id']})"
                 for i, step in enumerate(steps, 1))
    if state.get("skipped"):
        lines.append(f"مستثنى: {state['skipped']}")
        lines.extend(state.get("reasons", []))
    return "\n".join(lines)

def diagnostic_request(text):
    value = " ".join(str(text).translate(str.maketrans("أإآى", "اااي")).split()).strip("؟?")
    return bool(re.fullmatch(r"(?:ليش|لماذا|ليه|وش سبب) (?:بعض |كل )?(?:القنوات|الرومات|الاقسام|الاسماء) (?:ما تغيرت|لم تتغير|ما تغيرت كلها|ما تغير اسمها|ما تعدلت)", value))

def diagnostic(operation):
    if not operation or not operation.get("steps"):
        return "ما عندي نتيجة محفوظة لعملية إعادة تسمية تخصك. ما أقدر أحدد السبب من غير سجل."
    steps = operation["steps"]
    state = steps[0].get("rename_state", {})
    count = sum(step.get("status") == "SUCCESS" for step in steps)
    failed = sum(step.get("status") == "FAILED" for step in steps)
    remaining = len(state.get("remaining", [])) + len(steps) - count - failed
    lines = [f"من سجل آخر عملية: {operation['status']}، نجح {count}، تعثر {failed}، متبقٍ {remaining}، مستثنى {state.get('skipped', 0)}."]
    if operation["status"] == "PENDING":
        lines.append("لم يبدأ التنفيذ؛ راجع الخطة واضغط التأكيد.")
    if state.get("partial_snapshot"):
        lines.append(PARTIAL_NOTICE)
    if state.get("skipped") and not state.get("reasons"):
        lines.append("الإصدار السابق لم يحفظ سبب كل استثناء؛ لا أستطيع نسبه إلى الخط أو الصلاحية تحديدًا.")
    errors = sorted({str(step.get("error"))[:90] for step in steps if step.get("error")})
    if errors:
        lines.append("الأخطاء المسجلة: " + "، ".join(errors))
    return "\n".join(lines)[:1800]
