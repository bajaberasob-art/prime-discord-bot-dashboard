"""Buckshot Roulette: a tactical, visual multiplayer survival game for PRIME."""
from __future__ import annotations
from prime_games.computer_seats import is_ai,choose,response_delay,actor_label
from prime_games.studio_rules import setting as rule_setting
from prime_games.studio import studio_method

import asyncio
import logging
import random
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw

from game_engine import (
    CYAN, GREEN, MUTED, PURPLE, RED, WHITE, _font, draw_arabic_text,
    create_luxury_canvas, draw_glow_panel, draw_radial_glow, image_to_file,
    UniversalLobbyView, get_circular_avatar,
)

logger = logging.getLogger("PrimeBuckshot")
MIN_PLAYERS = 2
MAX_PLAYERS = 6
TURN_SECONDS = 20
SHELL_MIN = 2
SHELL_MAX = 6
MAX_HP = 3
TACTICAL_ITEMS = ("magnifier", "saw", "handcuffs", "cigarettes")


def deal_round_items(players: list["BuckshotPlayer"], rng: random.Random | None = None) -> dict[int, str]:
    """Give each living player one random tactical item at the start of a round."""
    rng = rng or random
    return {p.user_id: rng.choice(TACTICAL_ITEMS) for p in players if p.alive}


@dataclass
class BuckshotPlayer:
    member: discord.Member
    hp: int = 3
    alive: bool = True
    handcuffed: bool = False
    used_items: set[str] | None = None
    inventory: set[str] | None = None

    def __post_init__(self) -> None:
        if self.used_items is None:
            self.used_items = set()
        if self.inventory is None:
            self.inventory = set()

    @property
    def user_id(self) -> int:
        return int(self.member.id)

    @property
    def name(self) -> str:
        return str(getattr(self.member, "display_name", self.member.name))


def load_shells(rng: random.Random | None = None) -> list[bool]:
    """Create a shuffled magazine; True is live, False is blank."""
    rng = rng or random
    total = rng.randint(SHELL_MIN, SHELL_MAX)
    live_count = rng.randint(1, total - 1)
    shells = [True] * live_count + [False] * (total - live_count)
    rng.shuffle(shells)
    return shells


def resolve_shot(shell_live: bool, *, target_self: bool, shooter_hp: int,
                 target_hp: int, damage: int = 1) -> tuple[int, int, bool]:
    """Resolve a shell and return (shooter HP, target HP, keep_turn)."""
    if not shell_live:
        return shooter_hp, target_hp, target_self
    damage = max(1, min(int(damage), 2))
    if target_self:
        shooter_hp = max(0, shooter_hp - damage)
    else:
        target_hp = max(0, target_hp - damage)
    return shooter_hp, target_hp, False


def apply_item(player: "BuckshotPlayer", item: str) -> bool:
    """Consume a single-use item. False means unavailable or ineffective."""
    inventory = player.inventory or set()
    if item not in inventory:
        return False
    if item == "cigarettes":
        if player.hp >= MAX_HP:
            return False
        player.hp = min(MAX_HP, player.hp + 1)
    inventory.remove(item)
    player.inventory = inventory
    return True


def render_buckshot_board(players: list[BuckshotPlayer], *, shells_left: int,
                          live_left: int, round_number: int, current_id: int | None,
                          last_event: str = "اختر قرارك التكتيكي",
                          avatars: dict[int, Image.Image] | None = None) -> Image.Image:
    from prime_games.eclipse_multiplayer import render_buckshot, buckshot_snapshot
    return render_buckshot(buckshot_snapshot(players),shells_left=shells_left,live_left=live_left,
                           round_number=round_number,current_id=current_id,last_event=last_event,avatars=avatars)

class BuckshotTurnView(discord.ui.View):
    def __init__(self, game: "BuckshotGame", current_id: int) -> None:
        super().__init__(timeout=rule_setting(game,'turn_seconds',TURN_SECONDS))
        self.game = game
        self.current_id = current_id
        self.choice: tuple[str, int | None] | None = None
        targets = [p for p in game.players if p.alive and p.user_id != current_id]
        if targets:
            select = discord.ui.Select(placeholder="اختر خصمك مباشرة", row=2, options=[discord.SelectOption(label=p.name[:100], value=str(p.user_id)) for p in targets])
            async def choose_target(interaction):
                target = game.by_id.get(int(select.values[0]))
                if target is None or not target.alive:
                    await interaction.response.send_message("الهدف غير متاح.", ephemeral=True)
                    return
                await self._choose(interaction, "opponent", target.user_id)
            select.callback = choose_target
            self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.is_finished() or self.choice is not None or self.game.finished:
            await interaction.response.send_message("انتهى هذا الدور.", ephemeral=True)
            return False
        if interaction.user.id != self.current_id:
            await interaction.response.send_message("هذا ليس دورك.", ephemeral=True)
            return False
        return True

    async def _choose(self, interaction: discord.Interaction, action: str,
                      target_id: int | None = None) -> None:
        if self.choice is not None:
            await interaction.response.send_message("تم تسجيل قرارك بالفعل.", ephemeral=True)
            return
        self.choice = (action, target_id)
        for child in self.children:
            child.disabled = True
        self.stop()
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="أطلق على نفسك", style=discord.ButtonStyle.danger, emoji="🎯", row=0)
    async def shoot_self(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._choose(interaction, "self")

    @discord.ui.button(label="أطلق على خصم", style=discord.ButtonStyle.primary, emoji="🔫", row=0)
    async def shoot_opponent(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        targets = [p for p in self.game.players if p.alive and p.user_id != self.current_id]
        if not targets:
            await self._choose(interaction, "self")
            return
        await self._choose(interaction, "opponent", random.choice(targets).user_id)

    @discord.ui.button(label="🔍 المنظار", style=discord.ButtonStyle.secondary, row=1)
    async def inspect_shell(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.game.by_id[self.current_id]
        if "magnifier" not in (player.inventory or set()):
            await interaction.response.send_message("ليس لديك منظار في هذه الجولة.", ephemeral=True)
            return
        if not self.game.shells:
            await interaction.response.send_message("المخزن فارغ حاليًا.", ephemeral=True)
            return
        apply_item(player, "magnifier")
        await interaction.response.send_message(
            "الطلقة الحالية حية 🔴" if self.game.shells[0] else "الطلقة الحالية فارغة ⚪",
            ephemeral=True,
        )

    @discord.ui.button(label="🪚 تفعيل المنشار", style=discord.ButtonStyle.secondary, row=1)
    async def use_saw(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.game.by_id[self.current_id]
        if not apply_item(player, "saw"):
            await interaction.response.send_message("لا تملك منشارًا متاحًا.", ephemeral=True)
            return
        self.game.saw_armed.add(self.current_id)
        await interaction.response.send_message("تم تفعيل المنشار؛ الطلقة الحية التالية تسبب 2 HP.", ephemeral=True)

    @discord.ui.button(label="⛓️ أصفاد الخصم", style=discord.ButtonStyle.secondary, row=1)
    async def use_handcuffs(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.game.by_id[self.current_id]
        if "handcuffs" not in (player.inventory or set()):
            await interaction.response.send_message("لا تملك أصفادًا متاحة.", ephemeral=True)
            return
        targets = [p for p in self.game.players if p.alive and p.user_id != self.current_id]
        if not targets:
            await interaction.response.send_message("لا يوجد خصم حي لاستهدافه.", ephemeral=True)
            return
        target = random.choice(targets)
        apply_item(player, "handcuffs")
        target.handcuffed = True
        await interaction.response.send_message(
            f"قُيّد الخصم {target.name} وسيتخطى دوره القادم.", ephemeral=True
        )

    @discord.ui.button(label="🚬 استعادة الصحة", style=discord.ButtonStyle.secondary, row=1)
    async def use_cigarettes(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.game.by_id[self.current_id]
        if player.hp >= MAX_HP:
            await interaction.response.send_message("صحتك كاملة بالفعل.", ephemeral=True)
            return
        if not apply_item(player, "cigarettes"):
            await interaction.response.send_message("لا تملك علاجًا متاحًا.", ephemeral=True)
            return
        await interaction.response.send_message(f"استعدت نقطة صحة: {player.hp}/{MAX_HP} ❤️", ephemeral=True)

    async def on_timeout(self) -> None:
        if self.choice is None:
            self.choice = ("opponent", None)
            self.stop()


class BuckshotGame:
    def __init__(self, cog: "Buckshot", members: list[discord.Member]) -> None:
        self.cog = cog
        self.players = [BuckshotPlayer(member=m) for m in members]
        self.by_id = {p.user_id: p for p in self.players}
        self.shells: list[bool] = []
        self.round_number = 1
        self.guild_id: int | None = None
        self.finished = False
        self.message: discord.Message | None = None
        self.last_event = "بدأت المواجهة. اختر قرارك بحذر."
        self.saw_armed: set[int] = set()
        self.avatars: dict[int, Image.Image] = {}

    @studio_method
    def _render(self, current_id: int | None = None):
        image = render_buckshot_board(self.players, shells_left=len(self.shells),
                                      live_left=sum(self.shells), round_number=self.round_number,
                                      current_id=current_id, last_event=self.last_event, avatars=self.avatars)
        from prime_games.eclipse_multiplayer import frame_file
        return frame_file(image,"buckshot.png",victory=self.finished and sum(p.alive for p in self.players)==1)

    def _embed(self, text: str) -> discord.Embed:
        alive = sum(p.alive for p in self.players)
        return discord.Embed(title="🔴 Buckshot Roulette", description=f"{text}\nاللاعبون الباقون: **{alive}**",
                             color=discord.Color.dark_red())

    async def _update(self, text: str, current_id: int | None = None, view: discord.ui.View | None = None) -> None:
        self.last_event = text
        if self.message is None:
            return
        file = await asyncio.to_thread(self._render,current_id)
        embed=self._embed(text)
        embed.set_image(url=f"attachment://{file.filename}")
        try:
            await self.message.edit(embed=embed, attachments=[file], view=view)
        finally:
            file.close()

    async def run(self) -> None:
        try:
            current_index = 0
            # Distribute a random item to every player for the opening round.
            for user_id, item in deal_round_items(self.players).items():
                self.by_id[user_id].inventory.add(item)
            while sum(p.alive for p in self.players) > 1:
                if not self.shells:
                    self.shells = load_shells()
                alive_players = [p for p in self.players if p.alive]
                if len(alive_players) <= 1:
                    break
                current_index %= len(self.players)
                player = self.players[current_index]
                if not player.alive:
                    current_index += 1
                    continue
                if player.handcuffed:
                    player.handcuffed = False
                    self.last_event = f"{player.name} تخطّى دوره بسبب الأصفاد."
                    await self._update(self.last_event)
                    current_index += 1
                    continue

                view = BuckshotTurnView(self, player.user_id)
                await self._update(f"دور {player.name}: أمامك {rule_setting(self,'turn_seconds',TURN_SECONDS)} ثانية.", player.user_id, view)
                if is_ai(player.member):
                    await asyncio.sleep(min(response_delay(player.member),rule_setting(self,"turn_seconds",TURN_SECONDS)/2))
                    # Simulated decisions use public state only, not concealed round order.
                    candidates=[p.user_id for p in self.players if p.alive and p.user_id!=player.user_id]
                    # Use the existing fictional arena item rules, not concealed information.
                    if player.member.difficulty!="easy" and player.hp<MAX_HP:apply_item(player,"cigarettes")
                    preferred=max(candidates,key=lambda uid:self.by_id[uid].hp) if candidates and player.member.style=="aggressive" else min(candidates,key=lambda uid:self.by_id[uid].hp) if candidates else None
                    view.choice=("opponent",choose(player.member,candidates,preferred=preferred))
                else:
                    try:
                        await asyncio.wait_for(view.wait(), timeout=rule_setting(self,'turn_seconds',TURN_SECONDS))
                    except asyncio.TimeoutError:
                        await view.on_timeout()
                view.stop()
                action, target_id = view.choice or ("opponent", None)
                if action == "self":
                    target = player
                else:
                    target = self.by_id.get(target_id) if target_id else None
                    if target is None or not target.alive or target.user_id == player.user_id:
                        candidates = [p for p in self.players if p.alive and p.user_id != player.user_id]
                        target = random.choice(candidates) if candidates else player

                shell = self.shells.pop(0)
                damage = 2 if player.user_id in self.saw_armed else 1
                self.saw_armed.discard(player.user_id)
                shooter_hp, target_hp, keep_turn = resolve_shot(
                    shell, target_self=(target.user_id == player.user_id),
                    shooter_hp=player.hp, target_hp=target.hp, damage=damage,
                )
                if target.user_id == player.user_id:
                    player.hp = shooter_hp
                else:
                    target.hp = target_hp
                if shell and target.hp <= 0:
                    target.alive = False
                self.last_event = (
                    f"{player.name}: {'طلقة حية 🔴' if shell else 'طلقة فارغة ⚪'}"
                    f"{' — ضرر ' + str(damage) if shell else ''}."
                )
                await self._update(self.last_event)
                await asyncio.sleep(1.0)
                if sum(p.alive for p in self.players) <= 1:
                    break
                # Blank self-shot retains the turn; a live shot passes it.
                if not keep_turn:
                    current_index = (self.players.index(player) + 1) % len(self.players)
                else:
                    current_index = self.players.index(player)
                if not self.shells:
                    self.shells = load_shells()
                    self.round_number += 1
                    self.saw_armed.clear()
                    for p in self.players:
                        p.inventory = set()
                        p.handcuffed = False
                    for user_id, item in deal_round_items(self.players).items():
                        self.by_id[user_id].inventory.add(item)
                    await self._update(f"بدأت الجولة {self.round_number}: وُزّعت أدوات عشوائية.")

            winner = next((p for p in self.players if p.alive), None)
            self.finished = True
            await self._update(f"🏆 الفائز: {winner.name}" if winner else "انتهت اللعبة دون فائز.")
            if self.message:
                await self.message.edit(view=None)
        except asyncio.CancelledError:
            self.finished = True
            raise
        except Exception:
            logger.exception("Buckshot game failed")
            self.finished = True
            if self.message:
                await self.message.edit(view=None)
        finally:
            await self.cog._release_game(self)



class Buckshot(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.active_games: dict[int, BuckshotGame] = {}
        self._game_lock = asyncio.Lock()

    async def _release_game(self, game: BuckshotGame) -> None:
        if game.guild_id is not None:
            async with self._game_lock:
                if self.active_games.get(game.guild_id) is game:
                    self.active_games.pop(game.guild_id, None)

    async def cog_unload(self) -> None:
        games = list(self.active_games.values())
        for game in games:
            game.finished = True
        async with self._game_lock:
            self.active_games.clear()

    @app_commands.command(name="buckshot", description="ابدأ الروليت الروسي التكتيكي")
    @app_commands.guild_only()
    async def buckshot(self, interaction: discord.Interaction) -> None:
        await self.launch_arcade(interaction)

    async def launch_arcade(self, interaction: discord.Interaction):
        from prime_games.legacy_ui import allowed,publish_legacy_lobby
        from prime_games.launch_context import LaunchContext
        interaction=LaunchContext.from_origin(interaction)
        if not await allowed(interaction,"buckshot"):
            return
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.notify("هذه اللعبة متاحة داخل السيرفر فقط.")
            return

        async def on_start(start_interaction: discord.Interaction, members: list[discord.Member]) -> None:
            guild_id = int(start_interaction.guild_id or 0)
            async with self._game_lock:
                existing = self.active_games.get(guild_id)
                if existing and not existing.finished:
                    await start_interaction.followup.send("هناك مباراة Buckshot نشطة في هذا السيرفر.", ephemeral=True)
                    return
                game = BuckshotGame(self, members)
                from prime_games.studio import profile as load_studio
                game.studio_profile=await load_studio(guild_id,"buckshot")
                game.guild_id = guild_id
                self.active_games[guild_id] = game
            results = await asyncio.gather(*(get_circular_avatar(p.member,70,session=getattr(self.bot,"session",None),timeout=2.0) for p in game.players),return_exceptions=True)
            game.avatars = {p.user_id:a for p,a in zip(game.players,results) if isinstance(a,Image.Image)}
            file = await asyncio.to_thread(game._render)
            embed=game._embed("استعدوا.");embed.set_image(url=f"attachment://{file.filename}")
            try:
                game.message = await start_interaction.followup.send(
                    "🔴 بدأت المواجهة التكتيكية!", embed=embed,
                    file=file, wait=True,
                )
            finally:
                file.close()
            await game.run()

        lobby = UniversalLobbyView(
            interaction.user, game_name="Buckshot Roulette",
            rules=(
                "1) من 2 إلى 6 لاعبين، ولكل لاعب 3 نقاط صحة.\n"
                "2) الطلقات الحية تسبب ضررًا واحدًا؛ الفارغة لا تسبب ضررًا.\n"
                "3) اختر إطلاق النار على نفسك أو على خصم عشوائي.\n"
                "4) المنظار يكشف الطلقة التالية مرة واحدة لكل لاعب.\n"
                "5) آخر لاعب يبقى حيًا يفوز."
            ),
            on_start=on_start, min_players=MIN_PLAYERS, max_players=MAX_PLAYERS,
            timeout=300, avatar_session=getattr(self.bot, "session", None),
        )
        await publish_legacy_lobby(interaction,lobby,"buckshot")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Buckshot(bot))
