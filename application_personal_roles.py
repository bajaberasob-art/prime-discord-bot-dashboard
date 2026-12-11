"""Provision cosmetic personal roles only after a review is claimed."""
from __future__ import annotations

import re
import unicodedata

import discord


def validate_personal_role(answers):
    from community_applications_store import ApplicationStoreError
    name = str(answers.get("personal_role_name") or "").strip()
    color = str(answers.get("personal_role_color") or "").strip()
    if not 1 <= len(name) <= 60 or any(unicodedata.category(ch).startswith("C") for ch in name) or "@" in name or name.casefold().startswith("prime-pending-"):
        raise ApplicationStoreError("اكتب اسم رتبة من 1 إلى 60 حرفاً دون منشن أو رموز تحكم.")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ApplicationStoreError("اكتب اللون بصيغة HEX مثل #5865F2.")
    return name, int(color[1:], 16)


def safe_sale_role(role, bot_member):
    from application_role_expiry import safe_subscription_role
    if not safe_subscription_role(role, bot_member):
        return False
    # Do not sell administrative, moderation, or other elevated permissions.
    allowed = {
        "view_channel", "read_messages", "send_messages", "send_messages_in_threads",
        "read_message_history", "embed_links", "attach_files", "add_reactions",
        "use_external_emojis", "external_emojis", "use_external_stickers", "external_stickers",
        "connect", "speak", "stream", "use_voice_activation", "use_soundboard",
        "use_external_sounds", "use_application_commands", "use_embedded_activities",
        "send_voice_messages", "send_polls", "use_external_apps", "change_nickname",
    }
    return all(not enabled or key in allowed for key, enabled in role.permissions)


async def provision_personal_role(guild, application, reviewer_id):
    from community_applications_store import ApplicationStoreError, get_community_application, record_personal_role
    application = await get_community_application(guild.id, application["id"])
    if not application or application["status"] != "reviewing" or int(application["reviewed_by"]) != int(reviewer_id) or application["service_kind_snapshot"] != "personal_role":
        raise ApplicationStoreError("الطلب لم يعد تحت مراجعتك.")
    name, color = validate_personal_role(application["answers"])
    bot_member = guild.me
    if bot_member is None or not bot_member.guild_permissions.manage_roles:
        raise ApplicationStoreError("يحتاج PRIME إلى صلاحية إدارة الرتب.")
    member = guild.get_member(int(application["user_id"]))
    if member is None:
        member = await guild.fetch_member(int(application["user_id"]))
    role_id = application.get("personal_role_id")
    if role_id:
        role = guild.get_role(int(role_id))
        if role is None:
            roles = await guild.fetch_roles()
            role = discord.utils.get(roles, id=int(role_id))
        if role is None:
            raise ApplicationStoreError("الرتبة المسجلة حُذفت؛ راجع الطلب يدوياً قبل إعادة المحاولة.")
    else:
        marker = f"prime-pending-{application['id']}"
        if any(role.name == marker for role in await guild.fetch_roles()):
            raise ApplicationStoreError("توجد رتبة مؤقتة من محاولة سابقة؛ افحص سجل الرتب قبل إعادة المحاولة.")
        role = await guild.create_role(
            name=marker, permissions=discord.Permissions.none(), colour=discord.Colour(color),
            hoist=False, mentionable=False, reason=f"PRIME personal role request #{application['id']}",
        )
        try:
            if not await record_personal_role(guild.id, application["id"], reviewer_id, role.id):
                raise ApplicationStoreError("تغيرت حالة الطلب أثناء إنشاء الرتبة.")
        except Exception:
            # Keep an identifiable temporary role on ambiguous database failure.
            # Never adopt or delete an unverified role on retry.
            raise
    if role.is_default() or role.managed or role >= bot_member.top_role or role.permissions.value or role.mentionable or any(m.id != member.id for m in role.members):
        raise ApplicationStoreError("الرتبة الشخصية لم تعد رتبة تجميلية آمنة؛ راجعها يدوياً.")
    role = await role.edit(name=name, colour=discord.Colour(color), reason=f"PRIME personal role #{application['id']}")
    return role, member
