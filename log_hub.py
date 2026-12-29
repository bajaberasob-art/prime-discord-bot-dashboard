"""A private Discord log channel with a pinned directory and durable thread IDs."""
import asyncio
from collections import defaultdict

import discord

import database

SECTIONS = {
    "messages": "💬 الرسائل والمحتوى",
    "safety": "🛡️ الأمان والعقوبات",
    "roles": "🎭 الرتب والصلاحيات",
    "members": "👥 حركة الأعضاء",
    "channels": "🧵 القنوات والثريدات",
    "voice": "🎙️ الصوت والبث",
    "server": "🏰 تعديلات السيرفر",
    "invites": "🔗 الدعوات",
    "reactions": "✨ التفاعلات",
    "integrations": "🤖 الإضافات والبوتات",
    "tickets": "🎫 التذاكر",
    "audit": "📋 متنوع وتدقيق الإدارة",
}
DESTINATIONS = {
    "log_message": "messages", "log_sanctions": "safety", "log_violations": "safety",
    "log_automod": "safety", "log_roles": "roles", "log_member": "members",
    "log_channel": "channels", "log_voice": "voice", "log_server": "server",
    "log_invites": "invites", "log_react": "reactions", "log_ticket": "tickets",
    "log_security": "audit",
}
REASON = "AIGES • فهرس سجلات المراقبة"


def destination(category, event):
    if event in {"webhook_update", "integration_update", "bot_add"}:
        return "integrations"
    return DESTINATIONS[category]


def check_parent(channel, *, setup=False):
    if not isinstance(channel, discord.TextChannel) or channel.is_news():
        raise ValueError("اختر قناة نصية عادية للسجلات.")
    if channel.permissions_for(channel.guild.default_role).view_channel:
        raise PermissionError("أخفِ قناة السجلات عن @everyone وحدّد رتب الإدارة التي تستطيع رؤيتها.")
    if channel.guild.me is None:
        raise PermissionError("تعذّر التحقق من عضوية البوت في السيرفر.")
    permissions = channel.permissions_for(channel.guild.me)
    required = ["view_channel", "send_messages_in_threads", "embed_links"]
    if setup:
        required.extend(["create_public_threads", "send_messages", "read_message_history", "pin_messages"])
    missing = [key.replace("_", " ").title() for key in required if not getattr(permissions, key, False)]
    if missing:
        raise PermissionError("يحتاج البوت صلاحيات " + "، ".join(missing))


def directory(guild, ids):
    links = [f"**[{label}](https://discord.com/channels/{guild.id}/{ids[key]})**"
             for key, label in SECTIONS.items() if key in ids]
    embed = discord.Embed(title="📋 فهرس سجلات المراقبة", color=0xD9AD61,
                          description="اضغط على اسم السجل لفتح الثريد.\n\n" + "\n\n".join(links))
    embed.set_footer(text=f"AIGES  •  {guild.name}  •  {len(links)} سجل")
    return embed


class LogHub:
    def __init__(self):
        self.locks = defaultdict(asyncio.Lock)
        self._items = {}
        self.preparing = set()

    async def items(self, guild_id, channel_id):
        key = (guild_id, channel_id)
        if key not in self._items:
            async with database.connect() as db:
                async with db.execute(
                    "SELECT section, discord_id FROM logging_hub_items WHERE guild_id=? AND channel_id=?", key
                ) as cursor:
                    self._items.setdefault(key, dict(await cursor.fetchall()))
        return self._items[key]

    async def _remember(self, parent, ids, section, discord_id):
        async with database.connect() as db:
            await db.execute(
                """INSERT INTO logging_hub_items VALUES (?, ?, ?, ?)
                   ON CONFLICT(guild_id, channel_id, section) DO UPDATE SET discord_id=excluded.discord_id""",
                (parent.guild.id, parent.id, section, discord_id),
            )
            await db.commit()
        ids[section] = discord_id

    async def _thread(self, parent, ids, section):
        guild = parent.guild
        thread_id = ids.get(section)
        if thread_id:
            thread = guild.get_thread(thread_id)
            if thread is None:
                try:
                    thread = await guild.fetch_channel(thread_id)
                except discord.NotFound:
                    thread = None
            if thread is not None:
                if (not isinstance(thread, discord.Thread) or thread.parent_id != parent.id
                        or thread.owner_id != guild.me.id or thread.type != discord.ChannelType.public_thread):
                    raise PermissionError("تعذّر التحقق من ملكية الثريد أو قناته.")
                return thread
        check_parent(parent, setup=True)
        thread = await parent.create_thread(name=SECTIONS[section], type=discord.ChannelType.public_thread,
                                            reason=REASON)
        await self._remember(parent, ids, section, thread.id)
        return thread

    async def _publish(self, parent, ids):
        message = None
        if ids.get("index"):
            try:
                message = await parent.fetch_message(ids["index"])
            except discord.NotFound:
                pass
        embed = directory(parent.guild, ids)
        if message is None or message.author.id != parent.guild.me.id:
            message = await parent.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            await self._remember(parent, ids, "index", message.id)
        else:
            await message.edit(embed=embed, allowed_mentions=discord.AllowedMentions.none())
        if not message.pinned:
            await message.pin(reason=REASON)

    async def configure(self, guild, parent, settings):
        if parent.guild.id != guild.id:
            raise ValueError("اختر قناة من هذا السيرفر.")
        async with self.locks[guild.id]:
            check_parent(parent, setup=True)
            self.preparing.add(parent.id)
            try:
                ids = await self.items(guild.id, parent.id)
                for section in SECTIONS:
                    await self._thread(parent, ids, section)
                check_parent(parent, setup=True)
                await self._publish(parent, ids)
                routes = dict.fromkeys(database.LOG_ROUTING_KEYS, parent.id)
                return await database.set_logging_channels(guild.id, routes, settings, hub_channel_id=parent.id)
            finally:
                self.preparing.discard(parent.id)

    async def deliver(self, parent, section, embed):
        guild = parent.guild
        async with self.locks[guild.id]:
            check_parent(parent)
            if (await database.get_logging_channels(guild.id)).get("hub_channel_id") != parent.id:
                raise PermissionError("تغيّرت وجهة السجلات أثناء الإرسال.")
            ids = await self.items(guild.id, parent.id)
            previous = ids.get(section)
            thread = await self._thread(parent, ids, section)
            if thread.id != previous:
                await self._publish(parent, ids)
            if thread.locked:
                raise PermissionError("الثريد مقفل. افتح القفل لاستئناف التسجيل.")
            if thread.archived:
                thread = await thread.edit(archived=False, reason=REASON)
        check_parent(parent)
        if ids.get("index"):
            url = f"https://discord.com/channels/{guild.id}/{parent.id}/{ids['index']}"
            link = f"\n\n[↩ فهرس السجلات]({url})"
            if len(embed) + len(link) <= 6000 and len(embed.description or "") + len(link) <= 4096:
                embed.description = (embed.description or "") + link
        await thread.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
