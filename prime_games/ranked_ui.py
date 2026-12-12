"""Consent gate for competitive duels; no rank changes before both accept."""
import asyncio
import discord
from prime_games.ranked import GAMES,standings,season,player_rank,history
from command_policy_service import ensure_command_policy,CommandPolicyDenied
from prime_games.game_catalog import game_entry

async def allowed(guild_id,channel_id,key,member):
    if member.bot or not (await game_entry(guild_id,"room",key))["enabled"]:return False
    try:await ensure_command_policy(guild_id,key,member,channel_id)
    except CommandPolicyDenied:return False
    return True

class RankedChallenge(discord.ui.View):
    def __init__(self,cog,host,opponent,key,guild_id,channel_id):
        super().__init__(timeout=90)
        self.cog=cog;self.host=host;self.opponent=opponent;self.key=key
        self.guild_id=guild_id;self.channel_id=channel_id;self.lock=asyncio.Lock()
        self.done=False;self.message=None

    @discord.ui.button(label="قبول Ranked",style=discord.ButtonStyle.success)
    async def accept(self,i,b):
        async with self.lock:
            if i.user.id!=self.opponent.id or i.guild_id!=self.guild_id or i.channel_id!=self.channel_id:
                return await i.response.send_message("هذا التحدي مخصص للخصم المحدد.",ephemeral=True)
            if self.done:return await i.response.send_message("انتهى التحدي.",ephemeral=True)
            await i.response.defer(ephemeral=True,thinking=True)
            if not await allowed(self.guild_id,self.channel_id,self.key,i.user) or not await allowed(self.guild_id,self.channel_id,self.key,self.host):
                return await i.followup.send("اللعبة غير مسموحة لأحد المشاركين.",ephemeral=True)
            self.done=True;self.stop()
            try:await self.message.edit(content="تم قبول التحدي التنافسي.",view=None)
            except discord.HTTPException:pass
            await self.cog._start_duel(i,self.host,self.key,ranked=True)

    @discord.ui.button(label="رفض / إلغاء",style=discord.ButtonStyle.secondary)
    async def decline(self,i,b):
        async with self.lock:
            if i.user.id not in {self.opponent.id,self.host.id}:return await i.response.send_message("هذا التحدي ليس لك.",ephemeral=True)
            if self.done:return await i.response.send_message("انتهى التحدي.",ephemeral=True)
            self.done=True;self.stop();await i.response.edit_message(content="أُلغي التحدي التنافسي.",view=None)

    async def on_timeout(self):
        async with self.lock:
            if self.done:return
            self.done=True
            if self.message:
                try:await self.message.edit(content="انتهت صلاحية التحدي التنافسي.",view=None)
                except discord.HTTPException:pass

async def challenge(cog,i,opponent,key):
    if i.guild_id is None or i.channel is None or key not in GAMES or opponent.bot or opponent.id==i.user.id:
        return await i.response.send_message("اختر لعبة تنافسية وعضوًا حقيقيًا آخر.",ephemeral=True)
    await i.response.defer(ephemeral=True,thinking=True)
    if not await allowed(i.guild_id,i.channel_id,key,i.user) or not await allowed(i.guild_id,i.channel_id,key,opponent):
        return await i.followup.send("اللعبة غير مسموحة لأحد المشاركين.",ephemeral=True)
    from prime_games.registry import registry
    v=RankedChallenge(cog,i.user,opponent,key,i.guild_id,i.channel_id)
    v.message=await i.channel.send(f"⚔️ {i.user.mention} يتحدى {opponent.mention} في **{registry.get(key).name}** · Ranked {season()} · قواعد موحدة",view=v,allowed_mentions=discord.AllowedMentions(users=[opponent]))
    await i.followup.send("أرسلت التحدي؛ لا تبدأ المباراة إلا بقبول خصمك.",ephemeral=True)
