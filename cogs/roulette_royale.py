"""Roulette Royale: a visual, turn-based survival game for PRIME."""
from __future__ import annotations
from prime_games.computer_seats import is_ai,choose,response_delay,actor_label
from prime_games.studio_rules import setting as rule_setting
from prime_games.studio import studio_method

import asyncio
import logging
import math
import random
from dataclasses import dataclass, field
from typing import Iterable

import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFilter

from game_engine import (
    CYAN, GREEN, MUTED, PANEL_EDGE, PURPLE, RED, WHITE,
    _font, draw_arabic_text, get_circular_avatar, create_base_canvas, image_to_file,
    create_luxury_canvas, draw_glow_panel, draw_status_avatar, draw_radial_glow, UniversalLobbyView,
)

logger = logging.getLogger("PrimeRouletteRoyale")

MIN_PLAYERS = 3
MAX_PLAYERS = 10
TURN_SECONDS = 15
RESULT_PAUSE_SECONDS = 2.2
SPIN_FRAMES = 7
SPIN_FRAME_DELAY = 0.24
WHEEL_COLORS = ("#8b5cf6", "#0f766e", "#be123c", "#1d4ed8", "#a16207",
                "#6d28d9", "#047857", "#9f1239", "#0369a1", "#7e22ce")


@dataclass
class RoyalePlayer:
    """Per-game state for a participant."""
    member: discord.Member
    alive: bool = True
    shield: bool = False
    used_skills: set[str] = field(default_factory=set)

    @property
    def user_id(self) -> int:
        return int(self.member.id)

    @property
    def name(self) -> str:
        return str(getattr(self.member, "display_name", self.member.name))


def _unique(values: Iterable[int]) -> list[int]:
    return list(dict.fromkeys(int(v) for v in values))


def choose_target(alive_ids: Iterable[int], excluded_id: int | None = None) -> int | None:
    """Pick a random living target, excluding one ID when possible."""
    candidates = [uid for uid in _unique(alive_ids) if uid != excluded_id]
    return random.choice(candidates) if candidates else None


def apply_eliminations(
    players: dict[int, RoyalePlayer],
    requested_ids: Iterable[int],
    *,
    protected_ids: set[int] | None = None,
) -> tuple[list[int], list[int]]:
    """Eliminate living players, consuming a shield instead of eliminating its owner.

    Returns (eliminated_ids, shield_broken_ids). A shield only protects from one
    elimination attempt and is consumed when its owner is targeted.
    """
    protected_ids = protected_ids or set()
    eliminated: list[int] = []
    broken: list[int] = []
    for user_id in _unique(requested_ids):
        player = players.get(user_id)
        if player is None or not player.alive:
            continue
        if user_id in protected_ids or player.shield:
            player.shield = False
            broken.append(user_id)
            continue
        player.alive = False
        eliminated.append(user_id)
    return eliminated, broken


def render_royale_victory(players: dict[int, RoyalePlayer], winner_id: int,
                         round_number: int, avatars: dict[int, Image.Image] | None = None) -> Image.Image:
    from prime_games.eclipse_phase4 import royal_victory
    return royal_victory(players,winner_id,round_number,avatars)


def render_roulette_board(players: dict[int,RoyalePlayer], *, alive_ids: Iterable[int], round_number: int,
                          target_id: int | None = None, spin_angle: float = 0.0, event_text: str | None = None,
                          avatars: dict[int,Image.Image] | None = None, obscure_wheel: bool = False,
                          winner_id: int | None = None) -> Image.Image:
    from prime_games.eclipse_phase4 import roulette,royal_victory
    if winner_id is not None:
        return royal_victory(players,winner_id,round_number,avatars)
    return roulette(players,alive_ids=alive_ids,round_number=round_number,target_id=target_id,
                    spin_angle=spin_angle,event_text=event_text,avatars=avatars,obscure_wheel=obscure_wheel)

class RoyaleTurnView(discord.ui.View):
    """The active target's private action controls for the current 15-second turn."""

    def __init__(self, game: "RouletteRoyaleGame", target_id: int) -> None:
        super().__init__(timeout=rule_setting(game,'turn_seconds',TURN_SECONDS))
        self.game = game
        self.target_id = int(target_id)
        self.action = "eliminate"
        self.choice_id: int | None = None
        self.resolved = False
        self.decision_made = False
        self._build_target_select()
        self._build_skill_buttons()

    def _alive_targets(self) -> list[discord.SelectOption]:
        options = []
        for p in self.game.players.values():
            if p.alive and p.user_id != self.target_id:
                options.append(discord.SelectOption(label=p.name[:100], value=str(p.user_id),
                                                    description="هدف للطرد"[:100]))
        return options[:25]

    def _build_target_select(self) -> None:
        options = self._alive_targets()
        if not options:
            options = [discord.SelectOption(label="لا توجد أهداف متاحة", value="none")]
        select = discord.ui.Select(
            placeholder="اختر اللاعب الذي تريد طرده",
            min_values=1, max_values=1, options=options, row=0,
            custom_id=f"rr:target:{id(self):x}",
        )
        async def callback(interaction: discord.Interaction) -> None:
            if not await self._authorize(interaction):
                return
            value = select.values[0]
            if value == "none":
                await interaction.response.send_message("لا يوجد هدف متاح.", ephemeral=True)
                return
            if self.action not in {"eliminate", "gamble", "breaker", "chain"}:
                await interaction.response.send_message("اختر مهارة تتطلب هدفًا أولًا.", ephemeral=True)
                return
            chosen = self.game.players[int(value)]
            if not chosen.alive or int(value) == self.target_id:
                await interaction.response.send_message("هذا الهدف غير متاح.", ephemeral=True)
                return
            if self.action == "breaker" and not chosen.shield:
                await interaction.response.send_message("اختر لاعبًا يحمل درعًا لكسره.", ephemeral=True)
                return
            self.choice_id = int(value)
            labels = {"eliminate": "للإقصاء", "gamble": "للمقامرة", "breaker": "لكسر الدرع"}
            await interaction.response.send_message(
                f"تم تحديد <@{self.choice_id}> {labels.get(self.action, 'كهدف')}. "
                "اضغط تأكيد القرار خلال الوقت المتبقي.",
                ephemeral=True,
            )
        select.callback = callback
        self.add_item(select)

    def _build_skill_buttons(self) -> None:
        specs = [
            ("eliminate", "إقصاء", discord.ButtonStyle.danger),
            ("shield", "تفعيل درع", discord.ButtonStyle.success),
            ("gamble", "مقامرة 50/50", discord.ButtonStyle.primary),
            ("breaker", "كاسر الدروع", discord.ButtonStyle.danger),
            ("pass", "تمرير العجلة", discord.ButtonStyle.secondary),
            ("chain", "ربط المصير", discord.ButtonStyle.secondary),
            ("reverse", "انعكاس الحظ", discord.ButtonStyle.danger),
        ]
        for index, (skill, label, style) in enumerate(specs):
            button = discord.ui.Button(label=label, style=style, row=1 + index // 3)
            button.disabled = skill in self.game.players[self.target_id].used_skills or (skill == "chain" and (len(self.game.alive_ids) < 3 or bool(getattr(self.game, "_fate_pair", None))))
            button.callback = self._make_skill_callback(skill)
            self.add_item(button)
        confirm = discord.ui.Button(label="تأكيد القرار", emoji="⚔️", style=discord.ButtonStyle.danger, row=3)
        confirm.callback = self._confirm
        self.add_item(confirm)

    def _claim_decision(self) -> bool:
        """Atomically claim this turn before any await; timeout and clicks cannot both win."""
        if self.decision_made or self.resolved or self.game.finished:
            return False
        self.decision_made = True
        self.resolved = True
        self.stop()
        return True

    async def _authorize(self, interaction: discord.Interaction) -> bool:
        if self.decision_made or self.resolved or self.game.finished:
            await interaction.response.send_message("انتهى هذا الدور.", ephemeral=True)
            return False
        if int(interaction.user.id) != self.target_id:
            await interaction.response.send_message("هذه الخيارات مخصصة للاعب المستهدف فقط.", ephemeral=True)
            return False
        if self.game.current_target != self.target_id:
            await interaction.response.send_message("انتهى دورك بالفعل.", ephemeral=True)
            return False
        return True

    def _make_skill_callback(self, skill: str):
        async def callback(interaction: discord.Interaction) -> None:
            if not await self._authorize(interaction):
                return
            player = self.game.players[self.target_id]
            if skill in player.used_skills:
                await interaction.response.send_message("استخدمت هذه المهارة مسبقًا في هذه اللعبة.", ephemeral=True)
                return
            if skill == "shield":
                if not self._claim_decision():
                    await interaction.response.send_message("انتهى هذا الدور بالفعل.", ephemeral=True)
                    return
                player.used_skills.add(skill)
                player.shield = True
                await interaction.response.send_message("تم تفعيل درعك للجولة القادمة.", ephemeral=True)
                await self.game.resolve_turn(self.target_id, action="shield")
                return
            if skill == "pass":
                if not self._claim_decision():
                    await interaction.response.send_message("انتهى هذا الدور بالفعل.", ephemeral=True)
                    return
                player.used_skills.add(skill)
                await interaction.response.send_message("تمرير العجلة وإعادة تدويرها الآن.", ephemeral=True)
                await self.game.resolve_turn(self.target_id, action="pass")
                return
            if skill == "chain" and (len(self.game.alive_ids) < 3 or getattr(self.game, "_fate_pair", None)):
                await interaction.response.send_message("ربط المصير غير متاح الآن.", ephemeral=True)
                return
            self.action = skill
            self.choice_id = None
            if skill == "reverse":
                await interaction.response.send_message("أكد انعكاس الحظ: فرصة لاستهداف خصمين عشوائيين أو خسارة دورك.", ephemeral=True)
                return
            select = next((item for item in self.children if isinstance(item, discord.ui.Select)), None)
            if select is not None:
                candidates = [p for p in self.game.players.values() if p.alive and p.user_id != self.target_id
                              and (skill != "breaker" or p.shield)]
                select.options = [discord.SelectOption(label=p.name[:100], value=str(p.user_id))
                                  for p in candidates[:25]] or [discord.SelectOption(label="لا توجد أهداف", value="none")]
                select.placeholder = {"eliminate": "اختر خصمًا للإقصاء", "gamble": "اختر خصمًا للمقامرة",
                                      "breaker": "اختر لاعبًا مدرعًا"}.get(skill, "اختر هدفًا")
            await interaction.response.send_message("اختر الهدف ثم أكد القرار قبل انتهاء المهلة.", ephemeral=True)
        return callback

    async def _confirm(self, interaction: discord.Interaction) -> None:
        if not await self._authorize(interaction):
            return
        if self.action in {"eliminate", "gamble", "breaker", "chain"} and self.choice_id is None:
            await interaction.response.send_message("اختر هدفًا من القائمة أولًا.", ephemeral=True)
            return
        if not self._claim_decision():
            await interaction.response.send_message("انتهى هذا الدور بالفعل.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        await self.game.resolve_turn(self.target_id, action=self.action, choice_id=self.choice_id)

    async def on_timeout(self) -> None:
        # Timeout may resolve only a turn that no interaction has already claimed.
        if not self._claim_decision():
            return
        await self.game.resolve_turn(self.target_id, action="timeout")

    async def on_error(self, interaction: discord.Interaction, error: Exception,
                       item: discord.ui.Item[object]) -> None:
        logger.exception("Roulette Royale turn interaction failed", exc_info=error)
        if not interaction.response.is_done():
            await interaction.response.send_message("تعذر تنفيذ الحركة. حاول مجددًا.", ephemeral=True)


class RouletteRoyaleGame:
    """Owns the game state and serializes all turn resolution."""

    def __init__(self, cog: "RouletteRoyale", players: list[discord.Member]) -> None:
        if not MIN_PLAYERS <= len(players) <= MAX_PLAYERS:
            raise ValueError(f"player_count_must_be_{MIN_PLAYERS}_to_{MAX_PLAYERS}")
        self.cog = cog
        self.players: dict[int, RoyalePlayer] = {int(p.id): RoyalePlayer(p) for p in players}
        if len(self.players) != len(players):
            raise ValueError("duplicate_player_ids")
        self.alive_ids = list(self.players)
        self.round_number = 0
        self.current_target: int | None = None
        self.finished = False
        self.event_text: str | None = None
        self.message: discord.Message | None = None
        self.guild_id: int | None = None
        self.avatars: dict[int, Image.Image] = {}
        self._lock = asyncio.Lock()
        self._runner: asyncio.Task | None = None
        self._turn_view: RoyaleTurnView | None = None
        self._last_eliminated: list[int] = []
        self._last_message_text: str | None = None
        self._pending_pass_target: int | None = None

    async def start(self, message: discord.Message) -> None:
        self.message = message
        await self._load_avatars()
        await self._update_board("بدأت روليت الملوك! استعدوا...")
        self._runner = asyncio.create_task(self.run(), name=f"prime-roulette-royale-{self.guild_id}")

    async def _load_avatars(self) -> None:
        session = getattr(self.cog.bot, "session", None)
        if session is not None and getattr(session, "closed", False):
            session = None
        async def load(p: RoyalePlayer):
            avatar = await get_circular_avatar(p.member, 54, session=session, timeout=3.5)
            return p.user_id, avatar
        results = await asyncio.gather(*(load(p) for p in self.players.values()), return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                logger.warning("Could not load Roulette Royale avatar", exc_info=result)
            else:
                self.avatars[result[0]] = result[1]

    @studio_method
    def _render(self, target_id: int | None = None, angle: float = 0, obscure: bool = False) -> discord.File:
        if self.finished and len(self.alive_ids) == 1:
            image = render_royale_victory(
                self.players, self.alive_ids[0], max(1, self.round_number), self.avatars
            )
        else:
            image = render_roulette_board(
                self.players, alive_ids=self.alive_ids, round_number=max(1, self.round_number),
                target_id=target_id, spin_angle=angle, event_text=self.event_text,
                avatars=self.avatars, obscure_wheel=obscure,
            )
        from prime_games.eclipse_multiplayer import frame_file
        return frame_file(image,"prime-roulette-royale.png",victory=self.finished and len(self.alive_ids)==1)

    def _embed(self, text: str) -> discord.Embed:
        alive = [f"<@{uid}>" for uid in self.alive_ids]
        embed = discord.Embed(title="👑 روليت الملوك | Roulette Royale",
                              description=text[:4000],
                              color=0x35E68B if self.finished else 0xA855F7)
        if alive:
            embed.add_field(name=f"الأحياء ({len(alive)})", value=", ".join(alive)[:1024], inline=False)
        embed.add_field(name="الجولة", value=str(max(1, self.round_number)), inline=True)
        if self.event_text:
            embed.add_field(name="حدث العالم", value=self.event_text[:1024], inline=True)
        embed.set_footer(text="PRIME • Roulette Royale • مدة القرار قابلة للتخصيص")
        return embed

    async def _update_board(self, text: str, *, target_id: int | None = None,
                            angle: float = 0, obscure: bool = False,
                            view: discord.ui.View | None = None) -> None:
        if self.message is None:
            return
        file = await asyncio.to_thread(self._render,target_id,angle,obscure)
        embed=self._embed(text)
        embed.set_image(url=f"attachment://{file.filename}")
        try:
            await self.message.edit(content=None, embed=embed,
                                    attachments=[file], view=view)
        except discord.HTTPException:
            logger.exception("Could not update Roulette Royale board")
            try:
                await self.message.edit(embed=self._embed(text), view=view)
            except discord.HTTPException:
                logger.error("Fallback board update also failed", exc_info=True)
        finally:
            file.close()

    async def _spin(self, target_id: int) -> None:
        # Animate toward the exact slice containing the selected target. The
        # pointer is fixed at the top, so the final angle must align that slice.
        living = [p.user_id for p in self.players.values() if p.alive]
        if target_id not in living:
            raise ValueError("roulette_target_is_not_alive")
        step = 360.0 / len(living)
        target_index = living.index(target_id)
        final_angle = (-(target_index + 0.5) * step) % 360.0
        start_angle = final_angle + 360.0 * 4 + random.uniform(0, step)
        for frame in range(1, SPIN_FRAMES + 1):
            progress = frame / SPIN_FRAMES
            # Ease-out curve: fast at first, slowing toward the chosen slice.
            eased = 1.0 - (1.0 - progress) ** 2
            angle = start_angle * (1.0 - eased) + final_angle * eased
            await self._update_board("تدور العجلة... لحظات ويُكشف المستهدف!", angle=angle)
            await asyncio.sleep(SPIN_FRAME_DELAY)
        await self._update_board(f"توقفت العجلة على {actor_label(target_id)}!", target_id=target_id)

    async def _reroll_target(self, target_id: int) -> None:
        if self.finished or target_id not in self.alive_ids:
            return
        await self._spin(target_id)
        self.current_target = target_id
        view = RoyaleTurnView(self, target_id)
        self._turn_view = view
        await self._update_board(f"الدور ينتقل إلى {actor_label(target_id)}! أمامك {rule_setting(self,'turn_seconds',TURN_SECONDS)} ثانية.",
                                 target_id=target_id, view=view)
        try:
            await asyncio.wait_for(self._wait_until_turn_resolved(view), timeout=rule_setting(self,'turn_seconds',TURN_SECONDS) + 1)
        except asyncio.TimeoutError:
            # Watchdog fallback; the View timeout normally claims the turn at 15 seconds.
            if view._claim_decision():
                await self.resolve_turn(target_id, action="timeout")
        view.stop()

    async def run(self) -> None:
        try:
            while not self.finished and len(self.alive_ids) > 1:
                self.round_number += 1
                self._last_eliminated = []
                self.event_text = None
                if self.round_number % 3 == 0:
                    # Blind Storm is a visual-only event; it never changes game fairness.
                    self.event_text = random.choice([
                        "العاصفة العمياء: تفاصيل العجلة مخفية!",
                        "اضطراب الطاقة: الجولة مشحونة!",
                        "كسوف الملوك: لا تثق بالحظ!",
                    ])
                    if "العاصفة العمياء" in self.event_text:
                        await self._update_board("العاصفة العمياء! العجلة مخفية مؤقتًا.", obscure=True)
                        await asyncio.sleep(1.8)
                target_id = random.choice(self.alive_ids)
                await self._spin(target_id)
                self.current_target = target_id
                view = RoyaleTurnView(self, target_id)
                self._turn_view = view
                await self._update_board(
                    f"دور {actor_label(target_id)}! أمامك **{rule_setting(self,'turn_seconds',TURN_SECONDS)} ثانية** لاختيار قرارك. "
                    "عدم اتخاذ قرار يعني الطرد تلقائيًا.",
                    target_id=target_id, view=view,
                )
                # Wait for the view's timeout or for a callback to resolve the turn.
                try:
                    await asyncio.wait_for(self._wait_until_turn_resolved(view), timeout=rule_setting(self,'turn_seconds',TURN_SECONDS) + 1)
                except asyncio.TimeoutError:
                    if view._claim_decision():
                        await self.resolve_turn(target_id, action="timeout")
                view.stop()

                # A pass rerolls serially inside the same round; no competing background task.
                while self._pending_pass_target is not None and not self.finished and len(self.alive_ids) > 1:
                    next_target = self._pending_pass_target
                    self._pending_pass_target = None
                    if next_target in self.alive_ids:
                        await self._reroll_target(next_target)
                self.current_target = None
                if self.finished:
                    break
                await asyncio.sleep(RESULT_PAUSE_SECONDS)
            await self._finish_if_needed()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Roulette Royale game loop crashed")
            await self._update_board("⚠️ حدث خطأ داخلي وتم إيقاف اللعبة بأمان.")
        finally:
            if self.finished:
                await self.cog._release_game(self)

    async def _wait_until_turn_resolved(self, view: RoyaleTurnView) -> None:
        player=self.players[view.target_id]
        if is_ai(player.member):
            await asyncio.sleep(min(response_delay(player.member),rule_setting(self,"turn_seconds",TURN_SECONDS)/2))
            if not view._claim_decision():return
            opponents=[uid for uid in self.alive_ids if uid!=view.target_id]
            shields=[uid for uid in opponents if self.players[uid].shield]
            allowed=[a for a in ("eliminate","gamble","reverse","pass","shield","breaker") if a not in player.used_skills and (a!="breaker" or shields) and (a!="shield" or not player.shield)]
            preferred="breaker" if shields and "breaker" in allowed else "shield" if player.member.style=="cautious" and "shield" in allowed else "eliminate"
            action=choose(player.member,allowed,preferred=preferred) or "timeout"
            if action=="shield":player.shield=True;player.used_skills.add("shield")
            await self.resolve_turn(view.target_id,action=action,choice_id=random.choice(shields if action=="breaker" else opponents) if opponents else None)
            return
        while not view.resolved and not self.finished:
            await asyncio.sleep(0.1)

    async def resolve_turn(self, target_id: int, *, action: str, choice_id: int | None = None) -> None:
        async with self._lock:
            if self.finished or self.current_target != int(target_id):
                return
            actor = self.players.get(int(target_id))
            if actor is None or not actor.alive:
                return
            eliminated: list[int] = []
            broken: list[int] = []
            message = ""
            if action == "timeout":
                eliminated, broken = apply_eliminations(self.players, [target_id])
                message = f"⏰ انتهى الوقت! {'انكسر الدرع وأنقذ' if broken else 'تم طرد'} {actor_label(target_id)}."
            elif action == "shield":
                message = f"🛡️ {actor_label(target_id)} فعّل الدرع، وسيصد محاولة طرد واحدة في الجولة القادمة."
            elif action == "pass":
                actor.used_skills.add("pass")
                candidates = [uid for uid in self.alive_ids if uid != target_id]
                if candidates:
                    self._pending_pass_target = random.choice(candidates)
                    message = f"تم تمرير العجلة؛ الدور ينتقل إلى {actor_label(self._pending_pass_target)}."
                else:
                    message = "لا يوجد لاعب آخر لإعادة تدوير العجلة."
            elif action == "eliminate":
                if choice_id is None or choice_id not in self.players or not self.players[choice_id].alive or choice_id == target_id:
                    eliminated, broken = apply_eliminations(self.players, [target_id])
                    message = "الهدف غير صالح؛ تم تطبيق عقوبة الدور."
                else:
                    actor.used_skills.add("eliminate")
                    eliminated, broken = apply_eliminations(self.players, [choice_id])
                    message = f"{actor_label(target_id)} اختار إقصاء {actor_label(choice_id)}."
            elif action == "breaker":
                if choice_id is None or choice_id not in self.players or not self.players[choice_id].alive or not self.players[choice_id].shield:
                    eliminated, broken = apply_eliminations(self.players, [target_id])
                    message = "لم يعد الهدف مدرعًا؛ فشل كاسر الدروع."
                else:
                    actor.used_skills.add("breaker")
                    self.players[choice_id].shield = False
                    self.players[choice_id].alive = False
                    eliminated = [choice_id]
                    message = f"كاسر الدروع اخترق درع {actor_label(choice_id)} وأقصاه."
            elif action == "gamble":
                if choice_id is None or choice_id not in self.players or not self.players[choice_id].alive or choice_id == target_id:
                    eliminated, broken = apply_eliminations(self.players, [target_id])
                    message = "هدف المقامرة غير صالح؛ انقلبت المخاطرة عليك."
                else:
                    actor.used_skills.add("gamble")
                    if random.random() < 0.5:
                        eliminated, broken = apply_eliminations(self.players, [choice_id])
                        actor.shield = True
                        message = f"نجحت المقامرة: أُقصي {actor_label(choice_id)} وحصلت على درع."
                    else:
                        eliminated, broken = apply_eliminations(self.players, [target_id])
                        message = f"فشلت المقامرة؛ أُقصي {actor_label(target_id)}."
            elif action == "chain":
                if len(self.alive_ids) < 3 or getattr(self, "_fate_pair", None) or choice_id is None or choice_id not in self.players or not self.players[choice_id].alive or choice_id == target_id:
                    message = "🔗 لم يعد هدف الربط متاحًا؛ لم تُستهلك المهارة."
                else:
                    actor.used_skills.add("chain")
                    self.players[choice_id].used_skills.add("_fate_link")
                    actor.used_skills.add("_fate_link")
                    self._fate_pair = (target_id, choice_id)
                    self._fate_round = self.round_number
                    message = f"🔗 ارتبط مصير {actor_label(target_id)} و{actor_label(choice_id)} في الجولة القادمة."
            elif action == "reverse":
                actor.used_skills.add("reverse")
                if random.random() < 0.5:
                    candidates = [uid for uid in self.alive_ids if uid != target_id]
                    victims = random.sample(candidates, min(2, len(candidates)))
                    eliminated, broken = apply_eliminations(self.players, victims)
                    message = "🔄 نجحت المقامرة! تم استهداف خصمين عشوائيين: " + (
                        ", ".join(f"<@{uid}>" for uid in eliminated + broken) or "لم يتأثر أحد بسبب الدروع."
                    )
                else:
                    eliminated, broken = apply_eliminations(self.players, [target_id])
                    message = f"💥 فشلت المقامرة! {'انكسر درعك' if broken else f'تم طرد {actor_label(target_id)}'}."
            else:
                logger.warning("Unknown Roulette Royale action: %s", action)
                eliminated, broken = apply_eliminations(self.players, [target_id])
                message = "⚠️ تعذر فهم القرار؛ تم تطبيق الطرد التلقائي."
            self._last_eliminated.extend(eliminated)
            self.alive_ids = [uid for uid in self.alive_ids if self.players[uid].alive]
            link_messages: list[str] = []
            self._apply_fate_link(message_parts=link_messages)
            if link_messages:
                message += "\n" + "\n".join(link_messages)
            self._turn_view = None
            self._last_message_text = message
        await self._update_board(message, target_id=target_id)
        await self._finish_if_needed()

    def _apply_fate_link(self, message_parts: list[str] | None = None) -> None:
        pair = getattr(self, "_fate_pair", None)
        if not pair:
            return
        # A link lasts for the next resolution after it is created.
        created_round = getattr(self, "_fate_round", None)
        if created_round is None:
            self._fate_round = self.round_number
            return
        if self.round_number <= created_round:
            return
        first, second = pair
        first_alive = self.players[first].alive
        second_alive = self.players[second].alive
        if first_alive != second_alive and len(self.alive_ids) > 1:
            victim = first if first_alive else second
            self.players[victim].alive = False
            if victim in self.alive_ids:
                self.alive_ids.remove(victim)
            self._last_eliminated.append(victim)
            if message_parts is not None:
                message_parts.append(f"🔗 انكسر رباط المصير وأُخرج <@{victim}>.")
        # Fate-link is explicitly for the next round only, whether or not it
        # triggered, so it cannot unexpectedly eliminate someone later.
        self.players[first].used_skills.discard("_fate_link")
        self.players[second].used_skills.discard("_fate_link")
        self._fate_pair = None
        self._fate_round = None

    async def _finish_if_needed(self) -> None:
        if self.finished:
            return
        self.alive_ids = [uid for uid in self.alive_ids if self.players[uid].alive]
        if len(self.alive_ids) > 1:
            return
        self.finished = True
        if self._turn_view:
            self._turn_view.stop()
        if self.alive_ids:
            winner_id = self.alive_ids[0]
            text = f"🏆👑 **<@{winner_id}> هو ملك روليت الملوك!**\nمبروك الفوز بعد {self.round_number} جولة."
        else:
            # Defensive recovery: avoid a no-winner state if all targets were protected/removed.
            living = [p.user_id for p in self.players.values() if p.alive]
            if living:
                self.alive_ids = [random.choice(living)]
                text = f"🏆👑 **<@{self.alive_ids[0]}> هو ملك روليت الملوك!**"
            else:
                # A simultaneous chain elimination can theoretically remove everyone.
                # Recover deterministically to the required single-winner end state.
                winner_id = random.choice(list(self.players))
                self.players[winner_id].alive = True
                self.alive_ids = [winner_id]
                text = f"🏆👑 **<@{winner_id}> هو ملك روليت الملوك!**\\nحُسمت الجولة بقرار تحكيمي بعد تعادل الإقصاء."
        await self._update_board(text, target_id=self.alive_ids[0] if self.alive_ids else None)

    async def cancel(self) -> None:
        self.finished = True
        if self._turn_view:
            self._turn_view.stop()
        if self._runner and self._runner is not asyncio.current_task() and not self._runner.done():
            self._runner.cancel()
            await asyncio.gather(self._runner, return_exceptions=True)


class RouletteRoyale(commands.Cog):
    """Slash-command entry point and per-guild game registry."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.active_games: dict[int, RouletteRoyaleGame] = {}
        self._game_lock = asyncio.Lock()

    async def _release_game(self, game: RouletteRoyaleGame) -> None:
        if game.guild_id is None:
            return
        async with self._game_lock:
            if self.active_games.get(game.guild_id) is game:
                self.active_games.pop(game.guild_id, None)

    async def cog_unload(self) -> None:
        games = list(self.active_games.values())
        await asyncio.gather(*(game.cancel() for game in games), return_exceptions=True)
        async with self._game_lock:
            self.active_games.clear()

    @app_commands.command(name="roulette_royale",
                          description="ابدأ لعبة روليت الملوك البصرية متعددة اللاعبين")
    @app_commands.guild_only()
    async def roulette_royale(self, interaction: discord.Interaction) -> None:
        await self.launch_arcade(interaction)

    async def launch_arcade(self, interaction: discord.Interaction):
        from prime_games.legacy_ui import allowed,publish_legacy_lobby
        from prime_games.launch_context import LaunchContext
        interaction=LaunchContext.from_origin(interaction)
        if not await allowed(interaction,"roulette_royale"):
            return
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.notify("هذه اللعبة متاحة داخل السيرفر فقط.")
            return

        async def on_start(start_interaction: discord.Interaction, members: list[discord.Member]) -> None:
            guild_id = int(start_interaction.guild_id or interaction.guild_id or 0)
            if not guild_id:
                await start_interaction.followup.send("تعذر تحديد السيرفر.", ephemeral=True)
                return
            async with self._game_lock:
                existing = self.active_games.get(guild_id)
                if existing is not None and not existing.finished:
                    await start_interaction.followup.send(
                        "هناك مباراة روليت ملوك نشطة في هذا السيرفر بالفعل.", ephemeral=True
                    )
                    return
                game = RouletteRoyaleGame(self, members)
                from prime_games.studio import profile as load_studio
                game.studio_profile=await load_studio(guild_id,"roulette_royale")
                game.guild_id = guild_id
                self.active_games[guild_id] = game
            game_message = None
            try:
                initial = game._render()
                embed=game._embed("بدأت اللعبة!");embed.set_image(url=f"attachment://{initial.filename}")
                try:
                    game_message = await start_interaction.followup.send(
                        "👑 استعدوا لروليت الملوك!", embed=embed,
                        file=initial, wait=True,
                    )
                finally:
                    initial.close()
                await game.start(game_message)
            except Exception:
                logger.exception("Failed to start Roulette Royale")
                if game_message is not None:
                    try:
                        await game_message.edit(view=None)
                    except discord.HTTPException:
                        logger.debug("Could not disable failed game message", exc_info=True)
                await self._release_game(game)
                raise

        lobby = UniversalLobbyView(
            interaction.user,
            game_name="روليت الملوك",
            rules=(
                "1) اللعبة من 3 إلى 10 لاعبين.\n"
                "2) كل جولة تستهدف العجلة لاعبًا واحدًا، ويملك 15 ثانية لاتخاذ قرار.\n"
                "3) عدم اتخاذ قرار يؤدي إلى محاولة طرد اللاعب تلقائيًا.\n"
                "4) كل مهارة استراتيجية تستخدم مرة واحدة لكل لاعب.\n"
                "5) آخر لاعب حي يفوز باللقب."
            ),
            on_start=on_start, min_players=MIN_PLAYERS, max_players=MAX_PLAYERS,
            timeout=300, avatar_session=getattr(self.bot, "session", None),
        )
        await publish_legacy_lobby(interaction,lobby,"roulette_royale")


async def setup(bot: commands.Bot) -> None:
    """Load the cog through discord.py's extension mechanism."""
    await bot.add_cog(RouletteRoyale(bot))
