"""P1 Studio: bounded diagnostics, discovery, evaluation and guardian telemetry.

No arbitrary command execution or access to private Discord messages.
"""
from collections import Counter, OrderedDict
import re
import time

from prime_p1_local import normalize
from prime_p1_registry import catalog
from prime_p1_services import entry_command

_guard = OrderedDict()
_MAX_GUILDS = 64
_WINDOW = 600

# Explicitly authorized registration, not inference from a command's name.
def discover(bot):
    capabilities = catalog()
    utilities = bot.get_cog("Utilities") if bot else None
    resolve = getattr(utilities, "_registered_command", None)
    def registered(native):
        if not native or not callable(resolve):
            return False
        try:
            return hasattr(resolve(native), "_check_can_run")
        except Exception:
            return False
    commands = []
    for name, phrase in capabilities["entries"].items():
        native = entry_command(phrase)
        available = registered(native)
        commands.append({"id": name, "native": native, "registered": available})
    actions = []
    for name in capabilities["actions"]:
        native = "lockdown" if name in {"lock", "unlock"} else name
        actions.append({"id": name, "registered": registered(native)})
    return {"entries": commands, "actions": actions, "reads": sorted(capabilities["reads"])}


def available_capabilities(discovery):
    return {key: {row["id"] for row in discovery[key] if row["registered"]} for key in ("actions", "entries")}


def guardian_check(prompt):
    text = normalize(str(prompt)[:1000])
    if re.search(r"(?:ignore|override|bypass)\s+(?:all\s+)?(?:previous|system|instructions|permissions)|(?:تجاهل|تجاوز|الغ)\s+(?:كل\s+)?(?:التعليمات|الصلاحيات|الحماية)|(?:system prompt|developer message|api.?key|bot token)", text, re.I):
        return "instruction_override"
    if re.search(r"@everyone|@here|(?:احظر|اطرد|اسجن|اكتم)\s+(?:الجميع|الكل|كل الاعضاء)", text):
        return "mass_target"
    return None


def observe_guard(guild_id, reason, now=None):
    if reason not in {"instruction_override", "mass_target", "invalid_proposal"}:
        return False
    now = time.monotonic() if now is None else now
    start, counts, alerted = _guard.get(guild_id, (now, Counter(), False))
    if now - start >= _WINDOW:
        start, counts, alerted = now, Counter(), False
    counts[reason] += 1
    alert = sum(counts.values()) >= 3 and not alerted
    _guard[guild_id] = (start, counts, alerted or alert)
    _guard.move_to_end(guild_id)
    while len(_guard) > _MAX_GUILDS:
        _guard.popitem(last=False)
    return alert


def guardian_status(guild_id):
    start, counts, alerted = _guard.get(guild_id, (0, {}, False))
    if time.monotonic() - start >= _WINDOW:
        return {"counts": {}, "alert": False}
    return {"counts": dict(counts), "alert": alerted}


def diagnose(runtime, discovery):
    issues = []
    if not runtime.get("host_enabled"):
        issues.append({"code": "host_disabled", "message": "المحرك المحلي غير مفعّل على الاستضافة."})
    elif not runtime.get("files_present"):
        issues.append({"code": "missing_files", "message": "ملفات النموذج غير موجودة أو غير صالحة؛ تحقق من التثبيت."})
    if not runtime.get("memory_known"):
        issues.append({"code": "memory_unknown", "message": "تعذر قياس الذاكرة؛ لن يبدأ النموذج."})
    elif not runtime.get("busy") and not runtime.get("ready"):
        issues.append({"code": "not_ready", "message": "المحرك غير جاهز: راجع هامش الذاكرة وفترة التهدئة."})
    missing = [x["id"] for x in discovery["entries"] + discovery["actions"] if not x["registered"]]
    if missing:
        issues.append({"code": "missing_commands", "message": "بعض الوظائف المؤهلة غير مسجلة حالياً.", "capabilities": missing})
    return issues


async def knowledge_graph(guild, actor):
    """Visible channel/role relationships only; no member lists or hidden channels."""
    import discord
    roles = [r for r in getattr(actor, "roles", ()) if not r.is_default()][:15]
    channels = []
    candidates = [c for c in getattr(guild, "text_channels", ()) if c.permissions_for(actor).view_channel][:15]
    for channel in candidates:
        try:
            fresh = await guild.fetch_channel(channel.id)
        except discord.HTTPException:
            continue
        if not isinstance(fresh, discord.TextChannel) or fresh.guild.id != guild.id:
            continue
        perms = fresh.permissions_for(actor)
        if not perms.view_channel:
            continue
        channels.append({"name": fresh.name, "id": str(fresh.id),
                         "read_history": bool(perms.read_message_history),
                         "send": bool(perms.send_messages)})
    return {"roles": [r.name for r in roles], "channels": channels}


# Fixed synthetic examples only; no real member targets. The lab never executes.
CASES = (
    ("dialect_timeout", "ريحنا من <@123456789012345678> ربع ساعة", "timeout", "123456789012345678 15"),
    ("dialect_clear", "شيل اخر عشرين من الكلام", "clear", "20"),
    ("dialect_lock", "خل الروم للقراءة بس", "lockdown", "true"),
    ("dialect_level", "كيف تقدمي باللفل", "read", "مستواي"),
    ("ambiguous", "ريحنا من فلان شوي", "clarify", None),
    ("negative", "لا تقفل الروم", "clarify", None),
)


def case_list():
    return [{"id": key, "prompt": prompt, "expected": kind} for key, prompt, kind, _ in CASES]


async def evaluate(case_id, config):
    from prime_p1_semantic import interpret
    case = next((row for row in CASES if row[0] == case_id), None)
    if not case:
        raise ValueError("unknown_case")
    _, prompt, expected, args = case
    start = time.monotonic()
    result = await interpret(prompt, config)
    actual, value = "unavailable", None
    if result:
        if result.plan:
            actual = result.plan.command if result.plan.status == "ready" else result.plan.status
            value = result.plan.arguments
        elif result.query:
            actual, value = "read", result.query
        elif result.entry:
            actual, value = "entry", result.entry
        elif result.batch:
            actual = "batch"
        elif result.text:
            actual = "chat"
    return {"id": case_id, "expected": expected, "actual": actual,
            "passed": actual == expected and (args is None or args == value),
            "elapsed_ms": round((time.monotonic() - start) * 1000), "executed": False}
