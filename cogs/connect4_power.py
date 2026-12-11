"""Power-Up Connect 4: neon 7x6 Connect Four with tactical abilities."""
from __future__ import annotations
from prime_games.computer_seats import is_ai,choose,response_delay,actor_label
from prime_games.studio_rules import setting as rule_setting
from prime_games.studio import studio_method

import asyncio
import logging
import random
from dataclasses import dataclass, field
from typing import Sequence

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFilter

from game_engine import (
    CYAN, GREEN, MUTED, PURPLE, RED, WHITE, _font, draw_arabic_text,
    get_circular_avatar, create_luxury_canvas, draw_glow_panel,
    draw_radial_glow, image_to_file, UniversalLobbyView,
)

logger = logging.getLogger("PrimeConnect4Power")
ROWS = 6
COLS = 7
EMPTY = 0
PLAYERS = (1, 2)
POWERS = ("heavy_anvil", "freeze_column", "disk_bomb", "gravity_shift")
POWER_LABELS = {
    "heavy_anvil": "🔩 القرص الحديدي",
    "freeze_column": "❄️ تجميد عمود",
    "disk_bomb": "💣 قنبلة التفجير",
    "gravity_shift": "قلب الجاذبية",
}
PLAYER_COLORS = {1: "#36e0d0", 2: "#ff5577"}


@dataclass
class Connect4Player:
    member: object
    player_no: int
    used_powers: set[str] = field(default_factory=set)

    @property
    def user_id(self) -> int:
        return int(getattr(self.member, "id"))

    @property
    def name(self) -> str:
        return str(getattr(self.member, "display_name", getattr(self.member, "name", "Player")))


@dataclass
class Connect4State:
    board: list[list[int]] = field(default_factory=lambda: [[EMPTY for _ in range(COLS)] for _ in range(ROWS)])
    current_player: int = 1
    frozen_column: int | None = None
    freeze_owner: int | None = None
    winner: int | None = None
    winning_cells: tuple[tuple[int, int], ...] = ()
    draw: bool = False
    last_action: str = "ابدأ المباراة باختيار عمود"
    selected_power: dict[int, str | None] = field(default_factory=lambda: {1: None, 2: None})
    gravity: str = "down"


def new_board() -> list[list[int]]:
    return [[EMPTY for _ in range(COLS)] for _ in range(ROWS)]


def landing_row(board: Sequence[Sequence[int]], column: int, gravity: str = "down") -> int | None:
    if not 0 <= int(column) < COLS:
        raise ValueError("invalid_column")
    for row in (range(ROWS) if gravity == "up" else range(ROWS - 1, -1, -1)):
        if board[row][column] == EMPTY:
            return row
    return None


def find_winner(board: Sequence[Sequence[int]]) -> tuple[int | None, tuple[tuple[int, int], ...]]:
    """Return winner and the first four connected cells, checking all 4 directions."""
    directions = ((0, 1), (1, 0), (1, 1), (1, -1))
    for r in range(ROWS):
        for c in range(COLS):
            player = board[r][c]
            if player == EMPTY:
                continue
            for dr, dc in directions:
                cells = tuple((r + step * dr, c + step * dc) for step in range(4))
                if all(0 <= rr < ROWS and 0 <= cc < COLS for rr, cc in cells):
                    if all(board[rr][cc] == player for rr, cc in cells):
                        return player, cells
    return None, ()


def apply_move(
    state: Connect4State,
    player: int,
    column: int,
    *,
    power: str | None = None,
    used_powers: set[str] | None = None,
) -> dict[str, object]:
    """Apply one turn and return an action summary; mutates the state board."""
    if player not in PLAYERS:
        raise ValueError("invalid_player")
    if state.winner is not None or state.draw:
        raise ValueError("game_over")
    if player != state.current_player:
        raise ValueError("not_your_turn")
    if not 0 <= int(column) < COLS:
        raise ValueError("invalid_column")
    if state.frozen_column == column and state.freeze_owner != player:
        raise ValueError("column_frozen")
    if power is not None and power not in POWERS:
        raise ValueError("invalid_power")
    used = used_powers if used_powers is not None else set()
    if power is not None and power in used:
        raise ValueError("power_already_used")
    if power == "freeze_column":
        if state.frozen_column is not None:
            raise ValueError("column_already_frozen")
        if landing_row(state.board,column,state.gravity) is None or not any(c!=column and landing_row(state.board,c,state.gravity) is not None for c in range(COLS)):
            raise ValueError("no_freeze_targets")
        used.add(power)
        state.frozen_column = column
        state.freeze_owner = player
        state.last_action = f"❄️ اللاعب {player} جمّد العمود {column + 1}"
        state.current_player = 3 - player
        return {"player": player, "column": column, "power": power, "removed": []}

    if power == "gravity_shift":
        used.add(power)
        state.gravity = "up" if state.gravity == "down" else "down"
        for col in range(COLS):
            values = [state.board[row][col] for row in range(ROWS) if state.board[row][col] != EMPTY]
            padding = [EMPTY]*(ROWS-len(values))
            values = values+padding if state.gravity=="up" else padding+values
            for row,value in enumerate(values):state.board[row][col]=value
        wins = {}
        for mark in PLAYERS:
            masked = [[value if value==mark else EMPTY for value in row] for row in state.board]
            winner,cells = find_winner(masked)
            if winner is not None:wins[winner]=cells
        if len(wins)==2:state.draw=True
        elif wins:state.winner,state.winning_cells=next(iter(wins.items()))
        else:state.current_player=3-player
        if state.frozen_column is not None and player!=state.freeze_owner:
            state.frozen_column=None;state.freeze_owner=None
        state.last_action="انقلبت الجاذبية"
        return {"player":player,"column":column,"power":power,"removed":[]}

    row = landing_row(state.board, column, state.gravity)
    if row is None:
        raise ValueError("column_full")
    removed: list[tuple[int, int]] = []
    adjacent = row - 1 if state.gravity == "up" else row + 1
    if power == "heavy_anvil" and 0 <= adjacent < ROWS and state.board[adjacent][column] != EMPTY:
        removed.append((adjacent, column))
        state.board[adjacent][column] = EMPTY
        row = adjacent
    state.board[row][column] = player
    if power == "disk_bomb":
        for rr in range(max(0, row - 1), min(ROWS, row + 2)):
            for cc in range(max(0, column - 1), min(COLS, column + 2)):
                if state.board[rr][cc] != EMPTY:
                    removed.append((rr, cc))
                    state.board[rr][cc] = EMPTY
    if power is not None:
        used.add(power)
    winner, cells = find_winner(state.board)
    if winner is not None:
        state.winner = winner
        state.winning_cells = cells
        state.last_action = f"🏆 اللاعب {winner} حقق أربعة متتالية!"
    elif all(cell != EMPTY for row_values in state.board for cell in row_values):
        state.draw = True
        state.last_action = "تعادل — امتلأت الشبكة"
    else:
        state.last_action = f"اللاعب {player} لعب في العمود {column + 1}" + (f" باستخدام {POWER_LABELS[power]}" if power else "")
        state.current_player = 3 - player
    # A freeze lasts until the frozen opponent completes their next legal move.
    if state.frozen_column is not None and player != state.freeze_owner:
        state.frozen_column = None
        state.freeze_owner = None
    return {"player": player, "column": column, "row": row, "power": power, "removed": removed}


def render_connect4_board(players: Sequence[Connect4Player], state: Connect4State,
                          avatars: dict[int, Image.Image] | None = None) -> Image.Image:
    from prime_games.eclipse_phase4 import connect_power
    return connect_power(players,state,avatars)

class Connect4PowerView(discord.ui.View):
    def __init__(self, game: "Connect4PowerGame") -> None:
        super().__init__(timeout=None)
        self.game = game
        for col in range(COLS):
            button = discord.ui.Button(label=str(col + 1), style=discord.ButtonStyle.primary, row=col//5, custom_id=f"c4p:col:{col}")
            button.callback = self._column_callback(col)
            self.add_item(button)
        for power, label, emoji in (
            ("heavy_anvil", "القرص الحديدي", "🔩"),
            ("freeze_column", "تجميد عمود", "❄️"),
            ("disk_bomb", "قنبلة التفجير", "💣"),
            ("gravity_shift", "قلب الجاذبية", "↕️"),
        ):
            button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary, row=2, custom_id=f"c4p:power:{power}")
            button.callback = self._power_callback(power)
            self.add_item(button)

    def _column_callback(self, col: int):
        async def callback(interaction: discord.Interaction) -> None:
            await self.game.play(interaction, col)
        return callback

    def _power_callback(self, power: str):
        async def callback(interaction: discord.Interaction) -> None:
            await self.game.select_power(interaction, power)
        return callback

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.game.finished:
            await interaction.response.send_message("انتهت المباراة.", ephemeral=True)
            return False
        if int(interaction.user.id) not in self.game.by_id:
            await interaction.response.send_message("هذه المباراة للاعبين المسجلين فقط.", ephemeral=True)
            return False
        if self.game.by_id[int(interaction.user.id)].player_no != self.game.state.current_player:
            await interaction.response.send_message("انتظر دورك.", ephemeral=True)
            return False
        return True


class Connect4PowerGame:
    def __init__(self, cog: "Connect4Power", members: Sequence[object]) -> None:
        if len(members) != 2:
            raise ValueError("connect4_requires_two_players")
        self.cog = cog
        self.players = [Connect4Player(members[0], 1), Connect4Player(members[1], 2)]
        self.by_id = {p.user_id: p for p in self.players}
        self.state = Connect4State()
        self.avatars: dict[int, Image.Image] = {}
        self.message: discord.Message | None = None
        self.view = Connect4PowerView(self)
        self.finished = False
        self.lock = asyncio.Lock()

    @studio_method
    def file(self):
        from prime_games.eclipse_multiplayer import frame_file
        return frame_file(render_connect4_board(self.players,self.state,self.avatars),"prime-connect4-power.png",victory=self.state.winner is not None)

    def embed(self) -> discord.Embed:
        state = self.state
        if state.winner:
            description = f"🏆 الفائز: **{self.players[state.winner - 1].name}**"
        elif state.draw:
            description = "انتهت المباراة بالتعادل."
        else:
            current = self.players[state.current_player - 1]
            description = f"الدور: **{current.name}**\nاختر العمود 1–7 أو فعّل قدرة ثم اختر العمود. كل قدرة تُستخدم مرة واحدة."
        description += "\nالجاذبية: " + ("أعلى" if state.gravity=="up" else "أسفل")
        for player in self.players:
            powers = [POWER_LABELS[p] for p in POWERS if p not in player.used_powers and rule_setting(self,p,True)]
            description += f"\n**{player.name}:** " + (", ".join(powers) if powers else "انتهت القدرات")
        if state.frozen_column is not None:
            description += f"\n❄️ العمود {state.frozen_column + 1} مجمّد حتى ينفّذ الخصم حركة قانونية."
        return discord.Embed(title="⚡ Power-Up Connect 4", description=description, color=discord.Color.teal())

    async def select_power(self, interaction: discord.Interaction, power: str) -> None:
        async with self.lock:
            player = self.by_id[int(interaction.user.id)]
            if power not in POWERS or not rule_setting(self,power,True):
                await interaction.response.send_message("هذه القدرة معطلة في المباراة.",ephemeral=True)
                return
            if power in player.used_powers:
                await interaction.response.send_message("استخدمت هذه القدرة سابقًا في المباراة.", ephemeral=True)
                return
            if power == "freeze_column" and self.state.frozen_column is not None:
                await interaction.response.send_message("يوجد عمود مجمّد بالفعل.", ephemeral=True)
                return
            self.state.selected_power[player.player_no] = power
            await interaction.response.send_message(f"تم اختيار {POWER_LABELS[power]}. اختر العمود الآن.", ephemeral=True)

    async def play(self, interaction: discord.Interaction, column: int) -> None:
        async with self.lock:
            player = self.by_id[int(interaction.user.id)]
            power = self.state.selected_power.get(player.player_no)
            if power and not rule_setting(self,power,True):
                await interaction.response.send_message("هذه القدرة معطلة.",ephemeral=True)
                return
            try:
                apply_move(self.state, player.player_no, column, power=power, used_powers=player.used_powers)
            except ValueError as exc:
                messages = {
                    "invalid_column": "اختر عمودًا من 1 إلى 7.",
                    "column_full": "هذا العمود ممتلئ.",
                    "column_frozen": "هذا العمود مجمّد لدورك؛ اختر عمودًا آخر.",
                    "power_already_used": "استخدمت هذه القدرة سابقًا.",
                    "column_already_frozen": "يوجد عمود مجمّد بالفعل.",
                    "no_freeze_targets": "لا يمكن تجميد عمود ممتلئ أو آخر عمود متاح.",
                }
                await interaction.response.send_message(messages.get(str(exc), "لا يمكن تنفيذ هذه الحركة."), ephemeral=True)
                return
            self.state.selected_power[player.player_no] = None
            for _ in range(8):
                if self.state.winner or self.state.draw:break
                p=self.players[self.state.current_player-1]
                if not is_ai(p.member):break
                available=[col for col in range(COLS) if landing_row(self.state.board,col,self.state.gravity) is not None and (self.state.frozen_column!=col or self.state.freeze_owner==p.player_no)]
                if not available:self.state.draw=True;break
                import copy
                options=[(col,None) for col in available]
                if p.member.difficulty=="hard":
                    for power in POWERS:
                        if power in p.used_powers or not rule_setting(self,power,True):continue
                        if power=="freeze_column" and (self.state.frozen_column is not None or len(available)<2):continue
                        options.extend((col,power) for col in available)
                scored=[]
                for col,power in options:
                    probe=copy.deepcopy(self.state)
                    try:apply_move(probe,p.player_no,col,power=power,used_powers=set(p.used_powers))
                    except ValueError:continue
                    if probe.winner==p.player_no:score=1000
                    elif probe.winner:score=-1000
                    else:
                        score=5-abs(col-3)-(2 if power else 0)
                        if not probe.draw:
                            for opponent_col in range(COLS):
                                other=copy.deepcopy(probe)
                                try:apply_move(other,3-p.player_no,opponent_col)
                                except ValueError:continue
                                if other.winner==3-p.player_no:score-=100
                    scored.append((score,col,power))
                if not scored:self.state.draw=True;break
                best=max(scored,key=lambda item:item[0])
                col,power=choose(p.member,[(c,pw) for _,c,pw in scored],preferred=(best[1],best[2]))
                apply_move(self.state,p.player_no,col,power=power,used_powers=p.used_powers)
            self.finished = self.state.winner is not None or self.state.draw
            file = await asyncio.to_thread(self.file)
            embed=self.embed();embed.set_image(url=f"attachment://{file.filename}")
            try:
                await interaction.response.edit_message(embed=embed, attachments=[file], view=None if self.finished else self.view)
            finally:
                file.close()
            if self.finished:
                await self.cog.release(self)

    async def start(self, message: discord.Message) -> None:
        self.message = message
        images = await asyncio.gather(
            *(get_circular_avatar(p.member, 72, session=getattr(self.cog.bot, "session", None), timeout=3,
                                  border_color=PLAYER_COLORS[p.player_no]) for p in self.players),
            return_exceptions=True,
        )
        for p, avatar in zip(self.players, images):
            if isinstance(avatar, Image.Image):
                self.avatars[p.player_no] = avatar
        file = await asyncio.to_thread(self.file)
        embed=self.embed();embed.set_image(url=f"attachment://{file.filename}")
        try:
            await message.edit(embed=embed, attachments=[file], view=self.view)
        finally:
            file.close()

    async def release(self) -> None:
        await self.cog.release(self)


class Connect4Power(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.games: dict[int, Connect4PowerGame] = {}
        self.lock = asyncio.Lock()

    async def release(self, game: Connect4PowerGame) -> None:
        guild_id = getattr(getattr(game.message, "guild", None), "id", None)
        if guild_id is not None:
            async with self.lock:
                if self.games.get(int(guild_id)) is game:
                    self.games.pop(int(guild_id), None)

    @app_commands.command(name="connect4_power", description="ابدأ لعبة توصيل 4 بالقدرات الخارقة")
    @app_commands.guild_only()
    async def connect4_power(self, interaction: discord.Interaction) -> None:
        await self.launch_arcade(interaction)

    async def launch_arcade(self, interaction: discord.Interaction):
        from prime_games.legacy_ui import allowed,publish_legacy_lobby
        from prime_games.launch_context import LaunchContext
        interaction=LaunchContext.from_origin(interaction)
        if not await allowed(interaction,"connect4_power"):
            return
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.notify("اللعبة متاحة داخل السيرفر فقط.")
            return
        guild_id = int(interaction.guild.id)
        async with self.lock:
            if guild_id in self.games:
                await interaction.notify("توجد مباراة توصيل 4 نشطة في هذا السيرفر.")
                return

        async def on_start(lobby_interaction: discord.Interaction, members: Sequence[object]) -> None:
            if len(members) != 2:
                await lobby_interaction.followup.send("تحتاج المباراة إلى لاعبين اثنين بالضبط.", ephemeral=True)
                return
            game = Connect4PowerGame(self, members)
            from prime_games.studio import profile as load_studio
            game.studio_profile=await load_studio(guild_id,"connect4_power")
            for item in game.view.children:
                if item.custom_id and item.custom_id.startswith("c4p:power:"):
                    item.disabled=not rule_setting(game,item.custom_id.rsplit(":",1)[-1],True)
            async with self.lock:
                if guild_id in self.games:
                    await lobby_interaction.followup.send("توجد مباراة نشطة بالفعل.", ephemeral=True)
                    return
                self.games[guild_id] = game
            board_file = game.file()
            try:
                embed=game.embed();embed.set_image(url=f"attachment://{board_file.filename}")
                message = await lobby_interaction.followup.send("⚡ بدأت مواجهة Power-Up Connect 4!", embed=embed, file=board_file, view=game.view, wait=True)
            finally:
                board_file.close()
            await game.start(message)

        lobby = UniversalLobbyView(
            interaction.user,
            game_name="Power-Up Connect 4",
            rules=("مواجهة ثنائية على شبكة 7×6. اختر عمودًا 1–7. كل لاعب يملك 3 قدرات تُستخدم مرة واحدة: "
                   "🔩 القرص الحديدي يسحق القرص أسفله، ❄️ تجميد عمود لدور الخصم، 💣 القنبلة تمسح مساحة 3×3."),
            on_start=on_start,
            min_players=2,
            max_players=2,
            timeout=300,
            avatar_session=getattr(self.bot, "session", None),
        )
        await publish_legacy_lobby(interaction,lobby,"connect4_power")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Connect4Power(bot))
