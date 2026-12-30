"""Discord channel operations shared by slash commands and P1."""
import re
import unicodedata

import discord

from server_command_access import administrator

SUMMON_ERRORS = {
    "summon_admin_required": "أمر الاستدعاء يتطلب صلاحية Administrator.",
    "summon_target_required": "اختر عضوًا واحدًا من هذا السيرفر للاستدعاء على الخاص.",
    "summon_dm_blocked": "تعذر إرسال الاستدعاء على الخاص. قد تكون رسائل العضو مغلقة.",
    "summon_dm_unconfirmed": "تعذر تأكيد إرسال الاستدعاء على الخاص.",
}


class SummonError(PermissionError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(SUMMON_ERRORS[code])


def normalize_discord_name(value: str) -> str:
    clean = literal_channel_name(value, text_channel=True)
    if len(clean) > 90:
        raise ValueError("invalid_discord_name")
    return clean.lower() if clean.isascii() else clean


def literal_channel_name(value: str, *, text_channel=False) -> str:
    name = str(value).strip()
    if text_channel:
        name = re.sub(r'\s+', '-', name)
    if not name or len(name) > 100 or any(unicodedata.category(ch) in {'Cc', 'Cs'} or (unicodedata.category(ch) == 'Cf' and ch not in '\u200c\u200d') for ch in name):
        raise ValueError('invalid_discord_name')
    return name


async def rename_channel(target, name, *, reason):
    name = name.strip()
    if not name or len(name) > 100 or any(ord(char) < 32 for char in name):
        raise ValueError("invalid_channel_name")
    updated = await target.edit(name=name, reason=reason)
    if not updated or updated.id != target.id or updated.name != name:
        raise RuntimeError("discord_channel_rename_not_confirmed")
    return updated


async def set_channel_topic(target, topic, *, reason):
    if not isinstance(target, discord.TextChannel) or len(topic) > 1024:
        raise ValueError("invalid_channel_topic")
    updated = await target.edit(topic=topic, reason=reason)
    if not updated or updated.id != target.id or updated.topic != topic:
        raise RuntimeError("discord_channel_topic_not_confirmed")
    return updated


def check_summon(channel, actor, member, *, everyone=False):
    guild = getattr(channel, "guild", None)
    if not administrator(guild, actor):
        raise SummonError("summon_admin_required")
    if everyone or member is None or member.guild.id != guild.id or member.bot:
        raise SummonError("summon_target_required")


async def summon(channel, actor, member=None, *, everyone=False, reason=None):
    check_summon(channel, actor, member, everyone=everyone)
    embed = discord.Embed(
        title="📩 استدعاء من إدارة السيرفر",
        description=f"طلبت منك إدارة **{discord.utils.escape_markdown(channel.guild.name)}** مراجعتها.",
        color=0x8B5CF6,
    )
    if reason:
        embed.add_field(name="سبب الاستدعاء", value=reason[:1024], inline=False)
    if getattr(channel, "jump_url", None) and channel.permissions_for(member).view_channel:
        embed.add_field(name="القناة", value=f"[افتح القناة]({channel.jump_url})", inline=False)
    try:
        return await member.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.Forbidden as error:
        raise SummonError("summon_dm_blocked") from error
    except discord.HTTPException as error:
        raise SummonError("summon_dm_unconfirmed") from error
