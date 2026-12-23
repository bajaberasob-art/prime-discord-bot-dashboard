"""Discord channel operations shared by slash commands and P1."""
import re

import discord


def normalize_discord_name(value: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\-\u0600-\u06FF ]", "", str(value)).strip().lower().replace(" ", "-")
    if not clean or len(clean) > 90:
        raise ValueError("invalid_discord_name")
    return clean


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


def check_summon(channel, actor, bot_member, member, *, everyone):
    if not isinstance(channel, discord.TextChannel) or bot_member is None:
        raise PermissionError("summon_requires_text_channel")
    if everyone == (member is not None):
        raise ValueError("summon_select_one_target")
    for sender in (actor, bot_member):
        permissions = channel.permissions_for(sender)
        if not (permissions.view_channel and permissions.send_messages and permissions.manage_messages):
            raise PermissionError("summon_missing_permissions")
        if everyone and not permissions.mention_everyone:
            raise PermissionError("summon_missing_mention_everyone")
    if member is not None and (member.guild.id != channel.guild.id or member.bot
                               or not channel.permissions_for(member).view_channel):
        raise PermissionError("summon_member_unavailable")


async def summon(channel, actor, bot_member, member=None, *, everyone=False):
    check_summon(channel, actor, bot_member, member, everyone=everyone)
    return await channel.send(
        "@everyone" if everyone else member.mention,
        allowed_mentions=discord.AllowedMentions(
            everyone=everyone, users=[member] if member else False, roles=False, replied_user=False,
        ),
    )
