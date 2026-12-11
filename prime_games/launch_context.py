"""Explicit launch boundary shared by slash interactions and chat shortcuts.

Only initial public game launches use this context. Actual button and modal
callbacks always receive real Discord interactions.
"""
import discord


class LaunchContext:
    def __init__(self, *, interaction=None, message=None):
        if (interaction is None)==(message is None):
            raise ValueError("exactly_one_origin")
        self.interaction=interaction
        self.message=message
        origin=interaction if interaction is not None else message
        self.guild=origin.guild
        self.channel=origin.channel
        self.user=interaction.user if interaction is not None else message.author
        self.guild_id=self.guild.id if self.guild else None
        self.channel_id=self.channel.id if self.channel else None
        self.permissions=(interaction.permissions if interaction is not None else
                          self.channel.permissions_for(self.user) if self.guild else None)

    @classmethod
    def from_origin(cls,origin):
        return origin if isinstance(origin,cls) else cls(interaction=origin)

    async def ack(self,*,public=False):
        if self.interaction is not None and not self.interaction.response.is_done():
            await self.interaction.response.defer(thinking=True,ephemeral=not public)

    async def notify(self,text):
        if self.interaction is not None:
            if self.interaction.response.is_done():
                return await self.interaction.followup.send(text,ephemeral=True)
            return await self.interaction.response.send_message(text,ephemeral=True)
        return await self.channel.send(text,allowed_mentions=discord.AllowedMentions.none(),delete_after=12)

    async def publish(self,**kwargs):
        if self.interaction is not None:
            return await self.interaction.followup.send(**kwargs,wait=True,ephemeral=False)
        return await self.channel.send(**kwargs)
