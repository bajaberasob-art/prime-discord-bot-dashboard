"""Privacy-preserving member memory controls for the A1 dashboard."""
from __future__ import annotations

import hashlib
import json

from prime_ai.member_preferences import DIALECTS, _INTERESTS, valid_interests, valid_preferred_name

OPTIONS = {
    "response_length": ("", "short", "long"),
    "tone_preference": ("", "serious", "playful"),
    "arabic_dialect": ("", *dict.fromkeys(DIALECTS.values())),
    "language": ("", "Arabic", "English"),
    "emoji_usage": (-1, 0, 35),
}


class StaleProfile(ValueError):
    pass


def own_fields(prefs):
    prefs = prefs if isinstance(prefs, dict) else {}
    name = valid_preferred_name(prefs.get("preferred_name"))
    fields = {
        "preferred_name": name,
        "preferred_name_public": bool(name and prefs.get("preferred_name_public") is True),
        "interests": valid_interests(prefs.get("interests")),
    }
    for key, choices in OPTIONS.items():
        value = prefs.get(key)
        fields[key] = value if type(value) is type(choices[0]) and value in choices else choices[0]
    return fields


def revision(fields):
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate_fields(fields):
    if not isinstance(fields, dict) or set(fields) != set(own_fields({})):
        raise ValueError("حقول التفضيلات غير صالحة.")
    normalized = own_fields(fields)
    if normalized != fields or type(fields["preferred_name_public"]) is not bool:
        raise ValueError("تحقق من الاسم والتفضيلات والاهتمامات (10 كحد أقصى).")
    for key, choices in OPTIONS.items():
        if type(fields[key]) is not type(choices[0]):
            raise ValueError("نوع التفضيل غير صالح.")
    return normalized


def can_save(config):
    memory = config.get("memory", {})
    return all(memory.get(key, True) for key in ("enabled", "user_memory_enabled", "creation_enabled"))


def count_profile(stats, raw):
    stats["profiles"] += 1
    try:
        fields = own_fields(json.loads(raw))
    except (ValueError, TypeError):
        return
    stats["named"] += int(bool(fields["preferred_name"]))
    stats["interested"] += int(bool(fields["interests"]))
    stats["shared_names"] += int(fields["preferred_name_public"])


async def snapshot(guild_id, actor_id):
    import database
    import prime_ai_intelligence as intelligence
    import prime_ai_control as control

    await intelligence.ensure_schema()
    stats = dict(profiles=0, named=0, interested=0, shared_names=0)
    async with database.connect() as db:
        async with db.execute(
            "SELECT preferences_json FROM prime_ai_user_profiles WHERE guild_id=?",
            (int(guild_id),),
        ) as cursor:
            async for row in cursor:
                count_profile(stats, row[0])
    profile = await intelligence.load_user_profile(guild_id, actor_id)
    own = own_fields(profile.get("preferences"))
    config = (await control.get_control_settings(guild_id))["config"]
    return {"stats": stats, "profile": own, "revision": revision(own),
            "can_save": can_save(config), "interest_options": list(_INTERESTS),
            "dialect_options": list(OPTIONS["arabic_dialect"][1:])}


async def save(guild_id, actor_id, fields, expected_revision):
    import prime_ai_control as control
    import prime_ai_intelligence as intelligence
    from prime_ai.conversation import CONVERSATION_STATE

    fields = validate_fields(fields)
    store = CONVERSATION_STATE
    epoch = store.user_epoch(guild_id, actor_id)
    async with store.mutation_lock_for(guild_id, actor_id):
        current = own_fields((await intelligence.load_user_profile(guild_id, actor_id)).get("preferences"))
        if epoch != store.user_epoch(guild_id, actor_id) or expected_revision != revision(current):
            raise StaleProfile("تغيّرت ذاكرتك. حدّث الصفحة.")
        config = (await control.get_control_settings(guild_id))["config"]
        if not can_save(config):
            raise PermissionError("حفظ ذاكرة الأعضاء متوقف.")
        if current != fields:
            await intelligence.update_user_profile(guild_id, actor_id, preferences=fields)
    return await snapshot(guild_id, actor_id)
