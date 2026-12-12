"""Shared, policy-checked launch adapter for pre-existing realtime games."""
import asyncio
import discord
from PIL import ImageDraw
from database import connect
from command_policy_service import ensure_command_policy,CommandPolicyDenied
from game_engine import create_luxury_canvas,draw_arabic_text,_font,image_to_file
from prime_games.arcade_settings import is_enabled
from prime_games.legacy_library import LEGACY_GAMES
from prime_games.banner_assets import banner_file
from prime_games.launch_context import LaunchContext
from prime_games.game_catalog import catalog,game_entry


async def allowed(interaction,key):
    context=LaunchContext.from_origin(interaction)
    interaction=context
    if interaction.guild_id is None or not isinstance(interaction.user,discord.Member) or interaction.user.bot:
        error="اللعبة متاحة داخل السيرفر فقط."
    else:
        async with connect() as db:
            enabled=await is_enabled(db,interaction.guild_id,key)
        error=None if enabled else "هذه اللعبة معطلة من الداشبورد."
        if enabled:
            try:
                await ensure_command_policy(interaction.guild_id,key,interaction.user,interaction.channel_id)
            except CommandPolicyDenied:
                error="ليس لديك صلاحية تشغيل هذه اللعبة في القناة."
    if error:
        await context.notify(error)
        return False
    return True


async def publish_legacy_lobby(interaction,lobby,key):
    """One rendering/ACK path for slash entry and the Arcade launcher."""
    context=LaunchContext.from_origin(interaction)
    await context.ack(public=True)
    lobby.game_name=(await game_entry(context.guild_id,"live",key))["name"]
    from prime_games.ai_policy import policy,configure_lobby
    configure_lobby(lobby,await policy(context.guild_id,"live",key))
    original=lobby.on_start_callback
    async def guarded(start_interaction,players):
        if not await allowed(start_interaction,key):
            raise PermissionError("arcade_launch_denied")
        from prime_games.computer_seats import is_ai
        latest=await policy(context.guild_id,"live",key)
        computers=sum(is_ai(p) for p in players)
        if computers and (not latest["enabled"] or computers>latest["max_bots"]):raise PermissionError("ai_policy_changed")
        await original(start_interaction,players)
    lobby.on_start_callback=guarded
    art=await lobby.render_lobby_file()
    try:
        message=await context.publish(embed=lobby.lobby_embed(),file=art,view=lobby)
    finally:
        art.close()
    await lobby.bind_message(message)


def legacy_art(key):
    approved = banner_file(key, "prime-live-game.png")
    if approved is not None:
        return approved
    name,_,minimum,maximum,accent,title=LEGACY_GAMES[key]
    image=create_luxury_canvas(1200,520,title,"PRIME ARCADE / REALTIME MULTIPLAYER",accent=accent)
    draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((70,155,1130,450),radius=36,fill="#131F34",outline=accent,width=3)
    draw_arabic_text(draw,(600,205),name,font=_font(40,True),fill="#F5F7FF",anchor="mm")
    for i in range(min(8,maximum)):
        x=600-(min(8,maximum)*90)//2+i*90
        draw.ellipse((x,260,x+68,328),fill="#263B56",outline=accent,width=4)
        draw.text((x+34,294),str(i+1),font=_font(25,True),fill=accent,anchor="mm")
    draw.text((600,390),f"{minimum}-{maximum} PLAYERS  /  LIVE ARENA",font=_font(26,True),fill=accent,anchor="mm")
    return image_to_file(image,"prime-live-game.png")


class LegacyLibraryView(discord.ui.View):
    def __init__(self,bot,owner_id,guild_id,profiles=None):
        super().__init__(timeout=180)
        self.bot=bot;self.owner_id=owner_id;self.guild_id=guild_id
        self.profiles=profiles or {}
        self.selected=next(iter(LEGACY_GAMES))
        self.lock=asyncio.Lock()
        self.select=discord.ui.Select(row=0,placeholder="اختر اللعبة الجماعية",options=self.options())
        self.select.callback=self.change
        self.add_item(self.select)
        launch=discord.ui.Button(label="فتح غرفة اللعبة",row=1,style=discord.ButtonStyle.success)
        launch.callback=self.launch;self.add_item(launch)

    def options(self):
        return [discord.SelectOption(label=(self.profiles.get(key,{}).get("name",item[0])+(" · معطلة" if not self.profiles.get(key,{}).get("enabled",True) else ""))[:100],value=key,description=f"{item[2]}–{item[3]} لاعبين",default=key==self.selected) for key,item in LEGACY_GAMES.items()]

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.owner_id or interaction.guild_id!=self.guild_id:
            await interaction.response.send_message("هذه الواجهة خاصة بصاحبها.",ephemeral=True)
            return False
        return True

    def embed(self):
        name,_,minimum,maximum,accent,_=LEGACY_GAMES[self.selected]
        embed=discord.Embed(title=f"PRIME ARCADE | {self.profiles.get(self.selected,{}).get('name',name)}",description=f"**{minimum}–{maximum} لاعبين**\nاختر اللعبة ثم افتح غرفة المحرك اللحظي. هذه الألعاب لا تدعم استعادة الجولة بعد إعادة تشغيل البوت.",color=int(accent[1:],16))
        embed.set_image(url="attachment://prime-live-game.png")
        return embed

    async def change(self,interaction):
        chosen=self.select.values[0]
        await interaction.response.defer()
        async with self.lock:
            self.selected=chosen
            self.profiles={r["key"]:r for r in await catalog(interaction.guild_id) if r["family"]=="live"}
            self.select.options=self.options()
            from prime_games.studio_assets import cover_file
            art=await cover_file(self.guild_id,chosen,"prime-live-game.png") or await asyncio.to_thread(legacy_art,chosen)
            await interaction.edit_original_response(embed=self.embed(),attachments=[art],view=self)

    async def launch(self,interaction):
        if self.lock.locked():
            return await interaction.response.send_message("هناك عملية قيد التنفيذ.",ephemeral=True)
        async with self.lock:
            cog=self.bot.get_cog(LEGACY_GAMES[self.selected][1])
            if not cog or not hasattr(cog,"launch_arcade"):
                return await interaction.response.send_message("هذه اللعبة غير محملة.",ephemeral=True)
            await cog.launch_arcade(interaction)


async def open_legacy_library(interaction):
    if interaction.guild_id is None:
        return await interaction.response.send_message("داخل السيرفر فقط.",ephemeral=True)
    await interaction.response.defer(thinking=True,ephemeral=True)
    view=LegacyLibraryView(interaction.client,interaction.user.id,interaction.guild_id,{r["key"]:r for r in await catalog(interaction.guild_id) if r["family"]=="live"})
    from prime_games.studio_assets import cover_file
    art=await cover_file(interaction.guild_id,view.selected,"prime-live-game.png") or await asyncio.to_thread(legacy_art,view.selected)
    await interaction.followup.send(embed=view.embed(),file=art,view=view,ephemeral=True)
