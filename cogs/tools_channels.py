"""Member tools, safe utilities, channel management, and durable reminders.

This cog intentionally keeps the command surface self-contained.  It uses the
same policy and audit contracts as the other additive cogs, while avoiding
network work in command callbacks except where Discord explicitly requires it.
"""
from __future__ import annotations

import asyncio
import math
from member_insights import assets_view
from channel_actions import normalize_discord_name, rename_channel, set_channel_topic, summon
from guild_directory import Directory, member_breakdown, member_fields, page
import base64
import binascii
import contextlib
import datetime as dt
import io
import logging
import re
from typing import Any
from urllib.parse import urlparse

import discord
from command_policy_service import command_response_policy
from command_response_service import CommandOutcome, response_presentation, set_command_outcome, safe_response_mentions
from discord import app_commands
from discord.ext import commands, tasks

from database import (
    add_reminder,
    connect,
    delete_reminder,
    get_command_policies,
    get_due_user_reminders,
    get_guild_settings,
)

logger = logging.getLogger("ToolsChannelsCog")
LAST_DELETED_MESSAGE: dict[int, dict[str, Any]] = {}
LAST_EDITED_MESSAGE: dict[int, dict[str, Any]] = {}
_DURATION = re.compile(r"^\s*(\d+)\s*([smhdw])\s*$", re.I)
_HEX = re.compile(r"^#?([0-9a-f]{6})$", re.I)
_EMOJI_URL = re.compile(r"<a?:([A-Za-z0-9_]+):(\d+)>")


async def tools_policy_check(interaction: discord.Interaction) -> bool:
    if interaction.guild is None:
        raise app_commands.NoPrivateMessage()
    name = str(getattr(getattr(interaction, "command", None), "name", "")).lower()
    policy = (await get_command_policies(interaction.guild.id)).get(name)
    if not policy:
        return True
    if not policy.get("enabled", True):
        raise app_commands.CheckFailure("command_disabled")
    roles = {int(r.id) for r in getattr(interaction.user, "roles", [])}
    allowed = {int(r) for r in policy.get("allowed_roles", [])}
    if allowed and not roles.intersection(allowed):
        raise app_commands.CheckFailure("command_role_restricted")
    channels = {int(c) for c in policy.get("allowed_channels", [])}
    if channels and int(interaction.channel_id or 0) not in channels:
        raise app_commands.CheckFailure("command_channel_restricted")
    return True


def _duration(value: str) -> dt.timedelta | None:
    match = _DURATION.fullmatch(str(value or ""))
    if not match:
        return None
    seconds = int(match.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[match.group(2).lower()]
    return dt.timedelta(seconds=seconds) if seconds else None


def _safe(text: Any, limit: int = 1024) -> str:
    return str(text if text is not None else "—").replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")[:limit]


class ToolsChannelsCog(commands.Cog):
    """Slash commands for channel management and member tools."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._delete_tasks: set[asyncio.Task] = set()

    async def cog_load(self) -> None:
        if not self.reminder_watcher.is_running():
            self.reminder_watcher.start()

    def cog_unload(self) -> None:
        self.reminder_watcher.cancel()
        for task in tuple(self._delete_tasks):
            task.cancel()

    async def _reply(
        self, interaction: discord.Interaction, name: str, title: str, text: str,
        *, category: str = "log_member", color: int = 0x5865F2,
        fields: list[tuple[str, str, bool]] | None = None, ephemeral: bool = False,
        view: discord.ui.View | None = None, image_url: str | None = None,
        failed: bool = False, audit_text: str | None = None,
    ):
        original_text = text
        set_command_outcome(interaction, CommandOutcome.FAILURE if failed else CommandOutcome.SUCCESS)
        try:
            policy = await command_response_policy(interaction, name)
        except Exception:
            logger.exception("Unable to load response policy for %s", name)
            policy = {}
        values = {"user": getattr(interaction.user, "mention", ""), "guild": interaction.guild.name}
        plan = response_presentation(policy, title, text, values=values, failed=failed,
                                     ephemeral=ephemeral, fields=fields or (), has_media=bool(image_url or view), command_key=name)
        text = plan["description"]
        embed = discord.Embed(title=title, description=_safe(text, 4000), color=color, timestamp=discord.utils.utcnow())
        if image_url:
            embed.set_image(url=str(image_url))
        for field_name, value, inline in fields or []:
            embed.add_field(name=_safe(field_name, 256), value=_safe(value, 1024), inline=inline)
        payload: dict[str, Any] = {"content": plan["content"] if plan["compact"] else None}
        if payload["content"] is None:
            payload.pop("content")
            payload["embed"] = embed
        payload["ephemeral"] = plan["ephemeral"]
        message = None
        try:
            # discord.py rejects an explicitly supplied `view=None`. Only
            # include the keyword when a real View was provided.
            view_kwargs = {"view": view} if view is not None else {}
            if interaction.response.is_done():
                message = await interaction.followup.send(
                    wait=True,
                    allowed_mentions=discord.AllowedMentions.none(),
                    **view_kwargs,
                    **payload,
                )
            else:
                await interaction.response.send_message(
                    allowed_mentions=discord.AllowedMentions.none(),
                    **view_kwargs,
                    **payload,
                )
                with contextlib.suppress(discord.HTTPException, discord.NotFound):
                    message = await interaction.original_response()
        except (discord.Forbidden, discord.HTTPException, discord.NotFound, discord.InteractionResponded):
            logger.warning("Could not respond to /%s", name, exc_info=True)
        delay = plan["auto_delete_seconds"]
        if message is not None and delay > 0 and not payload.get("ephemeral"):
            async def remove() -> None:
                await asyncio.sleep(delay)
                with contextlib.suppress(discord.NotFound, discord.Forbidden, discord.HTTPException):
                    await message.delete()
            task = asyncio.create_task(remove())
            self._delete_tasks.add(task)
            task.add_done_callback(self._delete_tasks.discard)
        analytics = self.bot.get_cog("Analytics")
        if analytics and interaction.guild:
            try:
                audit_fields = list(fields or [])
                channel = getattr(interaction, "channel", None)
                if channel is not None and not any(
                    "القناة" in str(item[0]) for item in audit_fields
                ):
                    channel_mention = getattr(channel, "mention", None)
                    if channel_mention:
                        audit_fields.append(("📍 قناة الأمر", channel_mention, True))
                await analytics._log(
                    interaction.guild,
                    category,
                    title,
                    audit_text if audit_text is not None else original_text,
                    author=interaction.user,
                    fields=audit_fields,
                    color=color,
                    event_type="command_action",
                )
            except Exception:
                logger.exception("Audit route unavailable for %s", name)
        return message

    async def _error(self, interaction: discord.Interaction, name: str, text: str):
        return await self._reply(interaction, name, "تعذر تنفيذ الأمر", text, category="log_violations", color=0xEF4444, failed=True)

    @tasks.loop(seconds=30)
    async def reminder_watcher(self):
        for row in await get_due_user_reminders():
            guild = self.bot.get_guild(int(row["guild_id"]))
            channel = guild.get_channel(int(row["channel_id"])) if guild else None
            content = f"<@{int(row['user_id'])}> ⏰ {_safe(row['reminder_text'], 1800)}"
            delivered = False
            try:
                if channel and hasattr(channel, "send"):
                    await channel.send(content, allowed_mentions=discord.AllowedMentions(users=True))
                    delivered = True
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                logger.info("Reminder %s channel delivery failed; keeping pending without DM", row["id"])
            if delivered:
                await delete_reminder(int(row["id"]))

    @reminder_watcher.before_loop
    async def before_reminder_watcher(self):
        await self.bot.wait_until_ready()

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.guild and not getattr(message.author, "bot", False):
            LAST_DELETED_MESSAGE[message.channel.id] = {
                "author": message.author,
                "content": message.content,
                "timestamp": getattr(message, "created_at", discord.utils.utcnow()),
                "url": getattr(message, "jump_url", ""),
                "attachments": [a.url for a in message.attachments],
            }

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if before.guild and not getattr(before.author, "bot", False) and before.content != after.content:
            LAST_EDITED_MESSAGE[before.channel.id] = {
                "author": before.author,
                "before": before.content,
                "after": after.content,
                "timestamp": getattr(after, "edited_at", None) or discord.utils.utcnow(),
                "url": getattr(after, "jump_url", ""),
            }

    @app_commands.command(name="avatar", description="عرض صور العضو")
    @app_commands.check(tools_policy_check)
    async def avatar(self, interaction: discord.Interaction, member: discord.Member | None = None):
        user = member or interaction.user
        url = str(user.display_avatar.url)
        embed = discord.Embed(title=f"🖼️ صورة {user.display_name}", color=0x5865F2)
        embed.set_image(url=url)
        view = assets_view(user.display_avatar)
        return await self._reply(interaction, "avatar", embed.title, "اختر صيغة التحميل من الأزرار.", category="log_member", view=view, image_url=url)

    @app_commands.command(name="banner", description="عرض بانر العضو")
    @app_commands.check(tools_policy_check)
    async def banner(self, interaction: discord.Interaction, member: discord.Member | None = None):
        user = member or interaction.user
        try:
            user = await self.bot.fetch_user(user.id)
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "banner", "تعذر جلب بيانات البانر.")
        if not user.banner:
            return await self._error(interaction, "banner", "هذا العضو لا يملك بانراً.")
        return await self._reply(interaction, "banner", "🖼️ بانر العضو", str(user.banner.url), fields=[("الرابط", str(user.banner.url), False)], image_url=str(user.banner.url), view=assets_view(user.banner))

    @app_commands.command(name="userinfo", description="معلومات العضو")
    @app_commands.check(tools_policy_check)
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None):
        user = member or interaction.user
        return await self._reply(interaction, "userinfo", f"👤 معلومات {user.display_name}", user.mention,
                                 fields=member_fields(user))

    @app_commands.command(name="serverinfo", description="معلومات السيرفر")
    @app_commands.check(tools_policy_check)
    async def serverinfo(self, interaction: discord.Interaction):
        guild = interaction.guild
        breakdown = member_breakdown(guild)
        fields = [
            ("المعرف", str(guild.id), True),
            ("المالك", f"<@{guild.owner_id}>", True),
            ("الإنشاء", f"<t:{int(guild.created_at.timestamp())}:D>", True),
            ("الأعضاء", breakdown, False),
            ("القنوات", f"{len(guild.channels)} إجمالاً · {len(guild.text_channels)} نصية · {len(guild.voice_channels)} صوتية", False),
            ("الرتب", str(max(0, len(guild.roles)-1)), True),
            ("التعزيزات", f"{guild.premium_subscription_count or 0} · المستوى {guild.premium_tier}", True),
            ("الإيموجيات", str(len(guild.emojis)), True),
        ]
        return await self._reply(interaction, "serverinfo", f"🏰 {guild.name}", guild.description or "نظرة عامة على السيرفر", category="log_server", fields=fields)

    @app_commands.command(name="roleinfo", description="معلومات الرتبة")
    @app_commands.check(tools_policy_check)
    async def roleinfo(self, interaction: discord.Interaction, role: discord.Role):
        return await self._reply(interaction, "roleinfo", f"🎭 {role.name}", role.mention, category="log_roles", fields=[("المعرف", str(role.id), True), ("الأعضاء", str(len(role.members)), True), ("اللون", str(role.color), True), ("الموضع", str(role.position), True)])

    @app_commands.command(name="ping", description="سرعة استجابة البوت")
    @app_commands.check(tools_policy_check)
    async def ping(self, interaction: discord.Interaction):
        latency = self.bot.latency
        if not math.isfinite(latency):
            return await self._reply(interaction,"ping","اتصال إيجوس","بانتظار أول قياس من ديسكورد.",category="log_server")
        ms = round(latency*1000)
        quality = "سريع" if ms < 100 else "متوسط" if ms < 250 else "مرتفع"
        return await self._reply(interaction,"ping","اتصال إيجوس",f"**{ms} ms** · {quality}\nزمن اتصال البوت ببوابة ديسكورد.",category="log_server")

    @app_commands.command(name="serverheader", description="عرض صور السيرفر")
    @app_commands.check(tools_policy_check)
    async def serverheader(self, interaction: discord.Interaction):
        guild = interaction.guild
        urls = [str(x.url) for x in (guild.banner, guild.splash) if x]
        return await self._reply(interaction, "serverheader", "🖼️ صور السيرفر", "\n".join(urls) or "لا توجد صورة بانر أو Splash.", category="log_server")

    @app_commands.command(name="website", description="مشاركة بطاقة موقع إيجوس دون إظهار الرابط الطويل")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(send_messages=True)
    @app_commands.checks.bot_has_permissions(embed_links=True)
    @app_commands.checks.cooldown(1, 10.0, key=lambda itx: (itx.guild_id, itx.user.id))
    async def website(self, interaction: discord.Interaction):
        # Reuse the trusted canonical origin used by the public link preview.
        from web_server import _public_share_base

        base = _public_share_base()
        if not base:
            return await self._error(interaction, "website", "رابط موقع إيجوس غير متاح حالياً.")
        embed = discord.Embed(
            title="AIGES — إيجوس",
            url=base,
            description="بوت ديسكورد لإدارة السيرفرات والحماية والتذاكر والمستويات مع لوحة تحكم عربية ومساعد ذكي.",
            color=0xE9BD69,
        )
        embed.set_image(url=base + "static/aiges-share-v1.png")
        payload = {"embed": embed, "ephemeral": False, "allowed_mentions": discord.AllowedMentions.none()}
        # Do not put the URL in message content: the card title is the link.
        if interaction.response.is_done():
            await interaction.followup.send(**payload)
        else:
            await interaction.response.send_message(**payload)
        set_command_outcome(interaction, CommandOutcome.SUCCESS)

    @app_commands.command(name="channel_list", description="ابحث في قنوات السيرفر التي تستطيع رؤيتها")
    @app_commands.check(tools_policy_check)
    async def channel_list(self, interaction: discord.Interaction):
        view = Directory(interaction.guild_id, interaction.user.id, "channel_list", 0, 0)
        await view.open(interaction, 0, "")

    @app_commands.command(name="roles", description="قائمة رتب السيرفر")
    @app_commands.check(tools_policy_check)
    async def roles(self, interaction: discord.Interaction):
        text, index, last = page(interaction.guild, "roles")
        view = Directory(interaction.guild.id, interaction.user.id, "roles", index, last)
        return await self._reply(interaction, "roles", "🎭 رتب السيرفر", text, category="log_roles", view=view)

    @app_commands.command(name="emojis", description="قائمة إيموجيات السيرفر")
    @app_commands.check(tools_policy_check)
    async def emojis(self, interaction: discord.Interaction):
        text, index, last = page(interaction.guild, "emojis")
        view = Directory(interaction.guild.id, interaction.user.id, "emojis", index, last)
        return await self._reply(interaction, "emojis", "😀 إيموجيات السيرفر", text, category="log_server", view=view)

    @app_commands.command(name="joinposition", description="ترتيب انضمام عضو")
    @app_commands.check(tools_policy_check)
    async def joinposition(self, interaction: discord.Interaction, member: discord.Member | None = None):
        target = member or interaction.user
        ordered = sorted((m for m in interaction.guild.members if m.joined_at), key=lambda m: m.joined_at)
        pos = next((i for i, m in enumerate(ordered, 1) if m.id == target.id), 0)
        return await self._reply(interaction, "joinposition", "📅 ترتيب الانضمام", f"{target.mention}: **#{pos}** من **{len(ordered)}**")

    @app_commands.command(name="mutual", description="السيرفرات المشتركة مع عضو")
    @app_commands.check(tools_policy_check)
    async def mutual(self, interaction: discord.Interaction, member: discord.User):
        names = [g.name for g in self.bot.guilds if g.get_member(interaction.user.id) and g.get_member(member.id)]
        return await self._reply(interaction, "mutual", "🤝 السيرفرات المشتركة",
                                 "\n".join(names)[:3900] or "لا توجد سيرفرات مشتركة.",
                                 ephemeral=True, audit_text="طُلب عرض السيرفرات المشتركة.")

    @app_commands.command(name="whois", description="فحص حساب عضو")
    @app_commands.check(tools_policy_check)
    async def whois(self, interaction: discord.Interaction, member: discord.Member | None = None):
        target = member or interaction.user
        flags = ["Bot" if target.bot else "User", "Timeout" if getattr(target, "communication_disabled_until", None) else "Active"]
        return await self._reply(interaction, "whois", f"🔎 Whois {target}", " • ".join(flags), fields=[("الحساب", f"<t:{int(target.created_at.timestamp())}:R>", True), ("أعلى رتبة", target.top_role.mention, True), ("صلاحيات إدارية", "نعم" if target.guild_permissions.administrator else "لا", True)])

    @app_commands.command(name="channelinfo", description="معلومات القناة")
    @app_commands.check(tools_policy_check)
    async def channelinfo(self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None = None):
        ch = channel or interaction.channel
        if not ch.permissions_for(interaction.user).view_channel:
            return await self._error(interaction, "channelinfo", "معلومات القناة غير متاحة لك.")
        return await self._reply(interaction, "channelinfo", f"📁 #{ch.name}", str(ch.mention), category="log_channel", fields=[("المعرف", str(ch.id), True), ("النوع", str(ch.type), True), ("الموضع", str(getattr(ch, "position", "—")), True), ("الفئة", getattr(getattr(ch, "category", None), "name", "بدون"), True)])

    @app_commands.command(name="rolemembers", description="عرض أعضاء رتبة")
    @app_commands.check(tools_policy_check)
    async def rolemembers(self, interaction: discord.Interaction, role: discord.Role):
        return await self._reply(interaction, "rolemembers", f"👥 أعضاء {role.name}", ", ".join(m.mention for m in role.members)[:3900] or "لا يوجد أعضاء.", category="log_roles")

    @app_commands.command(name="snipe", description="عرض آخر رسالة محذوفة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def snipe(self, interaction: discord.Interaction):
        item = LAST_DELETED_MESSAGE.get(interaction.channel.id)
        if not item:
            return await self._reply(interaction, "snipe", "🕵️ آخر رسالة محذوفة", "لا توجد رسالة محفوظة.", category="log_message", ephemeral=True)
        attachments = "\n".join(item.get("attachments") or [])
        text = f"{item['author'].mention}: {_safe(item['content'], 1600)}\n<t:{int(item['timestamp'].timestamp())}:R>"
        if attachments:
            text += f"\nالمرفقات:\n{_safe(attachments, 900)}"
        return await self._reply(interaction, "snipe", "🕵️ آخر رسالة محذوفة", text, category="log_message",
                                 ephemeral=True, audit_text="طُلبت معاينة آخر رسالة محذوفة.")

    @app_commands.command(name="editsnipe", description="عرض آخر تعديل")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def editsnipe(self, interaction: discord.Interaction):
        item = LAST_EDITED_MESSAGE.get(interaction.channel.id)
        text = f"{item['author'].mention}\nقبل: {_safe(item['before'], 900)}\nبعد: {_safe(item['after'], 900)}" if item else "لا يوجد تعديل محفوظ."
        return await self._reply(interaction, "editsnipe", "✏️ آخر تعديل", text, category="log_message",
                                 ephemeral=True, audit_text="طُلبت معاينة آخر تعديل.")

    @app_commands.command(name="firstmsg", description="عرض أول رسالة في القناة")
    @app_commands.check(tools_policy_check)
    async def firstmsg(self, interaction: discord.Interaction):
        if not await self._may_read_quote_source(interaction.user, interaction.channel):
            return await self._error(interaction, "firstmsg", "سجل رسائل هذه القناة غير متاح لك.")
        try:
            msg = await interaction.channel.history(limit=1, oldest_first=True).__anext__()
        except (StopAsyncIteration, discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "firstmsg", "تعذر العثور على أول رسالة.")
        return await self._reply(interaction, "firstmsg", "📜 أول رسالة", f"[فتح الرسالة]({msg.jump_url})", category="log_message")

    async def _download(self, url: str) -> bytes:
        session = getattr(self.bot, "session", None)
        if session is None:
            raise RuntimeError("bot.session is not configured")
        async with session.get(url) as response:
            if response.status != 200:
                raise discord.HTTPException(response, f"download failed: {response.status}")
            return await response.read()

    @app_commands.command(name="steal_emoji", description="نسخ إيموجي")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_emojis=True)
    async def steal_emoji(self, interaction: discord.Interaction, emoji: str, name: str | None = None):
        match = _EMOJI_URL.search(emoji)
        if not match:
            return await self._error(interaction, "steal_emoji", "أرسل منشن إيموجي صالحاً.")
        url = f"https://cdn.discordapp.com/emojis/{match.group(2)}.{'gif' if emoji.startswith('<a:') else 'png'}"
        try:
            created = await interaction.guild.create_custom_emoji(name=(name or match.group(1))[:32], image=await self._download(url), reason=f"steal_emoji by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException, RuntimeError):
            return await self._error(interaction, "steal_emoji", "تعذر تحميل أو إنشاء الإيموجي.")
        return await self._reply(interaction, "steal_emoji", "✅ تم نسخ الإيموجي", str(created), category="log_roles")

    @app_commands.command(name="enlarge_emoji", description="تكبير إيموجي")
    @app_commands.check(tools_policy_check)
    async def enlarge_emoji(self, interaction: discord.Interaction, emoji: str):
        match = _EMOJI_URL.search(emoji)
        if not match:
            return await self._error(interaction, "enlarge_emoji", "أرسل منشن إيموجي صالحاً.")
        ext = "gif" if emoji.startswith("<a:") else "png"
        return await self._reply(interaction, "enlarge_emoji", "🔍 الإيموجي", f"https://cdn.discordapp.com/emojis/{match.group(2)}.{ext}?size=2048")

    @app_commands.command(name="remind", description="ضبط تذكير")
    @app_commands.check(tools_policy_check)
    async def remind(self, interaction: discord.Interaction, delay: str, text: str):
        delta = _duration(delay)
        if delta is None:
            return await self._error(interaction, "remind", "استخدم مدة مثل 10m أو 2h أو 1d.")
        due = discord.utils.utcnow() + delta
        reminder_id = await add_reminder(
            interaction.guild.id,
            interaction.user.id,
            interaction.channel.id,
            text,
            due.strftime("%Y-%m-%d %H:%M:%S"),
        )
        return await self._reply(interaction, "remind", "⏰ تم حفظ التذكير", f"سيظهر <t:{int(due.timestamp())}:R> (رقم `{reminder_id}`).")

    @app_commands.command(name="countdown", description="عرض عد تنازلي")
    @app_commands.check(tools_policy_check)
    async def countdown(self, interaction: discord.Interaction, delay: str):
        delta = _duration(delay)
        if delta is None:
            return await self._error(interaction, "countdown", "استخدم مدة مثل 30s أو 5m.")
        at = discord.utils.utcnow() + delta
        return await self._reply(interaction, "countdown", "⏳ عد تنازلي", f"ينتهي <t:{int(at.timestamp())}:R> — <t:{int(at.timestamp())}:T>")

    @app_commands.command(name="color", description="تحليل لون")
    @app_commands.check(tools_policy_check)
    async def color(self, interaction: discord.Interaction, value: str):
        match = _HEX.fullmatch(value.strip())
        if not match:
            return await self._error(interaction, "color", "أرسل اللون بصيغة #RRGGBB.")
        number = int(match.group(1), 16)
        return await self._reply(interaction, "color", "🎨 اللون", f"#{match.group(1).upper()}", color=number, fields=[("Decimal", str(number), True)])

    @app_commands.command(name="encode", description="ترميز Base64")
    @app_commands.check(tools_policy_check)
    async def encode(self, interaction: discord.Interaction, text: str):
        return await self._reply(interaction, "encode", "🔐 Base64", base64.b64encode(text.encode()).decode(), category="log_server")

    @app_commands.command(name="decode", description="فك ترميز Base64")
    @app_commands.check(tools_policy_check)
    async def decode(self, interaction: discord.Interaction, text: str):
        try:
            decoded = base64.b64decode(text.encode(), validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return await self._error(interaction, "decode", "النص ليس Base64 صالحاً.")
        return await self._reply(interaction, "decode", "🔓 Base64", decoded, category="log_server")

    @app_commands.command(name="quote", description="اقتباس رسالة من رابط")
    @app_commands.check(tools_policy_check)
    async def quote(self, interaction: discord.Interaction, url: str):
        match = re.search(r"/channels/(\d+)/(\d+)/(\d+)", url)
        if not match or int(match.group(1)) != interaction.guild.id:
            return await self._error(interaction, "quote", "أرسل رابط رسالة من هذا السيرفر.")
        channel_id = int(match.group(2))
        channel = interaction.guild.get_channel(channel_id)
        if channel is None:
            getter = getattr(interaction.guild, "get_thread", None)
            channel = getter(channel_id) if getter else None
        if not await self._may_read_quote_source(interaction.user, channel):
            return await self._error(interaction, "quote", "لا تملك صلاحية قراءة هذه القناة.")
        try:
            msg = await channel.fetch_message(int(match.group(3)))
        except (AttributeError, discord.Forbidden, discord.NotFound, discord.HTTPException):
            return await self._error(interaction, "quote", "تعذر جلب الرسالة.")
        # Cross-channel quotes stay private so readers of the destination
        # cannot see content from a restricted source.
        return await self._reply(interaction, "quote", "💬 اقتباس", f"{msg.author.mention}: {_safe(msg.content, 1800)}\n[الرسالة]({msg.jump_url})", category="log_message", ephemeral=channel_id != interaction.channel_id, audit_text=f"اقتباس رسالة من القناة {channel_id}.")

    @staticmethod
    async def _may_read_quote_source(actor, channel) -> bool:
        if channel is None or not hasattr(channel, "fetch_message"):
            return False
        try:
            permissions = channel.permissions_for(actor)
            if not permissions.view_channel or not permissions.read_message_history:
                return False
            if isinstance(channel, discord.Thread) and channel.is_private() and not permissions.manage_threads:
                # Thread visibility also depends on membership, not only
                # permissions inherited from its parent.
                await channel.fetch_member(actor.id)
            return True
        except (AttributeError, TypeError, discord.HTTPException):
            return False

    @app_commands.command(name="timestamp", description="تحويل الوقت")
    @app_commands.check(tools_policy_check)
    async def timestamp(self, interaction: discord.Interaction, value: str):
        try:
            instant = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            if instant.tzinfo is None:
                instant = instant.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            try:
                instant = dt.datetime.fromtimestamp(int(value), tz=dt.timezone.utc)
            except (ValueError, OverflowError):
                return await self._error(interaction, "timestamp", "استخدم ISO-8601 أو Unix timestamp.")
        return await self._reply(interaction, "timestamp", "🕒 Discord Timestamp", f"`<t:{int(instant.timestamp())}:F>`\n<t:{int(instant.timestamp())}:R>")

    @app_commands.command(name="steal_sticker", description="نسخ ملصق")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_emojis=True)
    async def steal_sticker(self, interaction: discord.Interaction, url: str, name: str):
        if urlparse(url).scheme not in {"http", "https"}:
            return await self._error(interaction, "steal_sticker", "أرسل رابط HTTPS صالحاً.")
        try:
            data = await self._download(url)
            sticker = await interaction.guild.create_sticker(name=name[:30], description="نسخة ملصق", emoji="🙂", file=discord.File(io.BytesIO(data), filename="sticker.png"))
        except (discord.Forbidden, discord.HTTPException, RuntimeError):
            return await self._error(interaction, "steal_sticker", "تعذر تحميل أو إنشاء الملصق.")
        return await self._reply(interaction, "steal_sticker", "✅ تم نسخ الملصق", str(sticker), category="log_roles")

    async def _channel_action(self, interaction: discord.Interaction, name: str, action: str, channel: discord.abc.GuildChannel | None = None, value: str | None = None):
        target = channel or interaction.channel
        try:
            if action == "delete":
                await target.delete(reason=f"{name} by {interaction.user}")
                return await self._reply(interaction, name, "🗑️ حذف قناة", f"تم حذف #{target.name}.", category="log_channel")
            if action == "clone":
                result = await target.clone(reason=f"{name} by {interaction.user}")
            elif action == "move":
                await target.edit(position=max(0, int(value or 0)))
                result = target
            elif action == "topic":
                if not isinstance(target, discord.TextChannel):
                    raise ValueError("channel_not_text_based")
                if any(not target.permissions_for(member).manage_channels
                       for member in (interaction.user, interaction.guild.me)):
                    raise PermissionError("topic_permission_denied")
                result = await set_channel_topic(target, (value or "")[:1024],
                                                 reason=f"{name} by {interaction.user.id}")
            else:
                if (not target.permissions_for(interaction.user).manage_channels
                        or not target.permissions_for(interaction.guild.me).manage_channels):
                    raise PermissionError("rename_permission_denied")
                expected = value or target.name
                if isinstance(target, discord.TextChannel):
                    expected = normalize_discord_name(expected)
                result = await rename_channel(target, expected, reason=f"{name} by {interaction.user.id}")
        except (ValueError, RuntimeError, PermissionError, discord.HTTPException):
            return await self._error(interaction, name, "تعذر تعديل القناة؛ تحقق من الصلاحيات.")
        return await self._reply(interaction, name, "📁 تم تحديث القناة", getattr(result, "mention", result.name), category="log_channel")

    @app_commands.command(name="create_channel", description="إنشاء قناة نصية")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def create_channel(self, interaction: discord.Interaction, name: str, category: discord.CategoryChannel | None = None):
        try:
            channel = await interaction.guild.create_text_channel(name[:100], category=category, reason=f"create_channel by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "create_channel", "تعذر إنشاء القناة.")
        return await self._reply(interaction, "create_channel", "✅ إنشاء قناة", channel.mention, category="log_channel")

    @app_commands.command(name="delete_channel", description="حذف قناة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def delete_channel(self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None = None, confirm: bool = False):
        if not confirm:
            return await self._reply(interaction, "delete_channel", "⚠️ تأكيد حذف القناة", "هذا الإجراء نهائي. أعد الأمر مع `confirm: True` للمتابعة.", category="log_channel", ephemeral=True)
        return await self._channel_action(interaction, "delete_channel", "delete", channel)

    @app_commands.command(name="rename_channel", description="إعادة تسمية قناة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def rename_channel(self, interaction: discord.Interaction, name: str, channel: discord.abc.GuildChannel | None = None):
        return await self._channel_action(interaction, "rename_channel", "rename", channel, name)

    @app_commands.command(name="summon", description="إرسال استدعاء خاص لعضو واحد")
    @app_commands.guild_only()
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.checks.cooldown(1, 30, key=lambda interaction: interaction.guild_id)
    async def summon_member(self, interaction: discord.Interaction, member: discord.Member | None = None,
                            everyone: bool = False, confirm: bool = False):
        try:
            await summon(interaction.channel, interaction.user, member, everyone=everyone)
        except PermissionError as error:
            return await self._error(interaction, "summon", str(error))
        return await self._reply(
            interaction, "summon", "تم إرسال الاستدعاء",
            "أُرسل الاستدعاء للعضو المحدد.", category="log_channel",
        )

    @app_commands.command(name="move_channel", description="تغيير موضع قناة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def move_channel(self, interaction: discord.Interaction, position: app_commands.Range[int, 0, 500], channel: discord.abc.GuildChannel | None = None):
        return await self._channel_action(interaction, "move_channel", "move", channel, str(position))

    @app_commands.command(name="set_topic", description="تعيين موضوع قناة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def set_topic(self, interaction: discord.Interaction, topic: str, channel: discord.TextChannel | None = None):
        return await self._channel_action(interaction, "set_topic", "topic", channel, topic)

    @app_commands.command(name="clone_channel", description="استنساخ قناة")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def clone_channel(self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None = None):
        return await self._channel_action(interaction, "clone_channel", "clone", channel)

    @app_commands.command(name="create_voice", description="إنشاء قناة صوتية")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def create_voice(self, interaction: discord.Interaction, name: str, category: discord.CategoryChannel | None = None):
        try:
            channel = await interaction.guild.create_voice_channel(name[:100], category=category, reason=f"create_voice by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "create_voice", "تعذر إنشاء القناة الصوتية.")
        return await self._reply(interaction, "create_voice", "✅ إنشاء قناة صوتية", channel.mention, category="log_channel")

    @app_commands.command(name="delete_voice", description="حذف قناة صوتية")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def delete_voice(self, interaction: discord.Interaction, channel: discord.VoiceChannel | None = None, confirm: bool = False):
        if not confirm:
            return await self._reply(interaction, "delete_voice", "⚠️ تأكيد حذف القناة الصوتية", "هذا الإجراء نهائي. أعد الأمر مع `confirm: True` للمتابعة.", category="log_channel", ephemeral=True)
        return await self._channel_action(interaction, "delete_voice", "delete", channel)

    @app_commands.command(name="rename_voice", description="إعادة تسمية قناة صوتية")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def rename_voice(self, interaction: discord.Interaction, name: str, channel: discord.VoiceChannel | None = None):
        return await self._channel_action(interaction, "rename_voice", "rename", channel, name)

    @app_commands.command(name="move_voice", description="تغيير موضع قناة صوتية")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(manage_channels=True)
    async def move_voice(self, interaction: discord.Interaction, position: app_commands.Range[int, 0, 500], channel: discord.VoiceChannel | None = None):
        return await self._channel_action(interaction, "move_voice", "move", channel, str(position))

    @app_commands.command(name="mod_stats", description="إحصاءات التحذيرات للمشرف")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(view_audit_log=True)
    async def mod_stats(self, interaction: discord.Interaction, moderator: discord.User | None = None):
        target = moderator or interaction.user
        async with connect() as db:
            async with db.execute("SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND moderator_id = ?", (interaction.guild.id, target.id)) as cur:
                count = (await cur.fetchone())[0]
        return await self._reply(interaction, "mod_stats", "📊 إحصاءات المشرف", f"{target.mention}: **{count}** تحذيراً", category="log_sanctions")

    @app_commands.command(name="undo_action", description="عكس آخر تحذير أو تايم أوت")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def undo_action(self, interaction: discord.Interaction, member: discord.Member):
        try:
            await member.timeout(None, reason=f"undo_action by {interaction.user}")
            async with connect() as db:
                await db.execute("DELETE FROM warnings WHERE id = (SELECT id FROM warnings WHERE guild_id = ? AND user_id = ? ORDER BY id DESC LIMIT 1)", (interaction.guild.id, member.id))
                await db.commit()
        except (discord.Forbidden, discord.HTTPException):
            return await self._error(interaction, "undo_action", "تعذر عكس آخر إجراء.")
        return await self._reply(interaction, "undo_action", "↩️ تم العكس", f"تم رفع التايم أوت وحذف آخر تحذير لـ {member.mention}.", category="log_sanctions")

    @app_commands.command(name="security_report", description="تقرير أمان السيرفر")
    @app_commands.check(tools_policy_check)
    @app_commands.checks.has_permissions(administrator=True)
    async def security_report(self, interaction: discord.Interaction):
        admins = [r.mention for r in interaction.guild.roles if r.permissions.administrator]
        settings = await get_guild_settings(interaction.guild.id)
        configured = settings.get("settings", {}) if isinstance(settings, dict) else {}
        return await self._reply(interaction, "security_report", "🛡️ تقرير الأمان", f"Anti-nuke: `{bool(configured.get('anti_nuke', True))}`", category="log_server", fields=[("رتب Administrator", ", ".join(admins)[:1000] or "لا توجد", False), ("التحقق", str(interaction.guild.verification_level), True), ("2FA", "مفعل" if interaction.guild.mfa_level else "غير مفعل", True)])


async def setup(bot: commands.Bot):
    await bot.add_cog(ToolsChannelsCog(bot))
