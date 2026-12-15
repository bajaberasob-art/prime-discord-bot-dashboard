"""Applicant chooses from offered interview slots. One booking per offer."""

import discord
from datetime import datetime, timedelta
from .automation import ADEN
from .store import require, number, transaction, clean
import community_applications_store as apps


def moment(raw):
    start = datetime.fromisoformat(raw)
    if start.tzinfo is None:
        start = start.replace(tzinfo=ADEN)
    else:
        start = start.astimezone(ADEN)
    require(
        datetime.now(ADEN) < start < datetime.now(ADEN) + timedelta(days=45),
        "الموعد خارج الفترة المتاحة",
    )
    return start


async def interview(i, op, arg):
    g = i.guild
    key, _, value = arg.partition(" ")
    key = number(key)
    app = await apps.get_community_application(g.id, key)
    admin = i.user.guild_permissions.administrator
    require(app and (admin or int(app["user_id"]) == i.user.id), "الطلب غير متاح")
    if op == "تقييم":
        require(admin)
        score, _, comment = value.partition(" ")
        await apps.record_application_audit(
            g.id,
            key,
            i.user.id,
            "interview_assessment",
            {"score": number(score, 5), "note": clean(comment, 100)},
        )
        return "سُجّل التقييم في سجل الطلب"
    require(app["status"] in ("pending", "reviewing"), "المراجعة مغلقة")
    target = g.get_member(int(app["user_id"]))
    require(target, "المتقدم غير موجود")
    if op == "عرض":
        require(admin)
        slots = [moment(x).isoformat() for x in value.split()]
        require(1 <= len(slots) <= 5)
        async with transaction(g.id, True) as s:
            require(not await s.get("booking", key), "المقابلة محجوزة")
            await s.put("offer", key, {"by": str(i.user.id), "slots": slots})
        return "المواعيد متاحة للمتقدم عبر مواعيدي"
    async with transaction(g.id, True) as s:
        offer = await s.get("offer", key)
        if op == "حجز":
            require(target.id == i.user.id and offer, "لا يوجد عرض")
            assigned = g.get_member(int(offer["by"]))
            require(assigned and assigned.guild_permissions.administrator)
            start = moment(offer["slots"][number(value, len(offer["slots"])) - 1])
        else:
            require(admin)
            assigned = i.user
            start = moment(value)
        require(not await s.get("booking", key), "المقابلة محجوزة")
        await s.put("booking", key, int(start.timestamp()) + 5400)
    room = None
    try:
        allow = discord.PermissionOverwrite(view_channel=True, connect=True)
        room = await g.create_voice_channel(
            f"مقابلة-{key}",
            overwrites={
                g.default_role: discord.PermissionOverwrite(
                    view_channel=False, connect=False
                ),
                g.me: allow,
                assigned: allow,
                target: allow,
            },
            reason="PRIME interview",
        )
        async with transaction(g.id, True) as s:
            await s.put("room", room.id, int(start.timestamp()) + 5400)
        await apps.schedule_application_interview(
            g.id, key, start.isoformat(), assigned.id, room.mention
        )
    except Exception:
        async with transaction(g.id, True) as s:
            await s.drop("booking", key)
        if room:
            await room.delete(reason="Interview scheduling failed")
        raise
    async with transaction(g.id, True) as s:
        await s.drop("offer", key)
    return f"تم حجز {room.mention} · {start.isoformat()}"
