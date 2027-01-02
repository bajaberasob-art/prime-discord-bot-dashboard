"""Profile command and the short-lived entry point to the customization store.

This cog is separate from rank_commands: /profile never changes XP and never
uses the standard rank-card renderer. The web store URL can be configured
independently of the dashboard origin.
"""
from __future__ import annotations

from interaction_runtime import mark_manual_response
from datetime import datetime
import logging
import aiges_icons as art
from aigon import activity_routes as activity
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import discord
from discord import app_commands
from discord.ext import commands

import profile_store_db
from interaction_runtime import send_interaction_message
from profile_card_generator import generate_profile_card
from profile_card_service import build_profile_card_data

logger = logging.getLogger("PrimeProfile")
_origin = (os.getenv("DASHBOARD_BASE_URL", "").strip() or
           os.getenv("RENDER_EXTERNAL_URL", "").strip() or "https://prime-panel.discloud.app")
PROFILE_STORE_URL = os.getenv("PROFILE_STORE_URL", "").strip() or _origin.rstrip("/") + "/profile-store"


def _session_url(raw_token: str) -> str:
    """Add the temporary token to the configured public shop URL."""
    base = PROFILE_STORE_URL
    parts = urlsplit(base)
    if (not parts.hostname or parts.username is not None or
            (parts.scheme != "https" and not (parts.scheme == "http" and
                                              parts.hostname in {"localhost", "127.0.0.1", "::1"}))):
        raise ValueError("PROFILE_STORE_URL must be a secure HTTPS URL")
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
             if key != "token"]
    query.append(("token", raw_token))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


class ProfileStoreLinkView(discord.ui.View):
    """A private link can be reissued without reposting the public card."""

    def __init__(self, url: str, owner_id: int, guild_id: int, token_hash: str):
        super().__init__(timeout=30 * 60)
        self.owner_id, self.guild_id = owner_id, guild_id
        self.token_hash = token_hash
        self.add_item(discord.ui.Button(label="افتح متجر AIGES", style=discord.ButtonStyle.link,
                                        url=url, row=0))

    @discord.ui.button(label="تجديد الرابط", style=discord.ButtonStyle.secondary, emoji="🔄", row=1)
    @mark_manual_response
    async def renew(self, interaction, button):
        await _issue_link(interaction, self.owner_id, self.guild_id, replace_hash=self.token_hash)


async def _issue_link(interaction, owner_id, guild_id, *, replace_hash=None):
    if interaction.user.id != owner_id:
        return await send_interaction_message(
            interaction, "زر التخصيص متاح لصاحب بطاقة البروفايل فقط.", ephemeral=True)
    if not interaction.guild or interaction.guild.id != guild_id:
        return await send_interaction_message(
            interaction, "افتح بطاقتك من السيرفر نفسه ثم حاول مجددًا.", ephemeral=True)
    try:
        await interaction.response.defer(ephemeral=True, thinking=not replace_hash)
        raw_token, expires = await profile_store_db.create_profile_store_session(
            guild_id, owner_id, replace_hash=replace_hash)
        stamp = int(datetime.fromisoformat(expires.replace("Z", "+00:00")).timestamp())
        view = ProfileStoreLinkView(_session_url(raw_token), owner_id, guild_id,
                                    profile_store_db.hash_session_token(raw_token))
        message = (f"**AIGES  ·  تخصيص البروفايل**\n"
                   f"رابط خاص للاستخدام مرة واحدة. تنتهي الجلسة <t:{stamp}:R> (<t:{stamp}:t>).\n"
                   "إذا قفلت المتجر، اضغط «تجديد الرابط». لا تشارك الرابط مع أحد.")
        await interaction.edit_original_response(content=message, view=view)
        return
    except profile_store_db.ProfileStoreDisabled:
        error = "متجر تخصيص البطاقات متوقف مؤقتًا من الإدارة."
    except Exception as exc:
        logger.warning("Profile link failed guild=%s user=%s type=%s", guild_id, owner_id, type(exc).__name__)
        error = "تعذر إنشاء الرابط الخاص الآن. حاول مجددًا من زر تخصيص البروفايل."
    await send_interaction_message(interaction, error, ephemeral=True)


class ProfileCardView(discord.ui.View):
    def __init__(self, owner_id: int, guild_id: int):
        super().__init__(timeout=30 * 60)
        self.owner_id = int(owner_id)
        self.guild_id = int(guild_id)
        for button, key in ((self.weekly, "rank_level"), (self.aigon_shop, "shop_browse"), (self.edit_profile, "ui_edit")):
            if art.emoji(key):
                button.emoji = art.emoji(key)

    @discord.ui.button(label="نشاطي هذا الأسبوع",style=discord.ButtonStyle.secondary)
    @mark_manual_response
    async def weekly(self,interaction,button):
        from member_insights import report
        await report(interaction,self.owner_id,self.guild_id,"profile",7)

    @discord.ui.button(label="متجر الألوان والرتب",style=discord.ButtonStyle.secondary,emoji="🛍️")
    @mark_manual_response
    async def aigon_shop(self,interaction,button):
        if interaction.user.id != self.owner_id or interaction.guild_id != self.guild_id:
            return await send_interaction_message(interaction,"هذا الزر لصاحب البطاقة فقط.",ephemeral=True)
        try:
            from aigon import store
            data=await store.shop(self.guild_id)
            if not data["message"] or not data["channel"]:
                return await send_interaction_message(interaction,"متجر الألوان والرتب غير منشور.",ephemeral=True)
            url=f"https://discord.com/channels/{self.guild_id}/{data['channel']}/{data['message']}"
            await send_interaction_message(interaction,f"[افتح متجر AIGON]({url})",ephemeral=True)
        except Exception:
            logger.exception("AIGON profile link failed")
            await send_interaction_message(interaction,"تعذّر فتح متجر الألوان.",ephemeral=True)

    @discord.ui.button(
        label="تخصيص البروفايل",
        style=discord.ButtonStyle.primary,
        emoji="🎨",
        custom_id="prime:profile-card:edit",
    )
    @mark_manual_response
    async def edit_profile(self, interaction: discord.Interaction, button: discord.ui.Button):
        await _issue_link(interaction, self.owner_id, self.guild_id)


class ProfileCommands(commands.Cog):
    """Independent vertical, horizontal, compact, square and split profile cards."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def _build_card(self, guild: discord.Guild, member: discord.Member):
        profile, configuration = await build_profile_card_data(guild, member)
        return await generate_profile_card(member, profile, configuration)

    async def _send_profile(
        self,
        *,
        guild: discord.Guild,
        target: discord.Member,
        requester_id: int,
        send_method,
    ) -> None:
        if getattr(target, "bot", False):
            raise ValueError("لا تتوفر بطاقة بروفايل لحسابات البوتات.")
        image = await self._build_card(guild, target)
        attachment = discord.File(image, filename=f"aiges-profile-{target.id}.png")
        view = ProfileCardView(target.id, guild.id) if int(target.id) == int(requester_id) else None
        try:
            await send_method(file=attachment, view=view,
                              allowed_mentions=discord.AllowedMentions.none())
        finally:
            attachment.close()
            image.close()

    @app_commands.command(name="profile", description="عرض البروفايل")
    @app_commands.guild_only()
    @app_commands.describe(member="العضو المطلوب، أو اتركه فارغاً لعرض بطاقتك")
    async def profile_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ):
        guild = interaction.guild
        if guild is None:
            await send_interaction_message(
                interaction, "أمر البروفايل متاح داخل السيرفر فقط.", ephemeral=True,
            )
            return
        target = member or interaction.user
        if not isinstance(target, discord.Member):
            try:
                target = guild.get_member(int(target.id)) or await guild.fetch_member(int(target.id))
            except Exception:
                await send_interaction_message(
                    interaction, "تعذر العثور على العضو المطلوب داخل السيرفر.", ephemeral=True,
                )
                return
        try:
            await interaction.response.defer(thinking=True)
            await self._send_profile(
                guild=guild,
                target=target,
                requester_id=interaction.user.id,
                send_method=lambda **kwargs: activity.deliver(interaction, lambda **p: send_interaction_message(interaction, **p), **kwargs),
            )
        except ValueError as error:
            await send_interaction_message(interaction, str(error), ephemeral=True)
        except Exception:
            logger.exception("Profile command failed guild=%s", getattr(guild, "id", None))
            await send_interaction_message(
                interaction, "تعذر إنشاء بطاقة البروفايل الآن؛ حاول مجدداً لاحقاً.",
                ephemeral=True,
            )

    @commands.command(name="profile", aliases=["بروف", "A", "a", "P", "p"], ignore_extra=False)
    @commands.guild_only()
    async def profile_prefix(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None,
    ):
        target = member or ctx.author
        try:
            async with ctx.typing():
                await self._send_profile(
                    guild=ctx.guild,
                    target=target,
                    requester_id=ctx.author.id,
                    send_method=lambda **kwargs: activity.deliver(ctx, ctx.send, **kwargs),
                )
        except ValueError as error:
            await ctx.send(str(error), allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception("Prefix profile command failed guild=%s", getattr(ctx.guild, "id", None))
            await ctx.send(
                "تعذر إنشاء بطاقة البروفايل الآن؛ حاول مجدداً لاحقاً.",
                allowed_mentions=discord.AllowedMentions.none(),
            )

    async def cog_command_error(self, ctx: commands.Context, error: commands.CommandError):
        if isinstance(error, activity.Handled):
            return
        original = getattr(error, "original", error)
        if isinstance(original, commands.NoPrivateMessage):
            message = "أمر البروفايل متاح داخل السيرفرات فقط."
        elif isinstance(original, commands.MemberNotFound):
            message = "لم أجد هذا العضو؛ استخدم منشن أو اترك الحقل فارغاً."
        else:
            logger.exception("Profile prefix command error", exc_info=original)
            message = "تعذر تنفيذ أمر البروفايل؛ حاول مجدداً لاحقاً."
        try:
            await ctx.send(message, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            logger.warning("Could not send profile command error")


async def setup(bot: commands.Bot):
    await bot.add_cog(ProfileCommands(bot))


async def publish_profile_command(bot, guild=None) -> bool:
    """Upsert only /profile without replacing unrelated Discord commands."""
    try:
        command = bot.tree.get_command("profile")
        if command is None:
            raise RuntimeError("local /profile command is missing")
        fields = ("name", "description", "type", "options",
                  "default_member_permissions", "dm_permission")
        payload = command.to_dict(bot.tree)
        remote = await bot.tree.fetch_commands(guild=guild)
        existing = {item.name: item for item in remote}
        previous = existing.get("profile")
        if previous and all(payload.get(key) == previous.to_dict().get(key) for key in fields):
            return True
        if guild is None:
            await bot.http.upsert_global_command(bot.application_id, payload)
        else:
            await bot.http.upsert_guild_command(bot.application_id, int(guild.id), payload)
        logger.info("PRIME /profile command registered")
        return True
    except Exception:
        logger.exception("Could not register /profile; unrelated commands were left untouched")
        return False
