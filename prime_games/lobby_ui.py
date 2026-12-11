"""Discord adapter for the persistent PRIME ARCADE lobby domain."""
from __future__ import annotations

import asyncio
import logging
from weakref import WeakValueDictionary

import discord
from PIL import ImageDraw

from game_engine import create_luxury_canvas, draw_arabic_text, draw_glow_panel, draw_status_avatar, get_circular_avatar, image_to_file, _font
from prime_games.lobbies import change_membership, start_lobby, get_lobby
from prime_games.registry import registry
from prime_games.game_catalog import game_entry

logger = logging.getLogger(__name__)
_ROOM_LOCKS = WeakValueDictionary()


def room_lock(lobby_id):
    lock = _ROOM_LOCKS.get(lobby_id)
    if lock is None:
        lock=asyncio.Lock()
        _ROOM_LOCKS[lobby_id]=lock
    return lock

_ERRORS = {
    "lobby_unavailable": "هذه الغرفة مغلقة أو انتهت صلاحيتها.",
    "invite_required": "تحتاج رمز الدعوة الصحيح للانضمام.",
    "lobby_full": "اكتملت مقاعد الغرفة.",
    "host_must_cancel": "يمكن لقائد الغرفة إغلاقها بدلاً من المغادرة.",
    "game_disabled": "هذه اللعبة معطلة من إدارة السيرفر.",
    "host_only": "هذه العملية متاحة لقائد الغرفة فقط.",
    "not_enough_players": "انتظر اكتمال العدد المطلوب من اللاعبين.",
    "session_unavailable": "لم تعد المباراة متاحة.",
}


def lobby_embed(lobby, *, with_image=True):
    game = registry.get(lobby["game_key"])
    status = {"waiting": "في انتظار اللاعبين", "cancelled": "مغلقة", "started": "بدأت المباراة"}.get(lobby["status"], lobby["status"])
    embed = discord.Embed(title=f"PRIME ARCADE | {lobby.get('display_name',game.name)}", description=f"**{status}** · {len(lobby['players'])}/{lobby['capacity']} لاعب", color=0x7459EF)
    embed.add_field(name="نوع الغرفة", value="بالدعوة · رمز مطلوب" if lobby.get("locked") else "عامة")
    embed.add_field(name="القائد", value=f"<@{lobby['host_id']}>")
    embed.add_field(name="المكافأة", value="حسب إعدادات السيرفر وقت انتهاء المباراة")
    embed.add_field(name="اللاعبون", value="\n".join(f"<@{uid}>" for uid in lobby["players"]), inline=False)
    embed.set_footer(text="PRIME ARCADE • الغرفة محفوظة • تنتهي بعد 24 ساعة من الخمول")
    if with_image:
        embed.set_image(url="attachment://prime-arcade-room.png")
    return embed


def _render_room(lobby, avatars, names):
    canvas = create_luxury_canvas(1200, 600, "PRIME ARCADE", "MATCH LOBBY", accent="#8B5CF6")
    draw = ImageDraw.Draw(canvas)
    game = registry.get(lobby["game_key"])
    draw_arabic_text(draw, (600, 170), lobby.get("display_name",game.name), font=_font(34, True), anchor="mm")
    # Current registry rooms are duels. Layout also supports up to 25 seats.
    capacity = lobby["capacity"]
    cols = min(5, capacity)
    rows = (capacity + cols - 1) // cols
    cell_w = 1000 // cols
    cell_h = 300 // rows
    for idx in range(capacity):
        x = 100 + idx % cols * cell_w
        y = 225 + idx // cols * cell_h
        occupied = idx < len(avatars)
        draw_glow_panel(canvas, (x+8,y+6,x+cell_w-8,y+cell_h-6), outline="#8060D8", glow="#8060D8")
        size = min(90, cell_h-25, cell_w-30)
        if occupied:
            draw_status_avatar(canvas, avatars[idx].resize((size,size)), (x+(cell_w-size)//2,y+10), size)
            if cell_h >= 100:
                draw_arabic_text(draw, (x+cell_w//2,y+size+18), names[idx][:18], font=_font(19,True), anchor="ma")
        else:
            draw.text((x+cell_w//2,y+cell_h//2), "+", font=_font(42,True), fill="#A78BFA", anchor="mm")
    draw.text((600, 560), f"{len(avatars):02d} / {capacity:02d}  PLAYERS", font=_font(24,True), fill="#DCE5FF", anchor="mm")
    return image_to_file(canvas,"prime-arcade-room.png")


async def room_file(lobby, guild):
    lobby["display_name"]=(await game_entry(guild.id,"room",lobby["game_key"]))["name"]
    from prime_games.studio_assets import cover_file
    cover=await cover_file(guild.id,lobby["game_key"],"prime-arcade-room.png")
    if cover:return cover
    members = [guild.get_member(uid) for uid in lobby["players"]]
    avatars = await asyncio.gather(*(get_circular_avatar(member,90,timeout=2.0) for member in members))
    names = [getattr(member,"display_name",f"Player {i+1}") for i,member in enumerate(members)]
    return await asyncio.to_thread(_render_room,lobby,avatars,names)


class ArcadeLobbyView(discord.ui.View):
    def __init__(self, lobby_id, on_match):
        super().__init__(timeout=None)
        self.lobby_id = lobby_id
        self.on_match = on_match
        self.lock = room_lock(lobby_id)
        for action,label,style in [
            ("join","انضمام",discord.ButtonStyle.success),
            ("leave","مغادرة",discord.ButtonStyle.secondary),
            ("start","ابدأ المباراة",discord.ButtonStyle.primary),
            ("cancel","إغلاق",discord.ButtonStyle.danger),
        ]:
            button = discord.ui.Button(label=label,style=style,custom_id=f"prime:room:{lobby_id}:{action}")
            button.callback = self._callback(action)
            self.add_item(button)

    def _callback(self, action):
        async def run(interaction):
            if interaction.guild is None or interaction.message is None or interaction.user.bot:
                return await interaction.response.send_message("هذا الإجراء غير متاح.",ephemeral=True)
            if action == 'join':
                lobby=await get_lobby(self.lobby_id)
                if lobby and lobby.get('locked') and interaction.user.id not in lobby['players']:
                    return await interaction.response.send_modal(RoomInviteModal(self,interaction.message.id))
            await interaction.response.defer()
            async with self.lock:
                try:
                    if action == "start":
                        session = await start_lobby(self.lobby_id,interaction.guild.id,interaction.user.id,interaction.message.id)
                        await self.on_match(interaction,session)
                        return
                    lobby = await change_membership(self.lobby_id,interaction.guild.id,interaction.user.id,action,message_id=interaction.message.id)
                    image = None
                    try:
                        image = await room_file(lobby,interaction.guild)
                    except Exception:
                        logger.exception("Lobby art rendering failed")
                    await interaction.message.edit(embed=lobby_embed(lobby,with_image=image is not None),
                        attachments=[image] if image else [],view=self if lobby["status"]=="waiting" else None,
                        allowed_mentions=discord.AllowedMentions.none())
                except ValueError as error:
                    await interaction.followup.send(_ERRORS.get(str(error),"تعذر تنفيذ العملية."),ephemeral=True)
                except Exception:
                    logger.exception("Lobby interaction failed")
                    await interaction.followup.send("تعذر تحديث الغرفة. يمكنك المحاولة مجدداً.",ephemeral=True)
        return run


class RoomInviteModal(discord.ui.Modal, title="رمز دعوة PRIME"):
    code=discord.ui.TextInput(label="رمز الدعوة",min_length=20,max_length=100)

    def __init__(self,view,message_id):
        super().__init__(timeout=120)
        self.room_view=view
        self.message_id=message_id

    async def on_submit(self,interaction):
        if interaction.guild is None or interaction.user.bot or interaction.channel is None:
            return await interaction.response.send_message("غير متاح.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        async with self.room_view.lock:
            try:
                room=await change_membership(self.room_view.lobby_id,interaction.guild.id,interaction.user.id,"join",message_id=self.message_id,code=str(self.code.value).strip())
                if room["channel_id"]!=interaction.channel.id:
                    raise ValueError("lobby_unavailable")
                message=await interaction.channel.fetch_message(self.message_id)
                try:
                    art=await room_file(room,interaction.guild)
                except Exception:
                    logger.exception("Room artwork failed")
                    art=None
                await message.edit(embed=lobby_embed(room,with_image=art is not None),attachments=[art] if art else [],view=self.room_view,allowed_mentions=discord.AllowedMentions.none())
                await interaction.followup.send("انضممت إلى الغرفة.",ephemeral=True)
            except ValueError as error:
                await interaction.followup.send(_ERRORS.get(str(error),"تعذر الانضمام."),ephemeral=True)
            except discord.HTTPException:
                await interaction.followup.send("تعذر تحديث رسالة الغرفة.",ephemeral=True)
