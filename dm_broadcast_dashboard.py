"""Dashboard controls for opt-in private announcements."""

import re
import uuid
from urllib.parse import urlsplit

from aiohttp import web
import discord

from cogs.dm_broadcast import subscription_view
import dm_broadcast as store
from server_command_access import administrator


def snowflake(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{15,19}", value) or not 0 < int(value) < 2**63:
        raise ValueError("معرّف ديسكورد غير صالح.")
    return int(value)


def selected_recipients(body):
    raw = body.get("recipient_ids")
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError("أضف معرّف عضو واحد على الأقل أو اختر كل المشتركين.")
    return list(dict.fromkeys(snowflake(item) for item in raw))


def channel_for(guild, value, *required_permissions):
    channel = guild.get_channel(snowflake(value))
    if not isinstance(channel, discord.TextChannel):
        raise ValueError("اختر قناة نصية موجودة في هذا السيرفر.")
    if not guild.me or any(not getattr(channel.permissions_for(guild.me), key) for key in required_permissions):
        raise ValueError("صلاحيات البوت غير كافية في القناة المحددة.")
    return channel


def announcement(body):
    title, message = body.get("title"), body.get("body")
    if not isinstance(title, str) or not isinstance(message, str):
        raise ValueError("أدخل عنوان الرسالة ونصها.")
    title, message = title.strip(), message.strip()
    if not title or len(title) > 120 or not message or len(message) > 4000:
        raise ValueError("اكتب عنوانًا حتى 120 حرفًا ونصًا حتى 4000 حرف.")
    key = body.get("request_id")
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f-]{36}", key):
        raise ValueError("أعد فتح الصفحة لتجديد معرّف الطلب.")
    return f"dashboard:{uuid.UUID(key)}", title, message


def announcement_appearance(body):
    raw = body.get("appearance", {})
    if not isinstance(raw, dict):
        raise ValueError("تنسيق الإعلان غير صالح.")
    color = raw.get("color", "gold")
    if not isinstance(color, str) or color not in store.ANNOUNCEMENT_COLORS:
        raise ValueError("اختر لونًا من الألوان المتاحة.")
    image = raw.get("image_url", "")
    if not isinstance(image, str):
        raise ValueError("رابط الصورة غير صالح.")
    image = image.strip()
    if image:
        try:
            parts = urlsplit(image)
            if (len(image) > 512 or parts.scheme != "https" or not parts.hostname
                    or parts.username or parts.password or any(ch.isspace() for ch in image)):
                raise ValueError
        except ValueError:
            raise ValueError("استخدم رابط صورة HTTPS مباشرًا وصالحًا.") from None
    return {"color": color, "image_url": image}


async def context(req, *, write=False):
    import web_server as ws

    session, guild = await ws.authorize(req, write=write, management_tier="admin")
    if not (not write and session.get("_local_dev")):
        actor = await ws.resolve_dashboard_member(guild, int(session["id"]))
        if not administrator(guild, actor):
            raise web.HTTPForbidden(text="البث بالخاص يتطلب صلاحية Administrator.")
    cog = ws.bot_ref.get_cog("DMBroadcast") if ws.bot_ref else None
    if cog is None:
        raise web.HTTPServiceUnavailable(text="وحدة البث بالخاص غير متاحة.")
    return ws, session, guild


async def api_get(req):
    ws, _, guild = await context(req)
    cog = ws.bot_ref.get_cog("DMBroadcast")
    return web.json_response({
        **await store.dashboard(guild.id),
        "server_name": guild.name,
        "server_icon": str(guild.icon.url) if guild.icon else "",
        "worker_ready": bool(ws.bot_ref.is_ready() and cog.worker.is_running()),
        "channels": [{"id": str(channel.id), "name": channel.name} for channel in guild.text_channels],
    })


async def read_body(ws, req):
    body = await ws.read_json_body(req)
    if not isinstance(body, dict):
        raise ValueError("صيغة الطلب غير صالحة.")
    return body


async def api_send(req):
    ws, session, guild = await context(req, write=True)
    try:
        body = await read_body(ws, req)
        key, title, message = announcement(body)
        appearance = announcement_appearance(body)
        test_only = body.get("test_only", False)
        if not isinstance(test_only, bool):
            raise ValueError("نوع الإرسال غير صالح.")
        if test_only and body.get("recipient_ids") is not None:
            raise ValueError("الإرسال التجريبي مخصص لحسابك فقط.")
        appearance["test"] = test_only
        campaign_id = await store.enqueue(
            guild.id, key, int(session["id"]), title, message,
            recipient_ids=selected_recipients(body), appearance=appearance,
            dashboard_test=test_only, require_delivery=True,
        )
        counts = await store.campaign_counts(guild.id, campaign_id)
        if not counts["total"]:
            raise ValueError("لا يوجد مستلمون مؤهلون لهذه الحملة.")
    except ValueError as error:
        return web.json_response({"message": str(error)}, status=400)
    return web.json_response({"campaign_id": campaign_id, **counts}, status=202)


async def api_source(req):
    ws, _, guild = await context(req, write=True)
    try:
        body = await read_body(ws, req)
        channel_id = body.get("channel_id")
        if channel_id is None:
            await store.set_source(guild.id, None)
        else:
            if body.get("audience") != "all_members":
                raise ValueError("حدّث صفحة البث لحفظ التحويل لكل أعضاء السيرفر.")
            channel = channel_for(guild, channel_id, "view_channel")
            await store.set_source(guild.id, channel.id)
    except ValueError as error:
        return web.json_response({"message": str(error)}, status=400)
    return web.json_response({"ok": True})


async def api_invitation(req):
    ws, _, guild = await context(req, write=True)
    try:
        body = await read_body(ws, req)
        channel = channel_for(guild, body.get("channel_id"), "view_channel", "send_messages")
        message = await channel.send(
            "**إعلانات السيرفر بالخاص**\nاضغط «اشترك في الإعلانات» إذا ودّك توصلك إعلانات الإدارة "
            "برسالة خاصة. تقدر توقفها من لوحة الاشتراك هنا.",
            view=subscription_view(guild.id, invitation=True),
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except ValueError as error:
        return web.json_response({"message": str(error)}, status=400)
    except discord.HTTPException:
        return web.json_response({"message": "تعذر تأكيد نشر لوحة الاشتراك في القناة."}, status=502)
    return web.json_response({"url": message.jump_url}, status=201)


async def api_cancel(req):
    _, _, guild = await context(req, write=True)
    campaign_id = req.match_info["campaign_id"]
    if not re.fullmatch(r"[0-9]{1,18}", campaign_id):
        raise web.HTTPNotFound()
    cancelled = await store.cancel_pending(guild.id, int(campaign_id))
    return web.json_response({"cancelled": cancelled})


def register_routes(routes):
    base = "/api/guild/{guild_id}/dm-broadcast"
    routes.get(base)(api_get)
    routes.post(f"{base}/send")(api_send)
    routes.post(f"{base}/source")(api_source)
    routes.post(f"{base}/invitation")(api_invitation)
    routes.post(f"{base}/{{campaign_id}}/cancel")(api_cancel)
