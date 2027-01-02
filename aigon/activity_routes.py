"""Guild command groups supplement the existing command ACLs."""
import re
import time
from types import SimpleNamespace
from server_command_access import restricted
from contextlib import suppress

import discord
from discord.ext import commands
from .activity import GROUPS
from .activity_service import Activity

INDEX = {name: group for group, names in GROUPS.items() for name in names}
PUBLIC = {"profile", "rank", "top"}
BARE = {
    "p": "profile", "بروف": "profile", "profile": "profile", "توب": "top", "top": "top",
    "رانك": "rank", "rank": "rank", "لفل": "rank", "راتب": "راتب", "يومي": "راتب",
    "مهماتي": "مهماتي", "متجر": "متجر", "رصيد": "wallet", "daily": "daily",
}


class Handled(commands.CheckFailure):
    pass


def service(bot):
    get = getattr(bot, "get_cog", None)
    obj = getattr(get("Economy"), "activity", None) if get else None
    return obj if isinstance(obj, Activity) else None


def bare(content):
    match = re.fullmatch(r"(\S+)(?:\s+(<@!?[0-9]{15,20}>))?", content.strip().casefold())
    if match:
        name = BARE.get(match[1])
        if name and (not match[2] or name in ("profile", "rank")):
            return name, match[2] or ""


def accessible(guild, member, ids, public):
    for cid in ids:
        ch = guild.get_channel(int(cid))
        if not ch or not guild.me:
            continue
        user, bot = ch.permissions_for(member), ch.permissions_for(guild.me)
        if not (user.view_channel and user.send_messages and bot.view_channel and bot.send_messages):
            continue
        if public and not (bot.embed_links and bot.attach_files):
            continue
        return ch


async def message_gate(bot, message, command=None, *, management=False, preview=False):
    """Handle custom commands and shortcut help before the normal callback path."""
    ctx = SimpleNamespace(message=message, guild=message.guild, channel=message.channel,
                          author=message.author, command=command)
    return await gate(bot, ctx, management=management, preview=preview)


async def gate(bot, ctx, *, slash=False, management=False, preview=False):
    svc = service(bot)
    if not svc:
        return True
    guild = ctx.guild
    c = svc.config(guild.id)
    unified = c.get("command_channel")
    command = ctx.command
    name = str(getattr(command, "qualified_name", "")).lower().split(" ")[-1]
    if unified:
        root = getattr(command, "root_parent", None)
        if management or (command and (restricted(command) or (root and restricted(root)))):
            return True
        ids = [unified]
    else:
        ids = c["routes"].get(INDEX.get(name), [])
    if not ids:
        return True
    member = ctx.user if slash else ctx.author
    if str(ctx.channel.id) in ids or any(str(r.id) in c["bypass"] for r in getattr(member, "roles", ())):
        return True
    if slash and getattr(ctx, "type", None) is discord.InteractionType.autocomplete:
        return False
    native = slash and not getattr(ctx, "_shortcut_adapter", False)
    forward = c["mode"] == "forward" and name in PUBLIC
    dest = accessible(guild, member, ids, forward)
    if forward and dest:
        if preview:
            return True
        if native:
            ctx.extras["activity_channel"] = dest
        else:
            ctx.activity_channel = dest
        return True
    key = guild.id, member.id
    now = time.monotonic()
    quiet = c["mode"] == "silent" or now - svc.notices.get(key, -31) < 30
    if c["mode"] == "delete" and not native:
        with suppress(discord.HTTPException):
            await ctx.message.delete()
    if quiet:
        if native:
            with suppress(discord.HTTPException):
                await ctx.response.defer(ephemeral=True, thinking=True)
                await ctx.delete_original_response()
        return False
    if len(svc.notices) >= 4096:
        svc.notices = {k: v for k, v in svc.notices.items() if now - v < 30}
    svc.notices[key] = now
    hint = c["hint"].replace("{member}", member.mention).replace("{channel}", dest.mention) if dest else (
        "ما فيه قناة أوامر متاحة لك حاليًا. راجع الإدارة.")
    mentions = discord.AllowedMentions(users=[member], roles=False, everyone=False, replied_user=False)
    with suppress(discord.HTTPException):
        if native:
            await ctx.response.send_message(hint, ephemeral=True, delete_after=c["ttl"], allowed_mentions=mentions)
        else:
            await ctx.channel.send(hint, delete_after=c["ttl"], allowed_mentions=mentions)
    return False


def destination(ctx):
    wrapped = getattr(ctx, "__dict__", {}).get("_interaction", ctx)
    attrs = getattr(wrapped, "__dict__", {})
    extras = getattr(ctx, "extras", None)
    return attrs.get("activity_channel") or (extras.get("activity_channel") if isinstance(extras, dict) else None)


async def deliver(ctx, fallback, **payload):
    target = destination(ctx)
    if target is None:
        return await fallback(**payload)
    user = getattr(ctx, "user", None) or ctx.author
    if accessible(ctx.guild, user, [target.id], True) != target:
        raise ValueError("تغيرت صلاحيات قناة الأوامر.")
    payload["allowed_mentions"] = discord.AllowedMentions(users=[user], everyone=False, roles=False)
    payload["content"] = (user.mention + "\n" + (payload.get("content") or "")).strip()
    sent = await target.send(**payload)
    if isinstance(getattr(ctx, "extras", None), dict) and ctx.extras.get("activity_channel"):
        with suppress(discord.HTTPException):
            await ctx.edit_original_response(content=f"تم إرسال النتيجة في {target.mention}.")
    return sent
