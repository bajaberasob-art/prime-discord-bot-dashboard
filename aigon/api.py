"""Owner-published shop. A stale panel never authorizes a purchase."""
import logging
from aiohttp import web
import discord

from . import COLORS, store, treasury
from .color_names import catalog_color_names
from .market import check_gradient, check_role, gradients_available, color_priority_bounds, sync_color_positions
from .panel import activate_panel, is_shop_panel, panel_buttons_ready, publish
from .store import ShopError

log = logging.getLogger(__name__)


def text_channel(guild, raw):
    raw = str(raw or "")
    channel = guild.get_channel(int(raw)) if raw.isascii() and raw.isdecimal() and len(raw) <= 20 else None
    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
        raise ShopError("اختر قناة نصية في هذا السيرفر.")
    return channel


def check_channel(guild, channel):
    if not guild.me:
        raise ShopError("البوت غير جاهز داخل السيرفر.")
    perms = channel.permissions_for(guild.me)
    if not (perms.view_channel and perms.read_message_history and perms.send_messages and perms.embed_links
            and perms.attach_files and guild.me.guild_permissions.manage_roles):
        raise ShopError("تحقق من عرض القناة وقراءة سجل الرسائل والإرسال وإرفاق الصور والإمبد وإدارة الرتب.")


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
        data = await store.shop(guild.id)
        return web.json_response(dict(data, colors=COLORS, color_names=catalog_color_names(data["items"]),
                                      gradients=gradients_available(guild)))

    @routes.get(url + "/panel-status")
    async def panel_status(request):
        guild = await scope(request, False)
        data = await store.shop(guild.id)
        if not data["revision"]:
            return web.json_response({"state": "not_configured", "message":
                "لا توجد إعدادات قابلة للاستعادة تلقائيًا. استعد النسخة الاحتياطية إن توفرت، أو راجع أسعار الكتالوج ثم اعتمد رابط اللوحة القديمة بخيار استعادة اللوحة."})
        if not data["message"] or not data["channel"]:
            return web.json_response({"state": "unpublished", "message": "لا توجد لوحة معتمدة."})
        try:
            channel = text_channel(guild, data["channel"])
            message = await channel.fetch_message(int(data["message"]))
            if not guild.me or not is_shop_panel(message, guild.me.id):
                return web.json_response({"state": "invalid", "message": "الرسالة المسجلة ليست لوحة AIGON."})
            ready = panel_buttons_ready(message)
            return web.json_response({"state": "active" if ready else "needs_repair",
                                      "message": "اللوحة معتمدة وأزرارها موجودة." if ready else "اللوحة معتمدة لكن أزرارها تحتاج إصلاحًا."})
        except (ShopError, discord.NotFound):
            return web.json_response({"state": "missing", "message": "اللوحة أو القناة غير موجودة. اعتمد لوحة موجودة أو انشر من جديد."})
        except discord.HTTPException:
            return web.json_response({"state": "unavailable", "message": "تعذر فحص اللوحة من Discord. تحقق من صلاحيات القناة."})

    @routes.get(url + "/treasury")
    async def treasury_status(request):
        guild = await scope(request, False)
        missions = [dict(row, id=str(row["id"])) for row in await treasury.missions(guild.id)]
        return web.json_response({"balance": await treasury.balance(guild.id), "missions": missions})

    @routes.get(url + "/analytics")
    async def analytics(request):
        guild = await scope(request, False)
        return web.json_response(await store.analytics(guild.id))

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
        created = False
        cog = economy()
        market = cog.market
        try:
            if not isinstance(body, dict) or body.get("action") not in ("save", "publish", "stop", "repair", "recover"):
                raise ShopError("اختر الحفظ أو النشر أو الإصلاح أو الإيقاف.")
            async with market.locks[guild.id]:
                old = await store.shop(guild.id)
                if old["revision"] != body.get("revision"):
                    raise ShopError("تغيّرت اللوحة. أعد التحميل.")
                stop = body["action"] == "stop"
                repair = body["action"] == "repair"
                recover = body["action"] == "recover"
                if recover and old["revision"]:
                    raise ShopError("الإعدادات موجودة. استخدم إصلاح اللوحة دون استبدال الكتالوج.")
                if not old["revision"] and not repair:
                    if stop:
                        raise ShopError("لا توجد لوحة معتمدة لإيقافها.")
                    if body.get("confirm_catalog") is not True:
                        raise ShopError("راجع جميع الأسعار والشروط ثم أكد اعتماد الكتالوج. لن نستبدل أسعارًا مفقودة تلقائيًا.")
                if recover and not body.get("message"):
                    raise ShopError("أدخل رابط أو معرّف رسالة اللوحة الأصلية.")
                items = old["items"] if stop or repair else body.get("items")
                anchor = old["color_anchor"] if stop or repair else body.get("color_anchor", old["color_anchor"])
                ceiling = old.get("color_ceiling", "") if stop or repair else body.get("color_ceiling", old.get("color_ceiling", ""))
                if not isinstance(anchor, str) or not isinstance(ceiling, str):
                    raise ShopError("اختر رتبة أولوية صالحة.")
                if anchor and ceiling:
                    raise ShopError("اختر وضعًا واحدًا لترتيب الألوان.")
                if not stop and not repair and (anchor or ceiling):
                    await color_priority_bounds(guild, ceiling or anchor, await store.roles(guild.id), upper=bool(ceiling))
                store.validate(items)
                panel = (None, None) if stop else None
                if not stop and not repair:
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
                    channel = text_channel(guild, body.get("channel"))
                    check_channel(guild, channel)
                    if not any(rule["enabled"] for rule in items.values()):
                        raise ShopError("فعّل منتجًا واحدًا على الأقل قبل النشر.")
                    if old["message"] and old["channel"] == str(channel.id):
                        try:
                            existing = await channel.fetch_message(int(old["message"]))
                        except discord.NotFound:
                            existing = None
                        if (existing is not None and str(existing.id) == old["message"]
                                and is_shop_panel(existing, guild.me.id)):
                            message = existing
                    if message is None:
                        message = await publish(channel)
                        created = True
                    panel = channel.id, message.id
                elif repair or recover:
                    if repair and not old["revision"]:
                        raise ShopError("استعد إعدادات المتجر أولًا. للمتجر الجديد، راجع الأسعار واحفظ الكتالوج قبل اعتماد لوحة قديمة.")
                    if not any(rule["enabled"] for rule in items.values()):
                        raise ShopError("فعّل منتجًا واحدًا على الأقل قبل اعتماد اللوحة.")
                    if recover:
                        for rule in items.values():
                            if rule["enabled"]:
                                check_gradient(guild, rule)
                    channel = text_channel(guild, body.get("channel") if body.get("message") else old["channel"])
                    check_channel(guild, channel)
                    raw = str(body.get("message") or old["message"])
                    if not raw.isascii() or not raw.isdecimal() or not 1 <= len(raw) <= 20:
                        raise ShopError("أدخل معرّف رسالة لوحة AIGON الموجودة.")
                    try:
                        message = await channel.fetch_message(int(raw))
                    except discord.NotFound:
                        raise ShopError("لم نجد هذه الرسالة. تحقق من القناة ومعرّف اللوحة.") from None
                    if str(message.id) != raw or not is_shop_panel(message, guild.me.id):
                        raise ShopError("هذه الرسالة ليست لوحة AIGON أصلية من البوت.")
                    panel = channel.id, message.id
                try:
                    await store.save(guild.id, guild.owner_id, body["revision"], items, panel=panel, color_anchor=anchor, color_ceiling=ceiling)
                except Exception:
                    if created:
                        try:
                            await message.delete()
                        except discord.HTTPException:
                            log.warning("AIGON orphan draft guild=%s message=%s", guild.id, message.id)
                    raise

                current = await store.shop(guild.id)
                warning = ""
                color_sync = None
                if not stop and not repair and ceiling:
                    try:
                        count, failed = await sync_color_positions(guild, ceiling, await store.roles(guild.id))
                        color_sync = {"count": count, "failed": failed}
                        if failed:
                            warning = f"حُفظ الحد الأعلى، لكن تعذر ترتيب {len(failed)} من رتب الألوان: {'، '.join(failed[:5])}. أعد الحفظ للمحاولة."
                    except (ShopError, discord.HTTPException):
                        log.exception("AIGON upper limit sync failed guild=%s", guild.id)
                        warning = "حُفظ الحد الأعلى لكن تعذر تطبيقه على الرتب الحالية. أعد الحفظ بعد مراجعة ترتيب الرتب."
                ready = None
                durable = True
                # Save catalog changes as well as publication, revocation and repair.
                persist = getattr(getattr(cog, "bot", None), "persist_guild_restore", None)
                if persist is not None:
                    try:
                        await persist()
                    except Exception:
                        durable = False
                        log.exception("AIGON durable panel snapshot failed guild=%s", guild.id)
                        warning += " حُفظت التغييرات محليًا لكن تعذر حفظ النسخة الدائمة؛ أعد الحفظ/الإصلاح قبل إعادة التشغيل."
                if message and not durable:
                    ready = False
                    warning += " لم تُفعّل اللوحة الجديدة قبل تأكيد النسخة الدائمة."
                elif message:
                    if current["message"] != str(message.id) or current["channel"] != str(panel[0]):
                        raise ShopError("تغيرت هوية اللوحة أثناء الحفظ. أعد تحميل المتجر.")
                    try:
                        await activate_panel(message)
                        ready = True
                    except discord.HTTPException:
                        log.exception("AIGON panel activation failed guild=%s message=%s", guild.id, message.id)
                        ready = False
                        warning += " حُفظت اللوحة لكن تعذر تفعيل أزرارها. استخدم إصلاح اللوحة."
                if durable and panel is not None and old["message"] and old["message"] != current["message"]:
                    previous = guild.get_channel(int(old["channel"]))
                    if previous:
                        try:
                            await previous.get_partial_message(int(old["message"])).edit(view=None)
                        except discord.HTTPException:
                            pass  # old message ID already fails the server-side check
                return web.json_response(dict(current, color_names=catalog_color_names(current["items"]),
                                              panel_ready=ready, reused=bool(message and not created),
                                              warning=warning.strip(), color_sync=color_sync))
        except ShopError as exc:
            return web.json_response({"error": "market", "message": str(exc)}, status=400)
        except discord.HTTPException:
            return web.json_response({"error":"discord","message":"تعذّر تنفيذ الطلب في Discord. تحقق من ترتيب الرتب والقناة وصلاحيات البوت."}, status=502)

