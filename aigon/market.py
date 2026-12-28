"""Delivery of cosmetic products without replacing unrelated member roles."""
import asyncio
import logging
import secrets
from collections import defaultdict

import discord

import database
from application_personal_roles import safe_sale_role, validate_personal_role
from . import COLORS, store
from .store import ShopError

log = logging.getLogger(__name__)


def label(guild, key):
    if key == "personal":
        return "رتبة شخصية"
    if key.startswith("r"):
        return getattr(guild.get_role(int(key[1:])), "name", "رتبة غير متاحة")
    return f"لون {key} · {COLORS[int(key)-1]}"


async def check_role(guild, role):
    if (not safe_sale_role(role, guild.me) or role.permissions.value or role.mentionable
            or any(channel.overwrites_for(role).pair()[0].value for channel in guild.channels)):
        raise ShopError("اختر رتبة تجميلية دون صلاحيات أو سماح خاص بالقنوات وتحت رتبة البوت.")
    settings = (await database.get_guild_settings(guild.id))["settings"]
    protected = [*settings.get("management_role_ids", {}).values(),
                 *settings.get("economy_support_role_ids", [])]
    if str(role.id) in map(str, protected):
        raise ShopError("لا يمكن بيع رتبة إدارة أو دعم.")


def personal_data(name, number):
    if not number.isdecimal() or not 1 <= int(number) <= len(COLORS):
        raise ShopError("اختر رقمًا من 1 إلى 90.")
    try:
        return validate_personal_role({"personal_role_name": name, "personal_role_color": COLORS[int(number)-1]})
    except ValueError as exc:
        raise ShopError(str(exc)) from exc


class Market:
    def __init__(self):
        self.locks = defaultdict(asyncio.Lock)

    async def resolve(self, guild, uid, key, roles, personal):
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
            if key.isdecimal() and role.colour.value != int(COLORS[int(key)-1][1:], 16):
                raise ShopError("تغيّر لون الرتبة في Discord. راجع الإدارة.")
            return role
        if len(guild.roles) >= 250:
            raise ShopError("وصل السيرفر لحد الرتب.")
        if key == "personal":
            name, value = personal_data(*personal)
            if any(name.casefold() == r.name.casefold() for r in guild.roles):
                raise ShopError("اسم الرتبة مستخدم، اختر اسمًا آخر.")
        else:
            name, value = f"AIGES · {key.zfill(2)}", int(COLORS[int(key)-1][1:], 16)
        role = await guild.create_role(name=name, colour=discord.Colour(value), permissions=discord.Permissions.none(),
                                       hoist=False, mentionable=False, reason=f"AIGON / {slot}")
        await store.bind(guild.id, slot, role.id)
        return role

    async def checkout(self, guild, uid, oid, key, revision, cost, personal=None):
        lock = self.locks[guild.id]
        if oid > 0 and lock.locked():
            raise ShopError("المتجر ينفذ عملية أخرى. جرّب بعد لحظات.")
        async with lock:
            member = await guild.fetch_member(uid)
            if member.bot or member.guild.id != guild.id:
                raise ShopError("هذا المتجر لأعضاء السيرفر فقط.")
            roles = await store.roles(guild.id)
            held = {r.id for r in member.roles}
            known = (int(key[1:]) if key.startswith("r") else
                     roles.get(f"p{uid}" if key == "personal" else key))
            if known in held:
                raise ShopError("هذه الرتبة مفعلة لديك بالفعل.")
            if key == "personal" and known and guild.get_role(known):
                raise ShopError("لديك رتبة شخصية مسجّلة. راجع الإدارة لاستعادتها.")
            await store.reserve(oid, guild.id, uid, key, revision, cost)
            try:
                role = await self.resolve(guild, uid, key, roles, personal)
                await store.sending(oid, role.id, revision)
            except Exception:
                await store.settle(oid, False)
                raise
            try:
                await member.add_roles(role, reason=f"AIGON order {oid}")
            except (discord.Forbidden, discord.NotFound):
                await store.settle(oid, False)
                raise ShopError("رفض Discord التسليم. أُلغيت العملية وأُعيد أي مبلغ محجوز.")
            # On a network timeout the request may have reached Discord. Reconcile
            # the persistent order against live membership before issuing a refund.
            await store.settle(oid, True)
            text = f"تم تسليم {label(guild,key)} · {cost:,} AG"
            if key.isdecimal():
                try:
                    await self.remove_colors(member, roles, keep=role.id)
                except (discord.HTTPException, ShopError):
                    text += "\nتعذرت إزالة لون سابق. راجع ترتيب الرتب."
            if not key.startswith("r") and any(r.colour.value and r > role for r in member.roles
                                               if r.id not in roles.values() or r.id == roles.get(f"p{uid}")):
                text += "\nقد يظهر لون رتبة أعلى. يمكن للإدارة تعديل ترتيب رتب الألوان."
            return text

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
                    if delivered and order["product"].isdecimal():
                        await self.remove_colors(member, await store.roles(gid), keep=order["role"])
                except discord.NotFound as exc:
                    if exc.code == 10007:  # Unknown member
                        await store.settle(order["id"], False)
                except Exception:
                    log.exception("AIGON recovery order=%s", order["id"])
