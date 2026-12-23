"""Checks for ordered P1 changes, independent of the model and Discord."""
from .agent_security import dedup_key


def limit(config):
    return min(5, config.get("safety", {}).get("max_action_count", 3))


def problem(steps, expected, config):
    if not 1 <= len(steps) <= limit(config):
        return f"الحد الحالي {limit(config)} خطوات في الطلب الواحد."
    if tuple(step["tool"] for step in steps) != tuple(expected):
        return "عدد الإجراءات أو ترتيبها تغيّر أثناء التخطيط."
    seen = set()
    touched = set()
    deleted = set()
    changes = set()
    for step in steps:
        tool, args = step["tool"], step["arguments"]
        key = dedup_key([step])
        if key in seen:
            return "في الخطة إجراء مكرر."
        seen.add(key)
        targets = {(k, str(v)) for k, v in args.items() if k.endswith("_id") and v}
        removed = {"delete_channel": "channel_id", "delete_role": "role_id",
                   "delete_message": "message_id", "kick_member": "user_id",
                   "ban_member": "user_id"}.get(tool)
        if targets & deleted or (removed and (removed, str(args.get(removed))) in touched):
            return "افصل الحذف أو الإبعاد عن أي إجراء آخر على نفس الهدف."
        touched.update(targets)
        if removed:
            deleted.add((removed, str(args.get(removed))))
        if tool in {"assign_role", "remove_role", "set_channel_mode", "rename_channel", "set_channel_topic",
                    "set_member_nickname", "edit_message", "edit_role", "create_role", "create_channel"}:
            group = "membership" if tool in {"assign_role", "remove_role"} else tool
            identity = (str(args.get("name")).strip().casefold() if tool.startswith("create_")
                        else frozenset(targets))
            if (group, identity) in changes:
                return "حدّد تغييرًا واحدًا لنفس الخاصية أو الاسم."
            changes.add((group, identity))
    return ""


def progress(steps, registry):
    labels = {"SUCCESS": "✅ تم", "FAILED": "⚠️ تعثّر أو لم يتأكد", "SKIPPED": "⏭️ لم يُنفّذ"}
    return "\n".join(
        f"{i}. {registry[step['tool']]['name']} · {labels.get(step.get('status'), 'لم يبدأ')}"
        for i, step in enumerate(steps, 1)
    )
