"""Prepare a separately confirmed recovery from recorded Discord outcomes."""
import re
from datetime import timedelta

from .errors import AccessDenied

READS = {"plan_list"}
SERVICES = {kind:"security" for kind in (*READS,"plan_resume","plan_undo")}
RECOVERY = re.compile(r"p1_agent:(?:resume|undo):([A-Za-z0-9_-]{24})")
CHANNEL_FIELDS = {"rename_channel": ("name", "name"), "set_channel_topic": ("topic", "topic")}


def parse(prompt):
    from .agent_services import Request, norm
    if norm(prompt).rstrip("؟?") in {"خطط a1", "اعرض خطط a1", "خططي في a1"}:
        return Request("plan_list")
    command, _, operation_id = prompt.strip().rpartition(" ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", operation_id):
        return
    action = norm(command)
    if action in ("استانف الخطة", "استأنف الخطة", "استانف الخطه"):
        return Request("plan_resume", (operation_id,))
    if action in ("تراجع عن الخطة", "تراجع عن الخطه"):
        return Request("plan_undo", (operation_id,))


def recovery_steps(operation, undo):
    from .agent_services import Notice
    steps = operation["steps"]
    status = operation["status"]
    if status not in ("SUCCESS", "FAILED") or len(steps) < 2 or operation["request"] in {"p1_agent:build", "p1_agent:bulk_rename"}:
        raise Notice("يُستعاد فقط طلب مركب له نتيجة مسجلة. دفعات البناء لها مراجعة مستقلة.")
    if any(step["status"] == "FAILED" and step.get("retryable") is not True for step in steps):
        raise Notice("نتيجة إحدى الخطوات غير مؤكدة. افحص السيرفر قبل أي محاولة أخرى.")
    if undo:
        completed = [s for s in steps if s["status"] == "SUCCESS"]
        if not completed or any(not s.get("undo_step") for s in completed):
            raise Notice("في الخطة تغيير بلا تراجع مسجل. راجع التغييرات يدويًا.")
        return [s["undo_step"] for s in reversed(completed)]
    if status != "FAILED":
        raise Notice("الخطة مكتملة بالفعل.")
    left = [s for s in steps if s["status"] in ("SKIPPED", "FAILED")]
    if not left:
        raise Notice("ما فيه خطوات مؤكّد أنها لم تبدأ.")
    return [{**{k:v for k,v in s.items() if k not in {"error","retryable","result","undo_step"}},
             "status":"PENDING"} for s in left]


async def snapshot(guild, channel, actor, req):
    import prime_ai_control as control
    from .agent_services import Notice
    item = await control.get_operation(req.args[0])
    if (not item or not item["request"].startswith("p1_agent:")
            or tuple(str(item[k]) for k in ("guild_id","channel_id","user_id"))
            != tuple(map(str,(guild.id,channel.id,actor.id)))):
        raise AccessDenied("recovery_scope")
    if item["updated_at"] < control.timestamp(control.now_utc() - timedelta(hours=1)):
        raise Notice("انتهت مهلة استعادة الخطة بعد ساعة.")
    if RECOVERY.fullmatch(item["request"]):
        raise Notice("استعادة طلب استعادة تحتاج مراجعة يدوية.")
    return recovery_steps(item, req.kind == "plan_undo")


async def capture(guild, step):
    """Record a bounded inverse for supported channel properties."""
    pair = CHANNEL_FIELDS.get(step["tool"])
    if not pair:
        return None
    attribute, argument = pair
    channel_id = step["arguments"]["channel_id"]
    target = await guild.fetch_channel(int(channel_id))
    before = getattr(target, attribute, None)
    if target.guild.id != guild.id:
        raise AccessDenied("recovery_scope")
    if not isinstance(before, str) or not before.strip() or before != before.strip():
        return None
    if step["tool"] == "rename_channel":
        from channel_actions import normalize_discord_name
        try:
            if normalize_discord_name(before) != before:
                return None
        except ValueError:
            return None
    return {"tool":step["tool"], "arguments":{"channel_id":channel_id,argument:before},
            "target":{"channel_id":channel_id}, "status":"PENDING"}


async def observed(guild, undo, step):
    attribute, argument = CHANNEL_FIELDS[undo["tool"]]
    target = await guild.fetch_channel(int(undo["arguments"]["channel_id"]))
    if target.guild.id != guild.id:
        raise AccessDenied("recovery_scope")
    desired = step["arguments"][argument].strip()
    if undo["tool"] == "rename_channel":
        from channel_actions import normalize_discord_name
        desired = normalize_discord_name(desired)
    if getattr(target, attribute) != desired:
        return None
    undo["restore_expected"] = desired
    return undo if undo["restore_expected"] != undo["arguments"][argument] else None


async def verify_target(guild, step):
    if "restore_expected" in step:
        attribute, _ = CHANNEL_FIELDS[step["tool"]]
        target = await guild.fetch_channel(int(step["arguments"]["channel_id"]))
        if target.guild.id != guild.id or getattr(target, attribute) != step["restore_expected"]:
            raise AccessDenied("changed_channel")


async def report(guild, channel, actor):
    import prime_ai_control as control
    from .agent_plans import progress
    rows = await control.list_operations(guild.id, 50)
    plans = [row for row in rows if str(row["user_id"]) == str(actor.id)
             and str(row["channel_id"]) == str(channel.id) and row["request"].startswith("p1_agent:")
             and len(row["steps"]) > 1]
    if not plans:
        return "لا توجد خطط مركبة لك في هذه القناة ضمن العمليات الأخيرة."
    return "\n\n".join(f"`{row['operation_id']}` · {row['status']}\n"
        + progress(row["steps"],control.ACTION_REGISTRY) for row in plans[:5])[:1900]
