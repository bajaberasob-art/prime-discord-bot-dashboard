"""Deliver dashboard announcements and relay posts from a configured channel."""

import asyncio
import json
import logging
import re

import discord
from discord.ext import commands, tasks

import dm_broadcast as store
from interaction_runtime import mark_manual_response
from server_command_access import administrator


logger = logging.getLogger("DMBroadcast")


class BroadcastSubscription(discord.ui.DynamicItem[discord.ui.Button],
                            template=r"aiges:dm-broadcast:(?P<action>join|leave):(?P<guild_id>[0-9]{15,22})"):
    def __init__(self, guild_id: int, action: str):
        self.guild_id = guild_id
        self.action = action
        super().__init__(discord.ui.Button(
            label="اشترك في الإعلانات" if action == "join" else "أوقف الإعلانات",
            custom_id=f"aiges:dm-broadcast:{action}:{guild_id}",
            style=discord.ButtonStyle.primary if action == "join" else discord.ButtonStyle.secondary,
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):
        return cls(int(match["guild_id"]), match["action"])

    @mark_manual_response
    async def callback(self, interaction: discord.Interaction):
        joining = self.action == "join"
        if joining and (interaction.guild_id != self.guild_id or interaction.user.bot):
            await interaction.response.send_message("اشترك من لوحة الإعلانات داخل السيرفر.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        await store.set_subscription(self.guild_id, interaction.user.id, joining)
        await interaction.followup.send(
            "اشتركت في إعلانات هذا السيرفر بالخاص." if joining else "أوقفت إعلانات هذا السيرفر بالخاص.",
            ephemeral=True,
        )


def subscription_view(guild_id: int, *, invitation=False):
    view = discord.ui.View(timeout=None)
    if invitation:
        view.add_item(BroadcastSubscription(guild_id, "join"))
    view.add_item(BroadcastSubscription(guild_id, "leave"))
    return view


class DMBroadcast(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        await store.ensure_schema()
        await store.recover_interrupted()
        self.bot.add_dynamic_items(BroadcastSubscription)
        self.worker.start()

    async def cog_unload(self):
        task = self.worker.get_task()
        self.worker.cancel()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        self.bot.remove_dynamic_items(BroadcastSubscription)

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await store.member_left(member.guild.id, member.id)

    @commands.Cog.listener()
    async def on_message(self, message):
        guild = message.guild
        if (guild is None or message.author.bot or message.webhook_id is not None
                or message.type not in (discord.MessageType.default, discord.MessageType.reply)
                or not isinstance(message.channel, discord.TextChannel)
                or not administrator(guild, message.author)):
            return
        body = message.clean_content.strip()[:4000]
        attachments = tuple(attachment.url for attachment in message.attachments[:10])
        if not body and not attachments:
            return
        all_members = await store.source_targets_all(guild.id, message.channel.id)
        if all_members is None:
            return

        recipient_ids = None
        if all_members:
            members = guild.members if guild.chunked else [member async for member in guild.fetch_members(limit=None)]
            recipient_ids = (member.id for member in members if not member.bot)
        await store.enqueue(
            guild.id, f"channel:{message.id}", message.author.id, "إعلان من إدارة السيرفر", body,
            recipient_ids=recipient_ids,
            channel_id=message.channel.id, attachments=attachments,
        )

    @tasks.loop(seconds=1)
    async def worker(self):
        try:
            delivery = await store.claim_delivery()
            if delivery is not None:
                try:
                    outcome = await self.deliver(delivery)
                except Exception:
                    logger.exception("Private announcement outcome could not be determined")
                    outcome = "uncertain"
                await store.finish_delivery(delivery["id"], delivery["member_id"], outcome)
        except Exception:
            logger.exception("Could not process a private announcement delivery")

    @worker.before_loop
    async def wait_until_ready(self):
        await self.bot.wait_until_ready()

    async def deliver(self, delivery):
        guild = self.bot.get_guild(delivery["guild_id"])
        member_id = delivery["member_id"]
        if guild is None:
            return "skipped"
        try:
            member = guild.get_member(member_id) or await guild.fetch_member(member_id)
        except discord.NotFound:
            return "skipped"
        except discord.HTTPException:
            return "failed"
        if member.bot or not await store.can_receive(
            guild.id, member_id, requires_subscription=bool(delivery["requires_subscription"]),
        ):
            return "skipped"
        try:
            appearance = json.loads(delivery.get("appearance") or "{}")
            if not isinstance(appearance, dict):
                appearance = {}
        except (ValueError, TypeError):
            appearance = {}
        color = appearance.get("color", "gold")
        color = store.ANNOUNCEMENT_COLORS.get(color if isinstance(color, str) else "gold", store.ANNOUNCEMENT_COLORS["gold"])
        embed = discord.Embed(
            title=delivery["title"],
            description=delivery["body"] or None,
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_author(name=guild.name, icon_url=guild.icon.url if guild.icon else None)
        embed.set_footer(text="AIGES | إعلان تجريبي" if appearance.get("test") else "AIGES | إعلان رسمي من إدارة السيرفر")
        if appearance.get("image_url"):
            embed.set_image(url=appearance["image_url"])
        links = []
        for index, url in enumerate(json.loads(delivery["attachments"]), 1):
            label = f"مرفق {index}"
            link = f"{label} · <{url}>"
            if len("\n".join([*links, link])) <= 2000:
                links.append(link)
            elif len(url) <= 1022 and len(embed) + len(label) + len(url) + 2 <= 5950:
                embed.add_field(name=label, value=f"<{url}>", inline=False)
        try:
            await member.send(
                # Keep subscription controls on the server invitation panel, not on DMs.
                content="\n".join(links) or None, embed=embed,
                allowed_mentions=discord.AllowedMentions.none(), nonce=f"aigdm:{delivery['delivery_id']:x}",
            )
        except discord.Forbidden:
            logger.info("Private announcement DM blocked (campaign=%s)", delivery["id"])
            return "blocked"
        except discord.HTTPException as error:
            logger.warning("Private announcement delivery failed (campaign=%s, HTTP=%s, code=%s)",
                           delivery["id"], error.status, error.code)
            return "uncertain" if error.status >= 500 else "failed"
        return "sent"


async def setup(bot):
    await bot.add_cog(DMBroadcast(bot))
