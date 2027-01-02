"""Delivery of cosmetic products without replacing unrelated member roles."""
import asyncio
import logging
import secrets
from collections import defaultdict

import discord

import database
from application_personal_roles import safe_sale_role, validate_personal_role
from . import store
from .color_names import color_role_name
from .store import ShopError

log = logging.getLogger(__name__)


def label(guild, key, rule=None):
    if key == "personal":
        return "رتبة شخصية"
    if key.startswith("r"):
        return getattr(guild.get_role(int(key[1:])), "name", "رتبة غير متاحة")
    primary = store.color_code(key, rule)
    secondary = (rule or {}).get("secondary_hex")
    return f"لون {key} · {primary}" + (f" / {secondary}" if secondary else "")


async def check_role(guild, role):
    if (not safe_sale_role(role, guild.me) or role.permissions.value or role.mentionable
            or any(channel.overwrites_for(role).pair()[0].value for channel in guild.channels)):
        raise ShopError("اختر رتبة تجميلية دون صلاحيات أو سماح خاص بالقنوات وتحت رتبة البوت.")
    settings = (await database.get_guild_settings(guild.id))["settings"]
    protected = [*settings.get("management_role_ids", {}).values(),
                 *settings.get("economy_support_role_ids", [])]
    if str(role.id) in map(str, protected):
        raise ShopError("لا يمكن بيع رتبة إدارة أو دعم.")


async def color_priority_bounds(guild, raw_anchor, bindings, *, fresh=None, upper=False):
    """Upper bounds follow Discord bot hierarchy; retain legacy lower-anchor policy."""
    anchor_id = store.validate_color_anchor(raw_anchor)
    if not anchor_id:
        return None, None
    if not guild.me or not guild.me.guild_permissions.manage_roles:
        raise ShopError("يحتاج البوت صلاحية إدارة الرتب لترتيب الألوان.")
    roles = fresh if fresh is not None else await guild.fetch_roles()
    by_id = {role.id: role for role in roles}
    anchor = by_id.get(anchor_id)
    if not anchor or anchor.is_default() or (anchor.managed and not upper) or anchor_id in bindings.values():
        raise ShopError("اختر رتبة عادية مستقلة عن رتب المتجر لترتيب الألوان.")
    bot_top = by_id.get(guild.me.top_role.id)
    if not bot_top:
        raise ShopError("تعذر تحديد رتبة البوت. راجع ترتيب الرتب.")
    if upper:
        if anchor > bot_top or anchor.position > bot_top.position:
            raise ShopError("الحد الأعلى لا يمكن أن يتجاوز أعلى رتبة للبوت في Discord. ارفع رتبة البوت أولًا.")
        return anchor, anchor
    settings = (await database.get_guild_settings(guild.id))["settings"]
    protected = {str(rid) for rid in [*settings.get("management_role_ids", {}).values(),
                                      *settings.get("economy_support_role_ids", [])]}
    staff_flags = {"administrator", "kick_members", "ban_members", "moderate_members",
                   "mute_members", "deafen_members", "move_members", "view_audit_log",
                   "mention_everyone"}
    staff = [role for role in roles if not role.is_default() and (
        str(role.id) in protected or any(enabled and (flag in staff_flags or flag.startswith("manage_"))
                                        for flag, enabled in role.permissions))]
    ceiling = min([bot_top, *staff])
    if anchor >= ceiling or anchor.position >= ceiling.position:
        raise ShopError("رتبة الأولوية يجب أن تكون تحت رتبة البوت وجميع رتب الإدارة والدعم.")
    return anchor, ceiling


async def prioritize_color(guild, role, raw_anchor, bindings):
    if not raw_anchor:
        return role
    fresh = await guild.fetch_roles()
    anchor, ceiling = await color_priority_bounds(guild, raw_anchor, bindings, fresh=fresh)
    role = discord.utils.get(fresh, id=role.id)
    if not role:
        raise ShopError("رتبة اللون غير موجودة في Discord.")
    await check_role(guild, role)
    # Discord shifts intervening roles when moving a role. Moving up to the
    # anchor's old position places the colour above it without crossing staff.
    if anchor < role < ceiling and anchor.position < role.position < ceiling.position:
        return role
    if role <= anchor:
        target = anchor.position
    elif role >= ceiling:
        target = ceiling.position
    else:
        raise ShopError("ترتيب الرتب متداخل. افصل رتبة الأولوية عن الرتب المحمية في Discord.")
    try:
        fresh = await guild.edit_role_positions(positions={role: target}, reason="AIGON color priority")
    except discord.HTTPException as exc:
        raise ShopError("تعذّر رفع رتبة اللون. راجع ترتيب الرتب وصلاحية إدارة الرتب في Discord.") from exc
    anchor, ceiling = await color_priority_bounds(guild, raw_anchor, bindings, fresh=fresh)
    updated = discord.utils.get(fresh, id=role.id)
    if not updated or not anchor < updated < ceiling:
        raise ShopError("لم يؤكد Discord ترتيب اللون. راجع تسلسل الرتب وصلاحيات البوت.")
    return updated


def color_in_upper_band(role, ceiling, fresh, bindings):
    """A purchased colour belongs to the contiguous block just below the cap."""
    color_ids = {rid for key, rid in bindings.items() if key.isdecimal()} | {role.id}
    return (role < ceiling and role.position < ceiling.position
            and not any(role < other < ceiling and other.id not in color_ids for other in fresh))


async def prioritize_color_upper(guild, role, raw_ceiling, bindings):
    fresh = await guild.fetch_roles()
    ceiling, _ = await color_priority_bounds(guild, raw_ceiling, bindings, fresh=fresh, upper=True)
    role = discord.utils.get(fresh, id=role.id)
    if not role:
        raise ShopError("رتبة اللون غير موجودة في Discord.")
    await check_role(guild, role)
    if color_in_upper_band(role, ceiling, fresh, bindings):
        return role
    # A single-role move normally shifts the intervening roles automatically.
    target = ceiling.position - 1 if role < ceiling else ceiling.position
    if target <= 0:
        raise ShopError("لا توجد مساحة كافية تحت الحد الأعلى لرتب الألوان.")
    try:
        await guild.edit_role_positions(positions={role: target}, reason="AIGON color upper limit")
        fresh = await guild.fetch_roles()
    except discord.HTTPException as exc:
        raise ShopError("تعذّر ترتيب رتبة اللون تحت الحد الأعلى. راجع صلاحية إدارة الرتب.") from exc
    ceiling, _ = await color_priority_bounds(guild, raw_ceiling, bindings, fresh=fresh, upper=True)
    updated = discord.utils.get(fresh, id=role.id)
    if updated and color_in_upper_band(updated, ceiling, fresh, bindings):
        return updated
    if not updated:
        raise ShopError("اختفت رتبة اللون أثناء الترتيب.")
    # Discord may leave a tie or a gap after a one-role PATCH. Rebuild the
    # affected interval from live hierarchy, preserving all other relative order.
    await check_role(guild, updated)
    ordered = sorted(fresh)
    top = discord.utils.get(ordered, id=guild.me.top_role.id)
    if updated >= top:
        raise ShopError("رتبة اللون أعلى من رتبة البوت.")
    before = ordered.index(updated)
    ordered.pop(before)
    after = ordered.index(ceiling)
    ordered.insert(after, updated)
    low, high = sorted((before, after))
    interval = ordered[low:high + 1]
    if low <= 0 or any(r >= top or r.is_default() for r in interval) or high >= top.position:
        raise ShopError("تعذر فصل الرتب المتداخلة بأمان. ارفع رتبة البوت فوق الحد المختار.")
    positions = {r: pos for pos, r in enumerate(interval, start=low)}
    try:
        await guild.edit_role_positions(positions=positions, reason="AIGON repair color order")
        fresh = await guild.fetch_roles()
    except discord.HTTPException as exc:
        raise ShopError(f"رفض Discord إعادة الترتيب ({exc.status}). راجع رتبة البوت وصلاحياته.") from exc
    ceiling, _ = await color_priority_bounds(guild, raw_ceiling, bindings, fresh=fresh, upper=True)
    updated = discord.utils.get(fresh, id=role.id)
    if not updated or not color_in_upper_band(updated, ceiling, fresh, bindings):
        log.warning("AIGON unconfirmed color guild=%s role=%s pos=%s ceiling=%s pos=%s",
                    guild.id, role.id, getattr(updated, "position", None), ceiling.id, ceiling.position)
        raise ShopError(f"لم يثبت اللون تحت {ceiling.name} بعد إعادة الترتيب.")
    return updated


async def sync_color_positions(guild, raw_ceiling, bindings):
    """Move existing bound colour roles, never ordinary or personal roles."""
    fresh = await guild.fetch_roles()
    await color_priority_bounds(guild, raw_ceiling, bindings, fresh=fresh, upper=True)
    updated, failed = 0, []
    for key, rid in bindings.items():
        if not key.isdecimal():
            continue
        role = discord.utils.get(fresh, id=rid)
        if not role:
            failed.append(f"لون {key} (الرتبة المسجلة غير موجودة في Discord، أعد اختياره من المقتنيات)")
            continue
        try:
            await prioritize_color_upper(guild, role, raw_ceiling, bindings)
            updated += 1
        except (ShopError, discord.HTTPException) as exc:
            log.warning("AIGON color sync failed guild=%s role=%s", guild.id, rid, exc_info=True)
            reason = str(exc) if isinstance(exc, ShopError) else f"Discord HTTP {exc.status}"
            failed.append(f"{role.name} ({reason})")
    return updated, failed


async def apply_color_priority(guild, role, shop, bindings):
    if shop.get("color_ceiling"):
        return await prioritize_color_upper(guild, role, shop["color_ceiling"], bindings)
    return await prioritize_color(guild, role, shop["color_anchor"], bindings)


def gradients_available(guild):
    return "ENHANCED_ROLE_COLORS" in getattr(guild, "features", ())


def check_gradient(guild, rule):
    if rule.get("secondary_hex") and not gradients_available(guild):
        raise ShopError("تدرّج ألوان الرتب يحتاج ميزة Enhanced Role Colors في Discord.")


def personal_palette(items, number):
    key = str(int(number))
    rule = items.get(key, {})
    if not rule.get("enabled") or rule.get("requires_role"):
        raise ShopError("اختر لونًا متاحًا للجميع لرتبتك الشخصية.")
    return rule


def personal_data(name, number, rule=None):
    if not number.isdecimal() or not 1 <= int(number) <= 999:
        raise ShopError("اختر رقم اللون من لوحة المتجر.")
    try:
        return validate_personal_role({"personal_role_name": name, "personal_role_color": store.color_code(str(int(number)), rule)})
    except ValueError as exc:
        raise ShopError(str(exc)) from exc


class Market:
    def __init__(self, persist=None):
        self.locks = defaultdict(asyncio.Lock)
        self.persist = persist

    async def checkpoint(self):
        """Capture committed orders/settings through the existing single writer."""
        if self.persist is not None:
            await self.persist()

    async def checkpoint_result(self, result):
        try:
            await self.checkpoint()
        except Exception:
            log.exception("AIGON completed locally but durable checkpoint failed")
            return result + "\n⚠️ تم التنفيذ محليًا، لكن النسخة الدائمة لم تتأكد بعد. لا تكرر العملية."
        return result

    async def resolve(self, guild, uid, key, roles, personal, rule=None):
        rule = rule or {}
        if key == "personal":
            rule = personal_palette((await store.shop(guild.id))["items"], personal[1])
        check_gradient(guild, rule)
        secondary = rule.get("secondary_hex")
        secondary_value = int(secondary[1:], 16) if secondary else None
        if not guild.me or not guild.me.guild_permissions.manage_roles:
            raise ShopError("يحتاج البوت صلاحية إدارة الرتب.")
        if key.startswith("r"):
            rid = int(key[1:])
            if rid in roles.values():
                raise ShopError("هذه الرتبة مخصصة للمتجر.")
            role = guild.get_role(rid)
            await check_role(guild, role)
            return role
        slot = f"p{uid}" if key == "personal" else key
        role = guild.get_role(roles.get(slot, 0))
        if not role and slot in roles:
            role = discord.utils.get(await guild.fetch_roles(), id=roles[slot])
        if role:
            await check_role(guild, role)
            if key.isdecimal():
                primary_value = int(store.color_code(key, rule)[1:], 16)
                current_secondary = getattr(getattr(role, "secondary_colour", None), "value", None)
                if role.colour.value != primary_value or current_secondary != secondary_value:
                    raise ShopError("تغيّر لون الرتبة في Discord. راجع الإدارة.")
                expected_name = color_role_name(key, rule)
                if role.name != expected_name:
                    try:
                        role = await role.edit(name=expected_name, reason="AIGON English color name")
                    except discord.HTTPException as exc:
                        raise ShopError("تعذّر تحديث اسم رتبة اللون. راجع صلاحية إدارة الرتب.") from exc
            return role
        if len(guild.roles) >= 250:
            raise ShopError("وصل السيرفر لحد الرتب.")
        if key == "personal":
            name, value = personal_data(*personal, rule)
            if any(name.casefold() == r.name.casefold() for r in guild.roles):
                raise ShopError("اسم الرتبة مستخدم، اختر اسمًا آخر.")
        else:
            name, value = color_role_name(key, rule), int(store.color_code(key, rule)[1:], 16)
        style = {"secondary_colour": discord.Colour(secondary_value)} if secondary is not None else {}
        role = await guild.create_role(name=name, colour=discord.Colour(value), permissions=discord.Permissions.none(),
                                       hoist=False, mentionable=False, reason=f"AIGON / {slot}", **style)
        await store.bind(guild.id, slot, role.id)
        return role

    async def checkout(self, guild, uid, oid, key, revision, cost, personal=None, *, payer=None, coupon=None):
        lock = self.locks[guild.id]
        if oid > 0 and lock.locked():
            raise ShopError("المتجر ينفذ عملية أخرى. جرّب بعد لحظات.")
        async with lock:
            if payer is not None:
                donor = await guild.fetch_member(payer)
                if payer == uid or donor.bot or donor.guild.id != guild.id or key == "personal":
                    raise ShopError("اختر عضوًا آخر ومنتجًا يقبل الإهداء.")
            member = await guild.fetch_member(uid)
            if member.bot or member.guild.id != guild.id:
                raise ShopError("هذا المتجر لأعضاء السيرفر فقط.")
            roles = await store.roles(guild.id)
            held = {r.id for r in member.roles}
            known = (int(key[1:]) if key.startswith("r") else
                     roles.get(f"p{uid}" if key == "personal" else key))
            shop = await store.shop(guild.id)
            rule = shop["items"].get(key, {})
            if key == "personal":
                if not personal:
                    raise ShopError("حدد اسم الرتبة ولونها.")
                palette_rule = personal_palette(shop["items"], personal[1])
                check_gradient(guild, palette_rule)
            else:
                check_gradient(guild, rule)
            renewing = (key.startswith("r") and rule.get("days") and known in held
                        and await store.lease(guild.id, uid, known))
            if known in held and (not renewing or payer is not None):
                if key.isdecimal() and payer is None:
                    if key not in await store.inventory(guild.id, uid):
                        raise ShopError("هذه الرتبة مفعلة لديك بالفعل.")
                    await store.quote(guild.id, uid, key, revision, {str(rid) for rid in held})
                    role = guild.get_role(known)
                    if not role:
                        raise ShopError("رتبة اللون غير موجودة في Discord.")
                    role = await self.resolve(guild, uid, key, roles, personal, rule)
                    await apply_color_priority(guild, role, shop, roles)
                    await self.remove_colors(member, roles, keep=known)
                    return f"تم تحديث لونك الحالي · {color_role_name(key, rule)} دون خصم."
                raise ShopError("هذه الرتبة مفعلة لديك بالفعل.")
            if key == "personal" and known and guild.get_role(known):
                raise ShopError("لديك رتبة شخصية مسجّلة. راجع الإدارة لاستعادتها.")
            await store.reserve(oid, guild.id, uid, key, revision, cost, {str(rid) for rid in held}, payer=payer, **({'coupon': coupon} if coupon else {}))
            if payer is not None and key.isdecimal():
                return await self.checkpoint_result(f"أُضيف اللون {key} إلى مقتنيات العضو. التكلفة {cost:,} AG.")
            try:
                role = await self.resolve(guild, uid, key, roles, personal, rule)
                if key.isdecimal() and (shop["color_anchor"] or shop.get("color_ceiling")):
                    role = await apply_color_priority(guild, role, shop, roles)
                await store.sending(oid, role.id, revision)
                # A crash after Discord delivery must restore the exact
                # reservation and role ID so reconciliation can settle once.
                await self.checkpoint()
            except Exception:
                await store.settle(oid, False)
                try:
                    await self.checkpoint()
                except Exception:
                    log.exception("AIGON refund checkpoint failed order=%s",oid)
                raise
            try:
                if not renewing:
                    await member.add_roles(role, reason=f"AIGON order {oid}")
            except (discord.Forbidden, discord.NotFound):
                await store.settle(oid, False)
                result=await self.checkpoint_result("رفض Discord التسليم. أُلغيت العملية وأُعيد أي مبلغ محجوز.")
                raise ShopError(result)
            # On a network timeout the request may have reached Discord. Reconcile
            # the persistent order against live membership before issuing a refund.
            expires = await store.settle(oid, True)
            action = "تم التجديد" if renewing else "تم التسليم"
            product_name = color_role_name(key, rule) if key.isdecimal() else label(guild, key, rule)
            text = f"{action} · {product_name} · {cost:,} AG"
            if expires:
                text += f"\nتنتهي المدة <t:{expires}:F>."
            if key.isdecimal() and payer is None:
                try:
                    await self.remove_colors(member, roles, keep=role.id)
                except (discord.HTTPException, ShopError):
                    text += "\nتعذرت إزالة لون سابق. راجع ترتيب الرتب."
            if not key.startswith("r") and any(r.colour.value and r > role for r in member.roles
                                               if r.id not in roles.values() or r.id == roles.get(f"p{uid}")):
                text += "\nقد يظهر لون رتبة أعلى. يمكن للإدارة تعديل ترتيب رتب الألوان."
            return await self.checkpoint_result(text)

    async def edit_personal(self, guild, user_id, name, number, *, icon=None):
        """Only the owner's recorded cosmetic role can be edited here."""
        async with self.locks[guild.id]:
            rid = (await store.roles(guild.id)).get(f"p{user_id}")
            if not rid or "personal" not in await store.inventory(guild.id, user_id):
                raise ShopError("ما عندك رتبة شخصية مسجّلة.")
            member = await guild.fetch_member(user_id)
            role = discord.utils.get(member.roles, id=rid)
            if member.bot or not role:
                raise ShopError("رتبتك الشخصية غير مفعلة. راجع الإدارة.")
            await check_role(guild, role)
            data = await store.shop(guild.id)
            if not data["items"].get("personal", {}).get("enabled"):
                raise ShopError("إدارة الرتب الشخصية متوقفة في السيرفر.")
            rule = personal_palette(data["items"], number)
            check_gradient(guild, rule)
            name, primary = personal_data(name, number, rule)
            if any(other.id != role.id and name.casefold() == other.name.casefold() for other in guild.roles):
                raise ShopError("اسم الرتبة مستخدم، اختر اسمًا آخر.")
            secondary = rule.get("secondary_hex")
            style = {}
            if gradients_available(guild):
                style["secondary_colour"] = discord.Colour(int(secondary[1:], 16)) if secondary else None
            if icon is not None:
                if "ROLE_ICONS" not in getattr(guild,"features",()):
                    raise ShopError("أيقونات الرتب غير متاحة في هذا السيرفر.")
                import unicodedata
                icon = icon.strip()
                if icon == '-':
                    icon = ''
                if icon and (len(icon)>16 or not any(unicodedata.category(c)=="So" for c in icon)
                             or any(unicodedata.category(c) not in ("So","Sk","Mn","Cf") for c in icon)):
                    raise ShopError("اختر إيموجي Unicode واحدًا، أو اتركه فارغًا لإزالة الأيقونة.")
                style["display_icon"] = icon or None
            await role.edit(name=name, colour=discord.Colour(primary), reason=f"AIGON cosmetic edit by {user_id}", **style)
            return "تحدّث اسم رتبتك الشخصية ولونها."

    async def remove_colors(self, member, roles, *, keep=None):
        ids = {rid for slot, rid in roles.items() if slot.isdecimal() and rid != keep}
        for role in member.roles:
            if role.id in ids:
                await check_role(member.guild, role)
                await member.remove_roles(role, reason="AIGON color change")

    async def clear(self, guild, uid):
        async with self.locks[guild.id]:
            await self.remove_colors(await guild.fetch_member(uid), await store.roles(guild.id))

    async def level_up(self, event, track):
        guild = event.guild
        data = await store.shop(guild.id)
        if not data["message"] or event.member.bot:
            return
        for key, rule in data["items"].items():
            if (not rule.get("auto") or not rule["enabled"] or rule["track"] not in (track, "either")
                    or not event.old_level < rule["level"] <= event.new_level):
                continue
            try:
                # A negative ID separates events from Discord snowflakes. Never
                # spend on an automatic action, even if the rule changes mid-flight.
                await self.checkout(guild, event.member.id, -1-secrets.randbits(62), key,
                                    data["revision"], 0)
            except ShopError as exc:
                log.info("AIGON level reward skipped guild=%s product=%s reason=%s", guild.id, key, exc)
            except Exception:
                log.exception("AIGON level reward guild=%s product=%s", guild.id, key)

    async def reconcile(self, bot):
        for order in await store.pending():
            gid = order["guild"]
            guild = bot.get_guild(gid)
            if not guild or self.locks[gid].locked():
                continue
            async with self.locks[gid]:
                try:
                    delivered = False
                    if order["state"] == "sending":
                        member = await guild.fetch_member(order["buyer"])
                        delivered = any(role.id == order["role"] for role in member.roles)
                    await store.settle(order["id"], delivered)
                    await self.checkpoint()
                    if delivered and order["product"].isdecimal():
                        await self.remove_colors(member, await store.roles(gid), keep=order["role"])
                except discord.NotFound as exc:
                    if exc.code == 10007:  # Unknown member
                        await store.settle(order["id"], False)
                        await self.checkpoint()
                except Exception:
                    log.exception("AIGON recovery order=%s", order["id"])

    async def expire(self, bot):
        for entry in await store.due_leases():
            guild = bot.get_guild(entry["guild"])
            if not guild or self.locks[guild.id].locked():
                continue
            async with self.locks[guild.id]:
                if await store.lease(guild.id, entry["buyer"], entry["role"]) != entry["expires"]:
                    continue
                try:
                    member = await guild.fetch_member(entry["buyer"])
                    role = discord.utils.get(member.roles, id=entry["role"])
                    if role:
                        await check_role(guild, role)
                        await member.remove_roles(role, reason="AIGON rental expired")
                except discord.NotFound as exc:
                    if exc.code not in (10007, 10011):
                        continue
                except (discord.HTTPException, ShopError) as exc:
                    log.warning("AIGON lease expiry failed guild=%s role=%s: %s", guild.id, entry["role"], exc)
                    continue
                await store.finish_lease(entry)

    async def eligibility_changed(self, before, after):
        if before.roles == after.roles:
            return
        former = {str(role.id) for role in before.roles}
        current = {str(role.id) for role in after.roles}
        if not former - current:
            return
        guild = after.guild
        async with self.locks[guild.id]:
            shop = await store.shop(guild.id)
            bindings = await store.roles(guild.id)
            targets = [(key, rule) for key, rule in shop["items"].items()
                       if rule.get("requires_role") in former - current and bindings.get(key)
                       and str(bindings[key]) in current]
            if not targets:
                return
            live = await guild.fetch_member(after.id)
            live_roles = {str(role.id) for role in live.roles}
            for key, rule in targets:
                role = discord.utils.get(live.roles, id=bindings[key])
                if role and not store.eligible(rule, live_roles):
                    await check_role(guild, role)
                    await live.remove_roles(role, reason="AIGON color eligibility ended")

