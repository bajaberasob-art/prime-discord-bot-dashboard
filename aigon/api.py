"""Owner-published shop. A stale panel never authorizes a purchase."""
from aiohttp import web
import discord

from . import COLORS, store, treasury
from .market import check_gradient, check_role, gradients_available
from .panel import publish
from .store import ShopError


def register(routes, authorize, read_body, economy):
    url = "/api/guild/{guild_id}/economy/market"

    async def scope(request, write):
        session, guild = await authorize(request, write=write)
        if int(session["id"]) != guild.owner_id:
            raise web.HTTPForbidden()
        if not economy():
            raise web.HTTPServiceUnavailable()
        return guild

    @routes.get(url)
    async def read(request):
        guild = await scope(request, False)
        return web.json_response(dict(**await store.shop(guild.id), colors=COLORS, gradients=gradients_available(guild)))

    @routes.get(url + "/treasury")
    async def treasury_status(request):
        guild = await scope(request, False)
        missions = [dict(row, id=str(row["id"])) for row in await treasury.missions(guild.id)]
        return web.json_response({"balance": await treasury.balance(guild.id), "missions": missions})

    @routes.get(url + "/orders")
    async def orders(request):
        guild = await scope(request, False)
        try:
            entries = await store.history(guild.id, request.query.get("status", "all"))
        except ShopError as exc:
            return web.json_response({"error": "market", "message": str(exc)}, status=400)
        for entry in entries:
            member = guild.get_member(int(entry["buyer"]))
            entry["member_name"] = member.display_name if member else ""
            if entry["role"]:
                role = guild.get_role(int(entry["role"]))
                entry["role_name"] = role.name if role else ""
        return web.json_response({"orders": entries})

    @routes.post(url)
    async def update(request):
        guild = await scope(request, True)
        body = await read_body(request)
        message = None
        market = economy().market
        try:
            if not isinstance(body, dict) or body.get("action") not in ("save", "publish", "stop"):
                raise ShopError("اختر الحفظ أو النشر أو الإيقاف.")
            async with market.locks[guild.id]:
                old = await store.shop(guild.id)
                if old["revision"] != body.get("revision"):
                    raise ShopError("تغيّرت اللوحة. أعد التحميل.")
                stop = body["action"] == "stop"
                items = old["items"] if stop else body.get("items")
                store.validate(items)
                panel = (None, None) if stop else None
                if not stop:
                    assigned = set((await store.roles(guild.id)).values())
                    for key, rule in items.items():
                        required_role = rule.get("requires_role")
                        if rule["enabled"] and required_role and not guild.get_role(int(required_role)):
                            raise ShopError("رتبة الوصول غير موجودة في السيرفر.")
                        if rule["enabled"] and required_role and int(required_role) in assigned:
                            raise ShopError("اختر رتبة وصول مستقلة عن رتب الألوان والرتب الشخصية.")
                        if key.startswith("r") and rule["enabled"]:
                            if int(key[1:]) in assigned:
                                raise ShopError("اختر رتبة مستقلة عن الألوان والرتب الشخصية.")
                            await check_role(guild, guild.get_role(int(key[1:])))
                if body["action"] == "publish":
                    for rule in items.values():
                        if rule["enabled"]:
                            check_gradient(guild, rule)
                    raw = str(body.get("channel", ""))
                    channel = guild.get_channel(int(raw)) if raw.isdecimal() and len(raw) <= 20 else None
                    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
                        raise ShopError("اختر قناة نصية في هذا السيرفر.")
                    perms = channel.permissions_for(guild.me)
                    if not (perms.view_channel and perms.send_messages and perms.embed_links
                            and perms.attach_files and guild.me.guild_permissions.manage_roles):
                        raise ShopError("تحقق من إرسال الرسائل والصور والإمبد وإدارة الرتب.")
                    if not any(rule["enabled"] for rule in items.values()):
                        raise ShopError("فعّل منتجًا واحدًا على الأقل قبل النشر.")
                    message = await publish(channel)
                    panel = channel.id, message.id
                try:
                    await store.save(guild.id, guild.owner_id, body["revision"], items, panel=panel)
                except Exception:
                    if message:
                        await message.delete()
                    raise
                if panel and old["message"]:
                    previous = guild.get_channel(int(old["channel"]))
                    if previous:
                        try:
                            await previous.get_partial_message(int(old["message"])).edit(view=None)
                        except discord.HTTPException:
                            pass  # old message ID already fails the server-side check
                return web.json_response(await store.shop(guild.id))
        except ShopError as exc:
            return web.json_response({"error": "market", "message": str(exc)}, status=400)
        except discord.HTTPException:
            return web.json_response({"error":"discord","message":"تعذّر النشر. تحقق من القناة وصلاحيات البوت."}, status=502)
