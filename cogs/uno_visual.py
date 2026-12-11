"""Visual multiplayer UNO for PRIME Discord servers."""
from __future__ import annotations
from prime_games.computer_seats import is_ai,choose,response_delay,actor_label
from prime_games.studio_rules import setting as rule_setting

import asyncio
import logging
import math
import random
from dataclasses import dataclass, field
from typing import Sequence

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw

from game_engine import (
    CYAN, GREEN, MUTED, PURPLE, RED, WHITE, _font, draw_arabic_text,
    get_circular_avatar, draw_status_avatar, create_luxury_canvas,
    draw_glow_panel, draw_radial_glow, image_to_file, UniversalLobbyView,
)

logger = logging.getLogger("PrimeVisualUNO")
MIN_PLAYERS = 2
MAX_PLAYERS = 8
STARTING_HAND = 7
UNO_COLORS = ("red", "blue", "green", "yellow")
COLOR_LABELS = {"red": "أحمر", "blue": "أزرق", "green": "أخضر", "yellow": "أصفر"}
COLOR_HEX = {"red": "#f04452", "blue": "#3289ff", "green": "#2ecb78", "yellow": "#f7ce46"}
ACTION_LABELS = {"skip": "🚫 تخطي", "reverse": "🔄 عكس", "draw2": "➕2"}
WILD_LABELS = {"wild": "🌈 تغيير اللون", "wild4": "💥 +4"}
CARD_VALUES = tuple(str(i) for i in range(10)) + ("skip", "reverse", "draw2")
UNO_SECONDS = 45


@dataclass(frozen=True)
class UNOCard:
    color: str | None
    value: str

    @property
    def label(self) -> str:
        if self.value in WILD_LABELS:
            return WILD_LABELS[self.value]
        label = ACTION_LABELS.get(self.value, self.value)
        return f"{COLOR_LABELS.get(self.color, 'جوكر')} {label}"


def create_deck(rng: random.Random | None = None) -> list[UNOCard]:
    """Build a standard 108-card UNO deck."""
    rng = rng or random
    deck: list[UNOCard] = []
    for color in UNO_COLORS:
        deck.append(UNOCard(color, "0"))
        for value in CARD_VALUES[1:]:
            deck.extend((UNOCard(color, value), UNOCard(color, value)))
    deck.extend(UNOCard(None, "wild") for _ in range(4))
    deck.extend(UNOCard(None, "wild4") for _ in range(4))
    rng.shuffle(deck)
    return deck


@dataclass
class UNOPlayer:
    member: object
    hand: list[UNOCard] = field(default_factory=list)
    uno_called: bool = False

    @property
    def user_id(self) -> int:
        return int(getattr(self.member, "id"))

    @property
    def name(self) -> str:
        return str(getattr(self.member, "display_name", getattr(self.member, "name", "Player")))


def can_play(card: UNOCard, top_card: UNOCard, current_color: str) -> bool:
    """A card matches by active color, face value/action, or is a wild."""
    if card.value in {"wild", "wild4"}:
        return True
    return card.color == current_color or card.value == top_card.value


def playable_cards(hand: Sequence[UNOCard], top_card: UNOCard, current_color: str) -> list[int]:
    return [index for index, card in enumerate(hand) if can_play(card, top_card, current_color)]


@dataclass
class UNOState:
    players: list[UNOPlayer]
    draw_pile: list[UNOCard] = field(default_factory=list)
    discard_pile: list[UNOCard] = field(default_factory=list)
    current_index: int = 0
    direction: int = 1
    current_color: str = "red"
    finished: bool = False
    winner_id: int | None = None
    last_action: str = "بدأت المباراة"
    rng: random.Random = field(default_factory=random.Random)
    revision: int = 0
    swap_used: set[int] = field(default_factory=set)

    @classmethod
    def new_game(cls, members: Sequence[object], rng: random.Random | None = None) -> "UNOState":
        if not MIN_PLAYERS <= len(members) <= MAX_PLAYERS:
            raise ValueError("invalid_player_count")
        randomizer = rng or random.Random()
        deck = create_deck(randomizer)
        players = [UNOPlayer(member) for member in members]
        for _ in range(STARTING_HAND):
            for player in players:
                player.hand.append(deck.pop())
        # Avoid an action card as the first discard to keep the opening deterministic.
        starter_index = next((i for i, card in enumerate(deck) if card.value.isdigit()), 0)
        starter = deck.pop(starter_index)
        return cls(players=players, draw_pile=deck, discard_pile=[starter],
                   current_color=starter.color or "red", rng=randomizer)

    @property
    def current_player(self) -> UNOPlayer:
        return self.players[self.current_index]

    @property
    def top_card(self) -> UNOCard:
        return self.discard_pile[-1]

    def player(self, user_id: int) -> UNOPlayer | None:
        return next((p for p in self.players if p.user_id == int(user_id)), None)

    def playable_indices(self, user_id: int) -> list[int]:
        player = self.player(user_id)
        if not player:
            return []
        return playable_cards(player.hand, self.top_card, self.current_color)

    def _refill_draw_pile(self) -> None:
        if self.draw_pile:
            return
        if len(self.discard_pile) <= 1:
            return
        top = self.discard_pile[-1]
        self.draw_pile = self.discard_pile[:-1]
        self.discard_pile = [top]
        self.rng.shuffle(self.draw_pile)

    def draw_cards(self, user_id: int, amount: int = 1) -> list[UNOCard]:
        player = self.player(user_id)
        if self.finished or player is None or player is not self.current_player:
            raise ValueError("not_your_turn")
        if amount < 1 or amount > 20:
            raise ValueError("invalid_draw_amount")
        drawn = []
        for _ in range(amount):
            self._refill_draw_pile()
            if not self.draw_pile:
                break
            card = self.draw_pile.pop()
            player.hand.append(card)
            drawn.append(card)
        self.revision += 1
        self.last_action = f"{player.name} سحب {len(drawn)} ورقة"
        return drawn

    def _advance(self, steps: int = 1) -> None:
        count = len(self.players)
        if count:
            self.current_index = (self.current_index + self.direction * steps) % count

    def play_card(self, user_id: int, card_index: int, *, chosen_color: str | None = None) -> UNOCard:
        player = self.player(user_id)
        if self.finished or player is None or player is not self.current_player:
            raise ValueError("not_your_turn")
        if not 0 <= card_index < len(player.hand):
            raise ValueError("invalid_card_index")
        card = player.hand[card_index]
        if not can_play(card, self.top_card, self.current_color):
            raise ValueError("card_not_playable")
        if card.value in {"wild", "wild4"}:
            if chosen_color not in UNO_COLORS:
                raise ValueError("choose_color")
        elif chosen_color is not None:
            raise ValueError("color_not_needed")

        self.revision += 1
        player.hand.pop(card_index)
        self.discard_pile.append(card)
        if chosen_color:
            self.current_color = chosen_color
        elif card.color:
            self.current_color = card.color
        player.uno_called = False
        self.last_action = f"{player.name} لعب {card.label}"

        if not player.hand:
            self.finished = True
            self.winner_id = player.user_id
            self.last_action = f"{player.name} فاز بأونو!"
            return card

        # UNO is called explicitly; if a player reached one card, the public catch
        # button remains available until that player calls UNO or another turn starts.
        if len(player.hand) == 1:
            player.uno_called = False

        if card.value == "reverse":
            self.direction *= -1
            self._advance(2 if len(self.players) == 2 else 1)
        elif card.value == "skip":
            self._advance(2)
        elif card.value in {"draw2", "wild4"}:
            self._advance()
            victim = self.current_player
            self._draw_penalty(victim, 4 if card.value == "wild4" else 2)
            self._advance()
        else:
            self._advance()
        return card

    def _draw_penalty(self, player: UNOPlayer, amount: int) -> list[UNOCard]:
        result = []
        for _ in range(amount):
            self._refill_draw_pile()
            if not self.draw_pile:
                break
            card = self.draw_pile.pop()
            player.hand.append(card)
            result.append(card)
        player.uno_called = False
        if result:
            self.revision += 1
        return result

    def call_uno(self, user_id: int) -> bool:
        player = self.player(user_id)
        if not player or len(player.hand) != 1 or player is not self.current_player:
            # The player can call UNO immediately after their play even though turn
            # control advances; use last_action to verify they are the last actor.
            if not player or len(player.hand) != 1 or player.uno_called:
                return False
            if not self.last_action.startswith(f"{player.name} لعب"):
                return False
        player.uno_called = True
        self.last_action = f"{player.name} قال UNO!"
        return True

    def catch_uno(self, catcher_id: int, target_id: int) -> int:
        target = self.player(target_id)
        catcher = self.player(catcher_id)
        if self.finished or target is None or catcher is None or target.user_id == catcher.user_id:
            return 0
        if len(target.hand) != 1 or target.uno_called:
            return 0
        drawn = self._draw_penalty(target, 2)
        self.last_action = f"{catcher.name} صاد UNO قبل {target.name} — +2"
        return len(drawn)

    def swap_card(self, user_id: int) -> None:
        """Once per match, exchange one random card without reducing hand size."""
        player = self.player(user_id)
        if self.finished or player is None or player is not self.current_player:
            raise ValueError("not_your_turn")
        if user_id in self.swap_used or len(player.hand) < 2:
            raise ValueError("swap_unavailable")
        self._refill_draw_pile()
        if not self.draw_pile:
            raise ValueError("swap_unavailable")
        index = self.rng.randrange(len(player.hand))
        old = player.hand[index]
        player.hand[index] = self.draw_pile.pop()
        self.draw_pile.insert(0, old)
        self.swap_used.add(user_id)
        self.revision += 1
        self.last_action = f"{player.name} استخدم تبديل الورقة التكتيكي"

    def legal_draw_required(self, user_id: int) -> bool:
        return not self.playable_indices(user_id)


def render_uno_board(state: UNOState, avatars: dict[int, Image.Image] | None = None) -> Image.Image:
    from prime_games.eclipse_multiplayer import render_uno, uno_snapshot
    return render_uno(uno_snapshot(state), avatars)


def _uno_file(public, avatars, settings=None):
    from prime_games.eclipse_multiplayer import render_uno, frame_file
    from prime_games.studio import render_profile
    with render_profile(settings):
        return frame_file(render_uno(public,avatars),"prime-uno-board.png",
                          victory=public.finished and public.winner_id is not None)

class UNOHandView(discord.ui.View):
    """Private ephemeral hand; only playable cards are enabled."""
    def __init__(self, game: "UNOGameView", user_id: int, page: int = 0):
        super().__init__(timeout=90)
        self.game = game
        self.user_id = int(user_id)
        self.message: discord.WebhookMessage | None = None
        player = game.state.player(self.user_id)
        if not player:
            return
        self.revision = game.state.revision
        self.page = max(0, min(page, max(0, (len(player.hand)-1)//20)))
        legal = set(game.state.playable_indices(self.user_id))
        for offset, card in enumerate(player.hand[self.page*20:(self.page+1)*20]):
            index = self.page*20 + offset
            button = discord.ui.Button(label=card.label[:80], style=discord.ButtonStyle.success if index in legal else discord.ButtonStyle.secondary,
                                       disabled=index not in legal, row=offset // 5)
            button.callback = self._play_callback(index)
            self.add_item(button)
        for delta, label in ((-1, "السابق"), (1, "التالي")):
            dest = self.page + delta
            if 0 <= dest <= (len(player.hand)-1)//20:
                nav = discord.ui.Button(label=label, row=4, style=discord.ButtonStyle.secondary)
                async def navigate(interaction, dest=dest):
                    view = UNOHandView(self.game, self.user_id, dest)
                    await interaction.response.edit_message(content=f"أوراقك · صفحة {dest+1}", view=view)
                    self.stop()
                nav.callback = navigate
                self.add_item(nav)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if int(interaction.user.id) != self.user_id:
            await interaction.response.send_message("هذه اليد خاصة بصاحبها فقط.", ephemeral=True)
            return False
        return True

    def _play_callback(self, card_index: int):
        async def callback(interaction: discord.Interaction):
            if self.revision != self.game.state.revision or self.game.state.finished:
                await interaction.response.send_message("تغيرت يدك؛ افتح أوراقي مجددًا.", ephemeral=True)
                return
            player = self.game.state.player(self.user_id)
            if not player or self.game.state.current_player.user_id != self.user_id:
                await interaction.response.send_message("ليس دورك الآن.", ephemeral=True)
                return
            card = player.hand[card_index] if card_index < len(player.hand) else None
            if card is None or not can_play(card, self.game.state.top_card, self.game.state.current_color):
                await interaction.response.send_message("هذه الورقة لم تعد صالحة للعب.", ephemeral=True)
                return
            if card.value in {"wild", "wild4"}:
                await interaction.response.send_message("اختر اللون القادم:", view=UNOColorView(self.game, self.user_id, card_index), ephemeral=True)
                return
            try:
                self.game.state.play_card(self.user_id, card_index)
            except ValueError as exc:
                await interaction.response.send_message(f"تعذر لعب الورقة: {exc}", ephemeral=True)
                return
            await interaction.response.send_message("تم لعب الورقة.", ephemeral=True)
            await self.game.refresh_board()

        return callback


class UNOColorView(discord.ui.View):
    def __init__(self, game: "UNOGameView", user_id: int, card_index: int):
        super().__init__(timeout=45)
        self.game, self.user_id, self.card_index = game, int(user_id), int(card_index)
        self.revision = game.state.revision
        for color in UNO_COLORS:
            button = discord.ui.Button(label=COLOR_LABELS[color], style=discord.ButtonStyle.primary)
            button.callback = self._callback(color)
            self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if int(interaction.user.id) != self.user_id:
            await interaction.response.send_message("اختيار اللون متاح للاعب صاحب الدور فقط.", ephemeral=True)
            return False
        return True

    def _callback(self, color: str):
        async def callback(interaction: discord.Interaction):
            if self.revision != self.game.state.revision or self.game.state.finished:
                await interaction.response.send_message("تغيرت اليد؛ افتح أوراقك مرة أخرى.", ephemeral=True)
                return
            try:
                self.game.state.play_card(self.user_id, self.card_index, chosen_color=color)
            except ValueError as exc:
                await interaction.response.send_message(f"تعذر تغيير اللون: {exc}", ephemeral=True)
                return
            await interaction.response.edit_message(content=f"اخترت اللون {COLOR_LABELS[color]}.", view=None)
            await self.game.refresh_board()
        return callback


class UNOGameView(discord.ui.View):
    def __init__(self, cog: "VisualUNO", state: UNOState, avatars: dict[int, Image.Image]):
        super().__init__(timeout=UNO_SECONDS * 10)
        self.cog, self.state, self.avatars = cog, state, avatars
        self.message: discord.Message | None = None
        self._lock = asyncio.Lock()
        self._render_lock = asyncio.Lock()
        self.add_item(discord.ui.Button(label="🎴 أوراقي", style=discord.ButtonStyle.primary, row=0, custom_id="uno:hand"))
        self.children[-1].callback = self._hand_callback
        self.add_item(discord.ui.Button(label="➕ سحب ورقة", style=discord.ButtonStyle.secondary, row=0, custom_id="uno:draw"))
        self.children[-1].callback = self._draw_callback
        self.add_item(discord.ui.Button(label="🔊 أونو!", style=discord.ButtonStyle.success, row=0, custom_id="uno:call"))
        self.children[-1].callback = self._uno_callback
        self.add_item(discord.ui.Button(label="🔥 صيد أونو!", style=discord.ButtonStyle.danger, row=0, custom_id="uno:catch"))
        self.children[-1].callback = self._catch_callback
        swap = discord.ui.Button(label="تبديل تكتيكي", style=discord.ButtonStyle.secondary, row=1, custom_id="uno:swap")
        swap.callback = self._swap_callback
        self.add_item(swap)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if self.state.finished:
            await interaction.response.send_message("انتهت المباراة.", ephemeral=True)
            return False
        return True

    async def _hand_callback(self, interaction: discord.Interaction):
        user_id = int(interaction.user.id)
        player = self.state.player(user_id)
        if not player:
            await interaction.response.send_message("أنت لست ضمن هذه المباراة.", ephemeral=True)
            return
        view = UNOHandView(self, user_id)
        cards = "\n".join(f"{i+1}. {'✅' if i in self.state.playable_indices(user_id) else '▫️'} {card.label}" for i, card in enumerate(player.hand[:20]))
        await interaction.response.send_message(f"**أوراقك الخاصة**\n{cards or 'لا توجد أوراق.'}\n\nالأخضر يعني ورقة قابلة للعب.", view=view, ephemeral=True)

    async def _swap_callback(self, interaction: discord.Interaction):
        if not rule_setting(self,"swap",True):
            await interaction.response.send_message("التبديل معطل في هذه المباراة.",ephemeral=True)
            return
        try:
            self.state.swap_card(int(interaction.user.id))
        except ValueError:
            await interaction.response.send_message("التبديل مرة واحدة لصاحب الدور، مع ورقتين على الأقل.", ephemeral=True)
            return
        await interaction.response.send_message("تم التبديل. افتح أوراقك لمشاهدة اليد الجديدة.", ephemeral=True)
        await self.refresh_board()

    async def _draw_callback(self, interaction: discord.Interaction):
        user_id = int(interaction.user.id)
        if not self.state.player(user_id):
            await interaction.response.send_message("أنت لست ضمن هذه المباراة.", ephemeral=True)
            return
        if self.state.current_player.user_id != user_id:
            await interaction.response.send_message("ليس دورك الآن.", ephemeral=True)
            return
        if self.state.playable_indices(user_id):
            await interaction.response.send_message("لديك ورقة قابلة للعب؛ العبها بدل السحب.", ephemeral=True)
            return
        try:
            cards = self.state.draw_cards(user_id, 1)
        except ValueError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        self.state.last_action = f"{self.state.current_player.name} سحب ورقة"
        if not cards or not can_play(cards[0], self.state.top_card, self.state.current_color):
            self.state._advance()
        await interaction.response.send_message(f"سحبت ورقة سرًا: {cards[0].label if cards else 'الكومة فارغة'}. افتح 🎴 أوراقي لاختيارها إذا أصبحت قابلة للعب.", ephemeral=True)
        await self.refresh_board()

    async def _uno_callback(self, interaction: discord.Interaction):
        user_id = int(interaction.user.id)
        if not self.state.player(user_id):
            await interaction.response.send_message("أنت لست ضمن هذه المباراة.", ephemeral=True)
            return
        if self.state.call_uno(user_id):
            await interaction.response.send_message("🔊 تم تسجيل نداء UNO!", ephemeral=True)
            await self.refresh_board()
        else:
            await interaction.response.send_message("يمكنك قول UNO عندما تبقى معك ورقة واحدة، قبل أن يصطادك لاعب آخر.", ephemeral=True)

    async def _catch_callback(self, interaction: discord.Interaction):
        catcher_id = int(interaction.user.id)
        if not self.state.player(catcher_id):
            await interaction.response.send_message("صيد أونو متاح للاعبي المباراة فقط.", ephemeral=True)
            return
        eligible = [p for p in self.state.players if p.user_id != catcher_id and len(p.hand) == 1 and not p.uno_called]
        if not eligible:
            await interaction.response.send_message("لا يوجد لاعب مكشوف بلا نداء UNO.", ephemeral=True)
            return
        # Catch the first eligible player; list targets explicitly to avoid accidental punishment.
        await interaction.response.send_message("اختر اللاعب الذي تريد اصطياده:", view=UNOCatchView(self, catcher_id), ephemeral=True)

    async def refresh_board(self):
        if not self.message:
            return
        from prime_games.eclipse_multiplayer import uno_snapshot
        async with self._render_lock:
            # AI turns are serialized before rendering; no Discord account actions.
            for _ in range(40):
                if self.state.finished or not is_ai(self.state.current_player.member):break
                p=self.state.current_player
                legal=self.state.playable_indices(p.user_id)
                if not legal:
                    drawn=self.state.draw_cards(p.user_id)
                    if not drawn or not can_play(drawn[0],self.state.top_card,self.state.current_color):self.state._advance();continue
                    legal=self.state.playable_indices(p.user_id)
                preferred=max(legal,key=lambda n:3 if p.hand[n].value in {"draw2","wild4","skip","reverse"} else 1)
                n=choose(p.member,legal,preferred=preferred);card=p.hand[n]
                color=max(UNO_COLORS,key=lambda c:sum(v.color==c for v in p.hand)) if card.color is None else None
                self.state.play_card(p.user_id,n,chosen_color=color)
                if len(p.hand)==1 and not self.state.finished:self.state.call_uno(p.user_id)
            if not self.state.finished and is_ai(self.state.current_player.member):self.state.finished=True
            public = uno_snapshot(self.state)
            embed = self.embed()
            file = await asyncio.to_thread(_uno_file, public, dict(self.avatars),getattr(self,'studio_profile',None))
            try:
                # If another action changed the public board during rendering, its
                # refresh will publish the newer snapshot after this lock releases.
                content = None
                if public.finished:
                    winner = next((p for p in public.players if p.user_id==public.winner_id),None)
                    content = f"🏆 **فاز {winner.name} في Visual UNO!**" if winner else "انتهت الجلسة."
                    self.stop()
                    await self.cog.release(self)
                embed.set_image(url=f"attachment://{file.filename}")
                await self.message.edit(content=content,embed=embed,attachments=[file],view=None if public.finished else self)
            except discord.HTTPException:
                logger.exception("Could not refresh UNO board")
            finally:
                file.close()

    async def on_timeout(self):
        self.state.finished = True
        try:
            if self.message:
                await self.message.edit(content="انتهت الجلسة بسبب عدم النشاط.", view=None)
        finally:
            await self.cog.release(self)

    def embed(self) -> discord.Embed:
        state = self.state
        current = state.current_player.name if not state.finished else "انتهت المباراة"
        color = int(COLOR_HEX[state.current_color].replace("#", ""), 16)
        embed = discord.Embed(title="🎴 Visual Multiplayer UNO", description=state.last_action, color=color)
        embed.add_field(name="الدور الحالي", value=current, inline=True)
        embed.add_field(name="اللون", value=COLOR_LABELS[state.current_color], inline=True)
        embed.add_field(name="الاتجاه", value="↻ مع عقارب الساعة" if state.direction == 1 else "↺ عكس عقارب الساعة", inline=True)
        embed.add_field(name="طريقة اللعب", value="افتح أوراقي سرًا، العب الورقة الخضراء، واسحب فقط إذا لم تملك ورقة صالحة.", inline=False)
        embed.add_field(name="قدرات المباراة", value="تبديل ورقة عشوائية مرة لكل لاعب · يد خاصة متعددة الصفحات · +4 تطبق عقوبتها.", inline=False)
        embed.set_footer(text="PRIME • UNO TACTICAL • 2–8 players")
        return embed


class UNOCatchView(discord.ui.View):
    def __init__(self, game: UNOGameView, catcher_id: int):
        super().__init__(timeout=30)
        self.game, self.catcher_id = game, int(catcher_id)
        targets = [p for p in game.state.players if p.user_id != catcher_id and len(p.hand) == 1 and not p.uno_called]
        for index, player in enumerate(targets[:25]):
            button = discord.ui.Button(label=player.name[:80], style=discord.ButtonStyle.danger)
            button.callback = self._callback(player.user_id)
            self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if int(interaction.user.id) != self.catcher_id:
            await interaction.response.send_message("هذه قائمة الصيد خاصة بك.", ephemeral=True)
            return False
        return True

    def _callback(self, target_id: int):
        async def callback(interaction: discord.Interaction):
            amount = self.game.state.catch_uno(self.catcher_id, target_id)
            if amount:
                await interaction.response.edit_message(content=f"🔥 تم اصطياد اللاعب! سحب {amount} ورقتين عقوبة.", view=None)
                await self.game.refresh_board()
            else:
                await interaction.response.edit_message(content="فاتتك الفرصة؛ لا توجد مخالفة UNO صالحة الآن.", view=None)
        return callback


class VisualUNO(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.games: dict[int, UNOGameView] = {}
        self.lock = asyncio.Lock()

    async def release(self, game: UNOGameView):
        guild_id = getattr(getattr(game.message, "guild", None), "id", None)
        if guild_id is not None:
            async with self.lock:
                if self.games.get(int(guild_id)) is game:
                    self.games.pop(int(guild_id), None)

    @app_commands.command(name="uno_visual", description="ابدأ لعبة أونو المرئية (2–8 لاعبين)")
    @app_commands.guild_only()
    async def uno_visual(self, interaction: discord.Interaction):
        await self.launch_arcade(interaction)

    async def launch_arcade(self, interaction: discord.Interaction):
        from prime_games.legacy_ui import allowed,publish_legacy_lobby
        from prime_games.launch_context import LaunchContext
        interaction=LaunchContext.from_origin(interaction)
        if not await allowed(interaction,"uno_visual"):
            return
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.notify("اللعبة متاحة داخل السيرفر فقط.")
            return
        guild_id = int(interaction.guild.id)
        async with self.lock:
            if guild_id in self.games:
                await interaction.notify("توجد مباراة UNO نشطة في هذا السيرفر.")
                return

        async def on_start(lobby_interaction: discord.Interaction, members: list[discord.Member]):
            if not MIN_PLAYERS <= len(members) <= MAX_PLAYERS:
                await lobby_interaction.followup.send("تحتاج أونو إلى 2–8 لاعبين.", ephemeral=True)
                return
            try:
                state = UNOState.new_game(members)
            except ValueError as exc:
                await lobby_interaction.followup.send(str(exc), ephemeral=True)
                return
            game = UNOGameView(self, state, {})
            from prime_games.studio import profile as load_studio
            game.studio_profile=await load_studio(guild_id,"uno_visual")
            game.timeout=rule_setting(game,"idle_seconds",UNO_SECONDS*10)
            for item in game.children:
                if item.custom_id=="uno:swap":item.disabled=not rule_setting(game,"swap",True)
            async with self.lock:
                if guild_id in self.games:
                    await lobby_interaction.followup.send("توجد مباراة UNO نشطة بالفعل.", ephemeral=True)
                    return
                self.games[guild_id] = game
            avatars = await asyncio.gather(
                *(get_circular_avatar(member, 84, session=getattr(self.bot, "session", None), timeout=3.5)
                  for member in members), return_exceptions=True
            )
            for member, avatar in zip(members, avatars):
                if isinstance(avatar, Image.Image):
                    game.avatars[int(member.id)] = avatar
            from prime_games.eclipse_multiplayer import uno_snapshot
            image_file = await asyncio.to_thread(_uno_file, uno_snapshot(state), dict(game.avatars),game.studio_profile)
            try:
                embed=game.embed();embed.set_image(url=f"attachment://{image_file.filename}")
                game.message = await lobby_interaction.followup.send(embed=embed, file=image_file, view=game, wait=True)
            finally:
                image_file.close()
            await lobby.stop()
        lobby = UniversalLobbyView(
            interaction.user, game_name="Visual Multiplayer UNO",
            rules="2–8 لاعبين. طابق اللون أو الرقم/الرمز، العب التخطي والعكس و+2 والجوكر، وقل UNO عند بقاء ورقة واحدة. السحب متاح عندما لا تملك ورقة قابلة للعب.",
            on_start=on_start, min_players=MIN_PLAYERS, max_players=MAX_PLAYERS,
            timeout=300, avatar_session=getattr(self.bot, "session", None),
        )
        await publish_legacy_lobby(interaction,lobby,"uno_visual")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(VisualUNO(bot))
