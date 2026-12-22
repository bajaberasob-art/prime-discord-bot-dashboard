"""Discord UI adapter for PRIME's shared, durable mini-game engine."""
from __future__ import annotations

import asyncio
import io
import logging
from types import SimpleNamespace

import discord
from PIL import Image, ImageDraw, ImageFont
from discord import app_commands
from discord.ext import commands, tasks

from prime_games.engine import (
    apply_action,
    attach_message,
    cancel_session,
    create_session,
    ensure_game_schema,
    expire_stale_sessions,
    GAME_SESSION_MAX_IDLE_HOURS,
    get_session,
    list_active_sessions,
)
from prime_games.registry import registry
from prime_games.classic_renderer import render_classic_game
from prime_games.portal import ArcadePortalView, build_portal_embed, render_arcade_banner
from prime_games.lobbies import ensure_lobby_schema, create_lobby, bind_lobby_message, list_lobbies, close_lobby_as_manager, quick_join, get_lobby, invite_code
from prime_games.lobby_ui import ArcadeLobbyView, lobby_embed, room_file, room_lock
from prime_games.stats import player_stats, leaderboard
from prime_games.rewards import get_reward,claim_mission
from prime_games.practice_ui import open_practice
from prime_games.arcade_art import render_game_cover
from prime_games.cosmetics import equipped_cosmetic
from prime_games.shop_ui import open_shop
from prime_games.world_ui import open_world
from prime_games.legacy_ui import open_legacy_library
from prime_games.party_ui import PartyRuntime,open_party_menu
from prime_games.launch_context import LaunchContext
from prime_games.game_catalog import catalog,game_entry,resolve_guild_shortcut,guild_shortcut_sections
from prime_games.legacy_library import LEGACY_GAMES
from command_policy_service import ensure_command_policy,CommandPolicyDenied
from prime_games.tournament_bridge import create_bracket_session,pending_auto_matches
from game_engine import image_to_file
from cogs.card_generator import generate_xo_game_card

logger = logging.getLogger("PrimeGamesCog")

_GAME_TITLES = {
    "math":"PRIME · مبارزة الحساب",
    "sequence":"PRIME · تحدي المتتاليات",
    "color":"PRIME · شفرة الألوان",
    "crystal": "💎 PRIME · صراع الكريستال",
    "xo": "🎮 PRIME · XO",
    "connect4": "🔴 PRIME · أربعة على التوالي",
    "rps": "🪨 PRIME · حجر ورقة مقص",
    "quiz": "🧠 PRIME · تحدّي المعلومات",
    "memory": "🧩 PRIME · تحدّي الذاكرة",
    "dice": "🎲 PRIME · مبارزة النرد",
    "word": "🔐 PRIME · فكّ الكلمة",
}
_GAME_COMMANDS = {
    "xo": ("/game xo @عضو", "ضع X وO في صف أو عمود أو قطر من ثلاثة رموز."),
    "connect4": ("/game connect4 @عضو", "أسقط الرموز في الأعمدة وحاول توصيل أربعة."),
    "rps": ("/game rps @عضو", "اختر حجرًا أو ورقة أو مقصًا؛ الاختيار الأول مخفي."),
    "quiz": ("/game quiz @عضو", "ستة أسئلة عربية، نقطة للإجابة الصحيحة."),
    "memory": ("/game memory @عضو", "اكشف البطاقات المتطابقة واجمع الأزواج قبل خصمك."),
    "dice": ("/game dice @عضو", "مواجهة نرد تكتيكية بثلاثة قلوب وقدرات تُستخدم مرة واحدة."),
    "word": ("/game word @عضو", "فكّ الشفرة عبر نافذة سرية مع تلميح اختياري في ست جولات."),
}
_RPS_LABELS = {
    "rock": "🪨 حجر",
    "paper": "📄 ورقة",
    "scissors": "✂️ مقص",
    "lizard": "🦎 سحلية",
    "spock": "🖖 سبوك",
}


def _game_embed(session: dict, *, reward: int = 0, reward_capped: bool = False) -> discord.Embed:
    """Build a game-specific, readable message from the durable session state."""
    players = [int(value) for value in session.get("players") or []]
    state = session.get("state") or {}
    game_key = str(session.get("game_key") or "xo")
    status = session.get("status")
    winner_id = session.get("winner_id")
    description = ""
    color = 0x7C3AED

    if game_key in {"math","sequence","color"}:
        scores=state.get("scores",{})
        description="\n".join(f"<@{uid}>: **{scores.get(str(uid),0)}** نقطة" for uid in players)
        index=state.get("round",0)
        puzzles=state.get("puzzles",[])
        if status=="active" and index<len(puzzles):
            puzzle=puzzles[index]
            description+=f"\n\n**{puzzle['prompt']}**\nالدور: <@{session.get('current_player_id')}>"
            if game_key=="color":
                description+="\n"+" · ".join(f"{item['name']}: {item['code']}" for item in puzzle["legend"])
    elif game_key == "crystal":
        scores = state.get("scores", {})
        description = "اختر بلورة من اللوحة. كل بلورة مجاورة تملكها تضيف نقطة إضافية.\\n".replace("\\n","\n")
        description += "\n".join(f"<@{uid}>: **{scores.get(str(uid),0)}** نقطة" for uid in players)
        description += f"\nالحركات: {state.get('moves',0)}/{state.get('max_moves',0)}"
        if status == "active":
            description += f"\nالدور: <@{session.get('current_player_id')}>"
    elif game_key == "xo":
        board = state.get("board") or [None] * 9
        description = f"❎ **X:** <@{players[0]}>\n⭕ **O:** <@{players[1]}>\n\n"
        description += "اضغط المربع الذي تريد اللعب فيه. لا يمكن تغيير حركة بعد تسجيلها."
        if state.get("xo_mode"):
            size = 5 if state["xo_mode"] == "grand" else 3
            target = 4 if size == 5 else 3
            used = state.get("freeze_used", [])
            description += f"\n\n**NEON BATTLE {size}×{size}** | صِل {target} رموز. أقدم قطعة تختفي عند تجاوز الحد."
            description += f"\nتجميد X: {'مستخدم' if 'X' in used else 'جاهز'} · O: {'مستخدم' if 'O' in used else 'جاهز'}"
            if state.get("blocked") is not None:
                description += f"\nالخانة المجمدة: **{state['blocked'] + 1}** حتى نهاية دور الخصم."
        if status == "active":
            description += f"\n\n🎯 الدور الآن على <@{session.get('current_player_id')}>"
        elif status == "finished" and winner_id is None:
            description += "\n\n🤝 انتهت المباراة بالتعادل."
        elif status == "cancelled":
            description += "\n\n🔒 تم إيقاف المباراة."

    elif game_key == "connect4":
        board = list(state.get("board") or [None] * 42)
        symbols = {"R": "🔴", "Y": "🟡", None: "⚪"}
        board_lines = [
            " ".join(symbols.get(board[row * 7 + column], "⚪") for column in range(7))
            for row in range(6)
        ]
        description = (
            f"🔴 **الأحمر:** <@{players[0]}>\n"
            f"🟡 **الأصفر:** <@{players[1]}>\n\n"
            + "\n".join(board_lines)
            + "\n\n**الأعمدة:** 1  2  3  4  5  6  7"
        )
        if status == "active":
            description += f"\n🎯 الدور الآن على <@{session.get('current_player_id')}> — اختر عمودًا."
        elif status == "finished" and winner_id is None:
            description += "\n🤝 امتلأت اللوحة وانتهت المباراة بالتعادل."

    elif game_key == "rps":
        choices = state.get("choices") or {}
        last_round = state.get("last_round") or {}
        if status != "active" and not choices:
            choices = last_round.get("choices") or {}
        hp = state.get("hp") or {}
        description = (
            f"⚔️ <@{players[0]}> ضد <@{players[1]}>\n"
            f"❤️ <@{players[0]}>: **{int(hp.get(str(players[0]), 3))}/{state.get('max_hp',4) if state.get('arena_v2') else 3}**"
            f"  •  ❤️ <@{players[1]}>: **{int(hp.get(str(players[1]), 3))}/{state.get('max_hp',4) if state.get('arena_v2') else 3}**\n\n"
        )
        if status == "active":
            chosen = len(state.get("choices") or {})
            description += (
                "✅ سُجّل اختيار اللاعب الأول بشكل مخفي. ينتظر PRIME اختيار الخصم."
                if chosen == 1 else
                "لم يختر اللاعبان بعد؛ اختر حركتك سرًا."
            )
            if last_round:
                previous = last_round.get("choices") or {}
                previous_first = _RPS_LABELS.get(str(previous.get(str(players[0]), "")), "—")
                previous_second = _RPS_LABELS.get(str(previous.get(str(players[1]), "")), "—")
                description += f"\nآخر جولة: {previous_first} مقابل {previous_second}."
                if last_round.get("winner_id") is not None:
                    description += f" الضرر: {int(last_round.get('damage', 0))}."
            description += f"\n\n🎯 الدور الآن على <@{session.get('current_player_id')}>."
        else:
            first = _RPS_LABELS.get(str(choices.get(str(players[0]), "")), "—")
            second = _RPS_LABELS.get(str(choices.get(str(players[1]), "")), "—")
            description += f"🧑 <@{players[0]}>: **{first}**\n🧑 <@{players[1]}>: **{second}**"

    elif game_key == "memory":
        cards = list(state.get("cards") or [])
        matched = {int(value) for value in state.get("matched") or []}
        revealed = {int(value) for value in state.get("revealed") or []}
        board_lines = []
        for row in range(4):
            board_lines.append("  ".join(
                cards[index] if index in matched or index in revealed else "❔"
                for index in range(row * 4, row * 4 + 4)
            ))
        scores = state.get("scores") or {}
        pairs = state.get("pairs") or {}
        combo = state.get("combo") or {}
        combo_player = str(session.get("current_player_id") or "")
        first_score = int(scores.get(str(players[0]), 0))
        second_score = int(scores.get(str(players[1]), 0))
        first_pairs = int(pairs.get(str(players[0]), first_score))
        second_pairs = int(pairs.get(str(players[1]), second_score))
        description = (
            f"🧑 <@{players[0]}>: **{first_score} نقطة** ({first_pairs} أزواج)\n"
            f"🧑 <@{players[1]}>: **{second_score} نقطة** ({second_pairs} أزواج)\n\n"
            + "\n".join(board_lines)
            + f"\n\n🧩 الأزواج المكتشفة: **{len(matched) // 2}/8**"
        )
        if status == "active":
            description += f"\n🔥 مضاعف الكومبو الحالي: **x{min(int(combo.get(combo_player, 0)), 3)}**"
        if state.get("last_match") is True:
            description += "\n✅ تطابق رائع! حصلت على زوج."
        elif state.get("last_match") is False:
            description += "\n👀 البطاقتان مختلفتان؛ تذكّر مكانهما."
        if status == "active":
            description += f"\n🎯 الدور الآن على <@{session.get('current_player_id')}>."
        elif status == "finished" and winner_id is None:
            description += "\n\n🤝 انتهت اللعبة بالتعادل."

    elif game_key == "dice":
        scores = state.get("scores") or {}
        description = (
            f"🧑 <@{players[0]}>: **{int(scores.get(str(players[0]), 0))}** نقاط\n"
            f"🧑 <@{players[1]}>: **{int(scores.get(str(players[1]), 0))}** نقاط\n"
        )
        last_round = state.get("last_round") or {}
        if last_round:
            previous_rolls = last_round.get("rolls") or {}
            description += (
                f"\n**نتيجة الجولة {last_round.get('number', '?')}:** "
                f"🎲 {previous_rolls.get(str(players[0]), '—')} مقابل "
                f"{previous_rolls.get(str(players[1]), '—')}"
            )
            if last_round.get("draw"):
                description += " — تعادل الجولة"
            elif last_round.get("winner_id") is not None:
                description += f" — نقطة لـ <@{last_round['winner_id']}>"
        if status == "active":
            description += f"\n\n**الجولة {int(state.get('round') or 1)} • مواجهة تكتيكية**"
            current_rolls = state.get("round_rolls") or {}
            if current_rolls:
                rolling_player = next(iter(current_rolls))
                description += (
                    f"\n🎲 رمية <@{rolling_player}>: **{current_rolls[rolling_player]}**"
                    "\nبانتظار رمية اللاعب الآخر."
                )
            description += f"\n🎯 الدور الآن على <@{session.get('current_player_id')}>."
        elif status == "finished" and winner_id is None:
            description += "\n\n🤝 انتهت الجولات بالتعادل."

    elif game_key == "word":
        puzzles = list(state.get("puzzles") or [])
        round_index = int(state.get("round_index") or 0)
        scores = state.get("scores") or {}
        description = (
            f"🧑 <@{players[0]}>: **{int(scores.get(str(players[0]), 0))}** نقطة\n"
            f"🧑 <@{players[1]}>: **{int(scores.get(str(players[1]), 0))}** نقطة\n"
        )
        last_answer = state.get("last_answer")
        if last_answer:
            description += "\n✅ إجابة صحيحة!" if last_answer.get("correct") else "\n❌ إجابة غير صحيحة."
        if status == "active" and round_index < len(puzzles):
            puzzle = puzzles[round_index]
            description += (
                f"\n\n**الجولة {round_index + 1} من {len(puzzles)}**"
                f"\n\n🔐 رتّب الحروف: **{puzzle.get('scrambled', '')}**"
                "\nأدخل الكلمة سرًا عبر الزر أسفل الرسالة."
                f"\n\n🎯 الدور الآن على <@{session.get('current_player_id')}>."
            )
        elif status == "finished" and winner_id is None:
            description += "\n\n🤝 انتهى التحدي بالتعادل."

    elif game_key == "quiz":
        questions = list(state.get("questions") or [])
        question_index = int(state.get("question_index") or 0)
        scores = state.get("scores") or {}
        first_score = int(scores.get(str(players[0]), 0))
        second_score = int(scores.get(str(players[1]), 0))
        description = (
            f"🧑 <@{players[0]}>: **{first_score}** نقطة\n"
            f"🧑 <@{players[1]}>: **{second_score}** نقطة\n"
        )
        last_answer = state.get("last_answer")
        if last_answer:
            description += (
                "\n✅ إجابة صحيحة!" if last_answer.get("correct")
                else " \n💡 إجابة غير صحيحة."
            )
        if status == "active" and question_index < len(questions):
            question = questions[question_index]
            options = question.get("options") or []
            description += (
                f"\n\n**السؤال {question_index + 1} من {len(questions)}**\n"
                f"{question.get('question', 'اختر إجابتك:')}\n\n"
                + "\n".join(
                    f"**{index + 1}.** {option}"
                    for index, option in enumerate(options)
                )
                + f"\n\n🎯 الدور الآن على <@{session.get('current_player_id')}>."
            )
        elif status == "finished" and winner_id is None:
            description += "\n\n🤝 انتهى التحدي بالتعادل."

    if state.get("arena_v2"):
        from prime_games.classic_v2 import TITLES
        description = "**" + TITLES[game_key] + "**\n" + description
        if game_key == "connect4":
            description += "\nالجاذبية: " + ("أعلى" if state["gravity"] == "up" else "أسفل") + " · قلب واحد لكل لاعب."
        elif game_key == "rps":
            description += "\nحجر > مقص/سحلية · ورقة > حجر/سبوك · مقص > ورقة/سحلية · سحلية > سبوك/ورقة · سبوك > مقص/حجر."
        elif game_key == "quiz" and status == "active":
            description += f"\nقيمة السؤال: {questions[question_index].get('value',1)}"
            removed = state.get("removed_options", {}).get(str(question_index), [])
            if removed:
                description += "\nخيارات مستبعدة: " + "، ".join(str(i+1) for i in removed)
        if game_key in {"dice","rps"}:
            description += "\nالصحة: " + " · ".join(f"<@{p}> {state['hp'][str(p)]}/{state.get('max_hp',4)}" for p in players)
        if state.get("arena_event"):
            description += "\n⚡ " + state["arena_event"]
    if status == "finished":
        if winner_id is not None:
            description += f"\n\n🏆 **الفائز: <@{winner_id}>**"
            if reward:
                description += f"\n💰 أضيفت مكافأة **{reward}** عملة إلى محفظته."
            elif reward_capped:
                description += (
                    "\n🛡️ وصلت إلى حد مكافآت الألعاب خلال آخر 24 ساعة؛ "
                    "لم تُصرف عملات إضافية."
                )
            color = 0x22C55E
        else:
            color = 0x64748B
    elif status == "cancelled":
        if session.get("result") == "expired_idle":
            description += (
                f"\n\n⏰ انتهت صلاحية اللعبة بعد {GAME_SESSION_MAX_IDLE_HOURS} ساعة من عدم النشاط."
            )
        else:
            description += "\n\n🔒 تم إيقاف المباراة."
        color = 0x64748B

    embed = discord.Embed(
        title=f"PRIME · {session['display_name']}" if session.get("display_name") else _GAME_TITLES.get(game_key, "🎮 PRIME · لعبة"),
        description=description,
        color=color,
    )
    embed.set_footer(
        text=f"PRIME GAME #{session['id']} • المكافأة حسب سياسة السيرفر وحد الـ24 ساعة"
    )
    return embed


async def _game_presentation(session,interaction,**kwargs):
    from prime_games.studio import KEYS,profile,render_profile
    settings=await profile(session["guild_id"],session["game_key"]) if session["game_key"] in KEYS else None
    with render_profile(settings):
        return await _game_presentation_unscoped(session,interaction,**kwargs)


async def _game_presentation_unscoped(
    session: dict,
    interaction: discord.Interaction,
    *,
    reward: int = 0,
    reward_capped: bool = False,
) -> tuple[discord.Embed, discord.File | None]:
    """Render every legacy game as a premium Pillow card."""
    profile=await game_entry(session["guild_id"],"room",session["game_key"])
    session={**session,"display_name":profile["name"]}
    try:
        image = await render_classic_game(
            session,
            interaction.guild,
            avatar_session=getattr(interaction.client, "session", None),
            avatar_timeout=2.0,
        )
        embed = _game_embed(session, reward=reward, reward_capped=reward_capped)
        if session.get("game_key") in {"xo", "connect4", "memory", "dice", "rps", "quiz", "word"} and session.get("status") == "finished" and session.get("winner_id") is not None:
            try:
                import io
                from prime_games.visual_kit import victory_gif
                data = await asyncio.to_thread(victory_gif, image)
                if data:
                    embed.set_image(url="attachment://prime-victory.gif")
                    return embed, discord.File(io.BytesIO(data), filename="prime-victory.gif")
            except Exception:
                logger.debug("Victory animation unavailable; using PNG", exc_info=True)
        if session.get("game_key") in {"xo","connect4","memory","dice","rps","quiz","word"} and session.get("status")=="active":
            from prime_games.eclipse_multiplayer import frame_file
            file=await asyncio.to_thread(frame_file,image,"prime-classic-game.png")
            embed.set_image(url=f"attachment://{file.filename}")
            return embed,file
        embed.set_image(url="attachment://prime-classic-game.png")
        return embed, await asyncio.to_thread(image_to_file, image, "prime-classic-game.png")
    except Exception:
        logger.exception(
            "Could not render %s card for session %s; using embed fallback",
            session.get("game_key"), session.get("id")
        )
        if session.get("game_key") != "xo" or (session.get("state") or {}).get("xo_mode"):
            return _game_embed(session, reward=reward, reward_capped=reward_capped), None

    guild = interaction.guild
    players = list(session.get("players") or [])
    names: list[str] = []
    for index, user_id in enumerate(players[:2]):
        member = guild.get_member(int(user_id)) if guild is not None else None
        names.append(str(member.display_name) if member is not None else f"Player {index + 1}")
    while len(names) < 2:
        names.append(f"Player {len(names) + 1}")

    winner_id = session.get("winner_id")
    winner_name = None
    if winner_id is not None:
        winner_name = names[players.index(int(winner_id))] if int(winner_id) in players else "Winner"
    current_id = session.get("current_player_id")
    current_name = names[players.index(int(current_id))] if current_id in players else "Waiting"

    state = session.get("state") or {}
    try:
        image = await generate_xo_game_card(
            names[0],
            names[1],
            list(state.get("board") or [None] * 9),
            current_name,
            game_id=int(session["id"]),
            winner_name=winner_name,
            is_draw=bool(session.get("status") == "finished" and session.get("result") == "draw"),
            reward=int(reward),
        )
        embed = _game_embed(session, reward=reward, reward_capped=reward_capped)
        embed.set_image(url="attachment://prime-xo.png")
        return embed, discord.File(image, filename="prime-xo.png")
    except Exception:
        logger.exception("Could not render XO card for session %s; using embed fallback", session.get("id"))
        return _game_embed(session, reward=reward, reward_capped=reward_capped), None


class WordAnswerModal(discord.ui.Modal, title="🔐 إدخال شفرة الخزنة"):
    answer = discord.ui.TextInput(
        label="اكتب الكلمة الصحيحة",
        placeholder="أدخل الكلمة هنا — لن تظهر في الشات العام",
        min_length=1,
        max_length=40,
        required=True,
    )

    def __init__(self, session_id: int, version=None):
        super().__init__(timeout=120)
        self.session_id = int(session_id)
        self.version = version

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            outcome = await apply_action(
                self.session_id, interaction.user.id,
                {"answer_text": str(self.answer.value).strip(), **({"expected_version": self.version} if self.version is not None else {})},
            )
        except Exception:
            logger.exception("Word modal submission failed for session %s", self.session_id)
            await interaction.followup.send("تعذر حفظ الإجابة؛ حاول مرة أخرى.", ephemeral=True)
            return
        if not outcome.get("ok"):
            messages = {
                "not_a_player": "أنت لست أحد لاعبي هذه المباراة.",
                "not_your_turn": "انتظر دورك قبل إدخال الشفرة.",
                "invalid_answer": "الإجابة غير صالحة.",
                "game_finished": "انتهت المباراة بالفعل.",
            }
            await interaction.followup.send(messages.get(outcome.get("reason"), "تعذر قبول الإجابة."), ephemeral=True)
            return
        session = outcome.get("session")
        await interaction.followup.send(
            "✅ تم تسجيل إجابتك السرية." if (session or {}).get("state", {}).get("last_answer", {}).get("correct")
            else "تم تسجيل الإجابة السرية.", ephemeral=True
        )
        if not session:
            return
        try:
            channel = interaction.guild.get_channel(int(session["channel_id"])) if interaction.guild else None
            if channel is None:
                channel = await interaction.client.fetch_channel(int(session["channel_id"]))
            message = await channel.fetch_message(int(session["message_id"]))
            embed, image_file = await _game_presentation(
                session, interaction, reward=int(outcome.get("reward") or 0),
                reward_capped=bool(outcome.get("reward_capped")),
            )
            await message.edit(embed=embed, attachments=[image_file] if image_file else [], view=GameBoardView(session))
        except Exception:
            logger.exception("Could not refresh word board after modal submit for session %s", self.session_id)


class GameBoardView(discord.ui.View):
    """Persistent action controls for every registered PRIME mini-game."""

    def __init__(self, session: dict):
        super().__init__(timeout=None)
        self.session_id = int(session["id"])
        self.game_key = str(session.get("game_key") or "xo")
        self.arena_version = session["version"] if (session.get("state") or {}).get("arena_v2") else None
        state = session.get("state") or {}
        terminal = session.get("status") != "active"

        if self.game_key in {"math","sequence","color"}:
            index=state.get("round",0)
            puzzles=state.get("puzzles",[])
            if index<len(puzzles):
                for i,option in enumerate(puzzles[index]["options"]):
                    button=discord.ui.Button(label=str(option),style=discord.ButtonStyle.primary,row=0,disabled=terminal,custom_id=f"primegame:{self.game_key}:{self.session_id}:{session['version']}:{i}")
                    button.callback=self._move({"answer":i,"expected_version":session["version"]})
                    self.add_item(button)
        elif self.game_key == "crystal":
            for index,owner in enumerate(state.get("owners", [])):
                button = discord.ui.Button(
                    label=f"{index+1} · {state['values'][index]}",
                    style=discord.ButtonStyle.secondary if owner is None else discord.ButtonStyle.primary,
                    row=index//4,disabled=terminal or owner is not None,
                    custom_id=f"primegame:crystal:{self.session_id}:{session['version']}:{index}")
                button.callback = self._move({"index":index,"expected_version":session["version"]})
                self.add_item(button)
        elif self.game_key == "xo" and state.get("xo_mode"):
            board = state["board"]
            size = 5 if state["xo_mode"] == "grand" else 3
            blocked = state.get("blocked")
            version = session["version"]
            current = session.get("current_player_id")
            players = session.get("players", [])
            mark = "X" if players and current == players[0] else "O"
            if size == 3:
                for index, value in enumerate(board):
                    button = discord.ui.Button(
                        label=str(value or ("ICE" if index == blocked else index + 1)),
                        row=index // 3,
                        style=discord.ButtonStyle.primary if value == "X" else discord.ButtonStyle.danger if value == "O" else discord.ButtonStyle.secondary,
                        disabled=terminal or value is not None or index == blocked,
                        custom_id=f"primegame:xo:{self.session_id}:{version}:{index}")
                    button.callback = self._move({"index": index, "expected_version": version})
                    self.add_item(button)
            elif not terminal:
                options = [discord.SelectOption(label=f"خانة {i + 1} · {i // size + 1},{i % size + 1}", value=str(i))
                           for i, value in enumerate(board) if value is None and i != blocked]
                if options:
                    placement = discord.ui.Select(placeholder="اختر خانة لوضع رمزك", options=options, row=0,
                        custom_id=f"primegame:xo:{self.session_id}:{version}:place")
                    async def place(interaction):
                        await self._move({"index": int(placement.values[0]), "expected_version": version})(interaction)
                    placement.callback = place
                    self.add_item(placement)
            if not terminal and state.get("studio_rules",{}).get("freeze",True) and blocked is None and mark not in state.get("freeze_used", []):
                options = [discord.SelectOption(label=f"تجميد الخانة {i + 1}", value=str(i))
                           for i, value in enumerate(board) if value is None]
                if len(options) >= 2:
                    freeze = discord.ui.Select(placeholder="قدرة التجميد · مرة واحدة", options=options, row=3,
                        custom_id=f"primegame:xo:{self.session_id}:{version}:freeze")
                    async def freeze_cell(interaction):
                        await self._move({"kind": "freeze", "index": int(freeze.values[0]), "expected_version": version})(interaction)
                    freeze.callback = freeze_cell
                    self.add_item(freeze)
        elif self.game_key == "xo":
            board = state.get("board") or [None] * 9
            for index, value in enumerate(board):
                label = str(value) if value else str(index + 1)
                style = (
                    discord.ButtonStyle.primary if value == "X"
                    else discord.ButtonStyle.danger if value == "O"
                    else discord.ButtonStyle.secondary
                )
                button = discord.ui.Button(
                    label=label,
                    style=style,
                    row=index // 3,
                    disabled=terminal or value is not None,
                    # Preserve the existing IDs so already-published XO games survive deploys.
                    custom_id=f"primegame:xo:{self.session_id}:{index}",
                )
                button.callback = self._move({"index": index})
                self.add_item(button)

        elif self.game_key == "connect4":
            board = list(state.get("board") or [None] * 42)
            for column in range(7):
                button = discord.ui.Button(
                    label=f"⬇️ العمود {column + 1}",
                    style=discord.ButtonStyle.primary,
                    row=0 if column < 5 else 1,
                    disabled=terminal or all(board[row * 7 + column] is not None for row in range(6)),
                    custom_id=f"primegame:connect4:{self.session_id}:{column}",
                )
                button.callback = self._move({"column": column})
                self.add_item(button)

        elif self.game_key == "rps":
            for choice, label in _RPS_LABELS.items():
                if not state.get("arena_v2") and choice in {"lizard", "spock"}:
                    continue
                button = discord.ui.Button(label=label, style=discord.ButtonStyle.primary,
                    disabled=terminal or str(session.get("current_player_id")) in (state.get("choices") or {}),
                    custom_id=f"primegame:rps:{self.session_id}:{choice}")
                button.callback = self._move({"choice": choice})
                self.add_item(button)
            used = state.get("abilities_used") or {}
            actor = str(session.get("current_player_id"))
            for ability, label, style in (
                ("double", "⚔️ ضربة مزدوجة", discord.ButtonStyle.danger),
                ("shield", "🛡️ درع", discord.ButtonStyle.primary),
            ):
                button = discord.ui.Button(label=label, style=style,
                    disabled=terminal or state.get("studio_rules",{}).get(ability) is False or ability in used.get(actor, []) or actor in (state.get("choices") or {}),
                    row=1, custom_id=f"primegame:rps:{self.session_id}:{ability}")
                button.callback = self._move({"ability": ability})
                self.add_item(button)

        elif self.game_key == "memory":
            cards = list(state.get("cards") or [])
            matched = {int(value) for value in state.get("matched") or []}
            revealed = {int(value) for value in state.get("revealed") or []}
            pending = state.get("pending_index")
            for index, symbol in enumerate(cards):
                is_face_up = index in matched or index in revealed
                button = discord.ui.Button(
                    label=symbol if is_face_up else "❔",
                    style=(
                        discord.ButtonStyle.success if index in matched
                        else discord.ButtonStyle.primary if is_face_up
                        else discord.ButtonStyle.secondary
                    ),
                    row=index // 4,
                    disabled=terminal or index in matched or index == pending,
                    custom_id=f"primegame:memory:{self.session_id}:{index}",
                )
                button.callback = self._move({"index": index})
                self.add_item(button)
            trap_button = discord.ui.Button(
                label="🃏 بطاقة الفخ / الخلط",
                style=discord.ButtonStyle.danger,
                row=4,
                disabled=terminal or state.get("studio_rules",{}).get("trap") is False or bool((state.get("trap_used") or {}).get(str(session.get("current_player_id")), False)) or state.get("pending_index") is not None,
                custom_id=f"primegame:memory:{self.session_id}:trap",
            )
            trap_button.callback = self._move({"trap": True})
            self.add_item(trap_button)

        elif self.game_key == "dice":
            for action, label, style in (
                ({"roll": "roll"}, "🎲 ارم النرد", discord.ButtonStyle.primary),
                ({"reroll": True}, "🔄 إعادة الرمي", discord.ButtonStyle.secondary),
                ({"lock": True}, "🔒 تثبيت الرمية", discord.ButtonStyle.success),
                ({"ability": "double"}, "⚔️ ضربة مزدوجة", discord.ButtonStyle.danger),
                ({"ability": "shield"}, "🛡️ درع", discord.ButtonStyle.primary),
            ):
                ability = action.get("ability") or ("reroll" if action.get("reroll") else "")
                used = state.get("abilities_used") or {}
                actor = str(session.get("current_player_id"))
                rolls = state.get("round_rolls") or {}
                disabled = terminal or state.get("studio_rules",{}).get(ability) is False
                if action.get("roll") and actor in rolls: disabled = True
                if action.get("reroll") and (actor not in rolls or "reroll" in used.get(actor, [])): disabled = True
                if action.get("lock") and (actor not in rolls or actor in set(state.get("committed") or [])): disabled = True
                if ability in {"double", "shield"} and ability in used.get(actor, []): disabled = True
                button = discord.ui.Button(label=label, style=style, disabled=disabled,
                    custom_id=f"primegame:dice:{self.session_id}:{ability or ('lock' if action.get('lock') else 'roll' if action.get('roll') else 'reroll')}")
                button.callback = self._move(action)
                self.add_item(button)

        elif self.game_key == "word":
            puzzles = list(state.get("puzzles") or [])
            round_index = int(state.get("round_index") or 0)
            if puzzles:
                answer_button = discord.ui.Button(
                    label="🔐 إدخال الشفرة",
                    style=discord.ButtonStyle.primary,
                    row=0, disabled=terminal,
                    custom_id=f"primegame:word:{self.session_id}:modal",
                )
                async def open_word_modal(interaction: discord.Interaction) -> None:
                    await interaction.response.send_modal(WordAnswerModal(self.session_id, self.arena_version))
                answer_button.callback = open_word_modal
                self.add_item(answer_button)
                hint_button = discord.ui.Button(
                    label="💡 كشف حرف",
                    style=discord.ButtonStyle.secondary,
                    row=0, disabled=terminal or state.get("studio_rules",{}).get("hint") is False or str(round_index) in (state.get("hints") or {}),
                    custom_id=f"primegame:word:{self.session_id}:hint",
                )
                hint_button.callback = self._move({"hint": True})
                self.add_item(hint_button)

        elif self.game_key == "quiz":
            questions = list(state.get("questions") or [])
            question_index = int(state.get("question_index") or 0)
            if questions:
                question = questions[min(question_index, len(questions) - 1)]
                for index, option in enumerate(question.get("options") or []):
                    button = discord.ui.Button(
                        label=f"{index + 1}. {str(option)[:70]}",
                        style=discord.ButtonStyle.secondary,
                        row=index // 2,
                        disabled=terminal or index in state.get("removed_options", {}).get(str(question_index), []),
                        custom_id=f"primegame:quiz:{self.session_id}:{index}",
                    )
                    button.callback = self._move({"answer": index})
                    self.add_item(button)

        if state.get("arena_v2"):
            power_labels = {"connect4": ("flip", "قلب الجاذبية"), "memory": ("boost", "مضاعفة الزوج"),
                            "dice": ("heal", "استعادة قلب"), "rps": ("heal", "استعادة قلب"),
                            "quiz": ("fifty", "حذف إجابتين"), "word": ("reveal", "كشف حرفين")}
            power, label = power_labels[self.game_key]
            actor = str(session.get("current_player_id"))
            disabled = terminal or state.get("studio_rules",{}).get(power) is False or power in state.get("arena_used", {}).get(actor, [])
            if power == "heal":
                disabled = disabled or state["hp"].get(actor, state.get("max_hp",4))>=state.get("max_hp",4)
            if power == "boost":
                disabled = disabled or state.get("pending_index") is not None
            if power == "reveal":
                disabled = disabled or str(state["round_index"]) in state.get("hints", {})
            button = discord.ui.Button(label=label, style=discord.ButtonStyle.success,
                row=4, disabled=disabled, custom_id=f"primegame:{self.game_key}:{self.session_id}:arena:{power}")
            button.callback = self._move({"arena_power": power})
            self.add_item(button)
            # Capture a version for newly published v2 controls, without changing old game IDs.
            for item in self.children:
                if isinstance(item, discord.ui.Button) and item.custom_id:
                    item.custom_id += f":v{session['version']}"

    def _move(self, action: dict):
        if self.arena_version is not None:
            action = {**action, "expected_version": self.arena_version}
        async def callback(interaction: discord.Interaction) -> None:
            await interaction.response.defer()
            try:
                outcome = await apply_action(
                    self.session_id,
                    interaction.user.id,
                    action,
                )
            except Exception:
                logger.exception(
                    "Could not apply %s action for session %s",
                    self.game_key,
                    self.session_id,
                )
                await interaction.followup.send(
                    "واجهت مشكلة أثناء حفظ الحركة. لم أستطع تأكيدها؛ حدّث اللوحة وحاول مجددًا.",
                    ephemeral=True,
                )
                return
            if not outcome.get("ok"):
                if outcome.get("reason") == "game_expired" and interaction.message is not None:
                    try:
                        expired_state = await get_session(self.session_id)
                        if expired_state is not None:
                            await interaction.message.edit(
                                embed=_game_embed(expired_state),
                                attachments=[],
                                view=GameBoardView(expired_state),
                            )
                    except Exception:
                        logger.exception(
                            "Could not update expired %s game board for session %s",
                            self.game_key,
                            self.session_id,
                        )
                messages = {
                    "session_not_found": "لم أعد أجد هذه المباراة.",
                    "game_finished": "انتهت المباراة بالفعل.",
                    "game_expired": f"انتهت صلاحية اللعبة بعد {GAME_SESSION_MAX_IDLE_HOURS} ساعة من عدم النشاط. ابدأ مباراة جديدة.",
                    "not_a_player": "أنت لست أحد لاعبي هذه المباراة.",
                    "not_your_turn": "انتظر دور اللاعب الآخر.",
                    "stale_game_state": "اللوحة تغيّرت، اختر من اللوحة المحدّثة.",
                    "square_taken": "هذا المربع محجوز؛ اختر مربعًا آخر.",
                    "square_frozen": "هذه الخانة مجمدة مؤقتًا.",
                    "freeze_active": "انتظر زوال التجميد الحالي.",
                    "no_freeze_targets": "لا توجد خانات كافية للتجميد.",
                    "invalid_square": "المربع المحدد غير صالح.",
                    "invalid_game_state": "تعذر التحقق من حالة المباراة.",
                    "invalid_column": "اختر عمودًا صالحًا.",
                    "column_full": "هذا العمود ممتلئ؛ اختر عمودًا آخر.",
                    "invalid_choice": "اختر حجرًا أو ورقة أو مقصًا من الأزرار.",
                    "already_chose": "تم تسجيل اختيارك بالفعل.",
                    "invalid_answer": "الإجابة المحددة غير صالحة.",
                    "invalid_card": "اختر بطاقة من اللوحة.",
                    "card_matched": "هذا الزوج مكتمل بالفعل؛ اختر بطاقة أخرى.",
                    "same_card": "اختر بطاقة ثانية مختلفة.",
                    "invalid_roll": "اضغط زر رمي النرد.",
                    "already_rolled": "سُجلت رميتك بالفعل في هذه الجولة.",
                    "ability_used": "استخدمت هذه القدرة مسبقًا في المواجهة.",
                    "ability_disabled": "هذه القدرة معطلة في قواعد المباراة.",
                    "ability_unavailable": "لا يمكن استعمال القدرة في هذه المرحلة.",
                    "ability_after_choice": "لا يمكن استخدام القدرة بعد تثبيت اختيارك.",
                    "ability_after_lock": "لا يمكن استخدام القدرة بعد تثبيت الرمية.",
                    "trap_used": "استخدمت بطاقة الفخ بالفعل.",
                    "trap_pending_pair": "أكمل محاولة كشف الزوج قبل استخدام الفخ.",
                    "no_trap_targets": "لا توجد بطاقتان مغلقتان لتبديلهما.",
                    "hint_used": "استخدمت التلميح في هذه الجولة بالفعل.",
                    "roll_first": "ارم النرد أولًا قبل تثبيت الرمية أو إعادتها.",
                }
                await interaction.followup.send(
                    messages.get(outcome.get("reason"), "تعذر تسجيل الحركة؛ حاول تحديث اللوحة."),
                    ephemeral=True,
                )
                return

            session = outcome.get("session")
            if not session:
                await interaction.followup.send(
                    "تم حفظ الحركة لكن تعذر تحميل اللوحة.", ephemeral=True
                )
                return
            reward = int(outcome.get("reward") or 0)
            reward_capped = bool(outcome.get("reward_capped"))
            embed, image_file = await _game_presentation(
                session,
                interaction,
                reward=reward,
                reward_capped=reward_capped,
            )
            view = GameBoardView(session)
            try:
                await interaction.edit_original_response(
                    embed=embed,
                    attachments=[image_file] if image_file is not None else [],
                    view=view,
                )
            except discord.HTTPException:
                # The move is already durable. Try editing the message with the
                # bot token and a text-only embed instead of leaving a stale board.
                logger.exception(
                    "Interaction response edit failed for %s session %s; trying message edit",
                    self.game_key,
                    self.session_id,
                )
                try:
                    if interaction.message is None:
                        raise RuntimeError("component interaction has no source message")
                    await interaction.message.edit(
                        embed=_game_embed(
                            session,
                            reward=reward,
                            reward_capped=reward_capped,
                        ),
                        attachments=[],
                        view=view,
                    )
                except (discord.HTTPException, RuntimeError):
                    logger.exception(
                        "Could not synchronize Discord board after saved %s move in session %s",
                        self.game_key,
                        self.session_id,
                    )
                    await interaction.followup.send(
                        "✅ حُفظت الحركة، لكن تعذّر تحديث اللوحة تلقائيًا. "
                        "حاول إعادة فتح الرسالة أو تواصل مع مشرف السيرفر.",
                        ephemeral=True,
                    )

        return callback


_GAME_CATEGORIES = {
    "all": {
        "label": "🎮 جميع الألعاب",
        "description": "كل الألعاب التفاعلية المتاحة ضمن أوامر /game.",
        "keys": {"xo", "connect4", "rps", "quiz", "memory", "dice", "word"},
    },
    "strategy": {
        "label": "⚔️ المواجهات التكتيكية",
        "description": "ألعاب المواجهة التي تعتمد على الحركة والتخطيط.",
        "keys": {"xo", "connect4", "rps", "dice"},
    },
    "mind": {
        "label": "🧠 ألعاب الذكاء والتركيز",
        "description": "اختبر الذاكرة والمفردات والمعلومات العامة.",
        "keys": {"memory", "word", "quiz"},
    },
}


def _game_catalog_embed(category: str = "all") -> discord.Embed:
    selected = _GAME_CATEGORIES.get(category, _GAME_CATEGORIES["all"])
    embed = discord.Embed(
        title="🎮 PRIME • مركز الألعاب",
        description=(
            "اختر تصنيفًا من القائمة أسفل البطاقة لاستعراض الألعاب وأوامر تشغيلها.\n"
            "تحتاج ألعاب المواجهة إلى اختيار خصم من نفس السيرفر.\n\n"
            f"**{selected['label']}**\n{selected['description']}"
        ),
        color=0x7C3AED,
    )
    for item in registry.all():
        if item.key not in selected["keys"]:
            continue
        command, description = _GAME_COMMANDS.get(
            item.key, (f"/game {item.key}", "لعبة تفاعلية")
        )
        embed.add_field(
            name=f"{item.name}  •  🪙 {item.reward_coins} عملة",
            value=f"{description}\n**طريقة البدء:** `{command}`",
            inline=False,
        )
    embed.set_footer(text="PRIME GAMES • تتجدد القائمة حسب التصنيف المختار")
    embed.set_image(url="attachment://prime-game-list.png")
    return embed


def _game_catalog_banner() -> discord.File:
    """Build a compact, branded game-list banner with Pillow (no external assets)."""
    width, height = 1100, 300
    image = Image.new("RGB", (width, height), "#100b22")
    pixels = image.load()
    for x in range(width):
        blend = x / max(1, width - 1)
        left, right = (24, 10, 48), (72, 12, 125)
        color = tuple(int(left[i] * (1 - blend) + right[i] * blend) for i in range(3))
        for y in range(height):
            glow = max(0.0, 1.0 - abs(y - height * 0.48) / (height * 0.9)) * 0.12
            pixels[x, y] = tuple(min(255, int(channel + 255 * glow)) for channel in color)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 22, width - 24, height - 22), radius=28,
                           outline="#a855f7", width=3)
    draw.rounded_rectangle((48, 48, 270, height - 48), radius=22,
                           fill="#210d3b", outline="#7c3aed", width=2)
    # Geometric controller mark: robust across hosts without relying on emoji fonts.
    draw.rounded_rectangle((94, 105, 225, 190), radius=24,
                           fill="#7c3aed", outline="#e9d5ff", width=4)
    draw.rounded_rectangle((116, 125, 151, 135), radius=4, fill="#ffffff")
    draw.rounded_rectangle((129, 113, 139, 148), radius=4, fill="#ffffff")
    draw.ellipse((177, 125, 191, 139), fill="#ffffff")
    draw.ellipse((197, 145, 211, 159), fill="#f0abfc")
    try:
        title_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 68)
        subtitle_font = ImageFont.truetype("DejaVuSans.ttf", 24)
        small_font = ImageFont.truetype("DejaVuSans-Bold.ttf", 18)
    except OSError:
        title_font = ImageFont.load_default()
        subtitle_font = ImageFont.load_default()
        small_font = ImageFont.load_default()
    draw.text((310, 76), "PRIME GAME CENTER", font=title_font, fill="#ffffff",
              stroke_width=1, stroke_fill="#c084fc")
    draw.text((316, 165), "CHOOSE YOUR GAME • CHALLENGE YOUR FRIENDS",
              font=subtitle_font, fill="#e9d5ff")
    draw.rounded_rectangle((316, 218, 640, 260), radius=18, fill="#6d28d9")
    draw.text((338, 228), "VISUAL GAME CATALOG", font=small_font, fill="#ffffff")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    return discord.File(buffer, filename="prime-game-list.png")


class GameCatalogSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="جميع الألعاب", value="all", emoji="🎮",
                                 description="عرض كل ألعاب /game"),
            discord.SelectOption(label="المواجهات التكتيكية", value="strategy", emoji="⚔️",
                                 description="XO والنرد وحجر ورقة مقص والتوصيل"),
            discord.SelectOption(label="الذكاء والتركيز", value="mind", emoji="🧠",
                                 description="الذاكرة وفك الكلمة وتحدي المعلومات"),
        ]
        super().__init__(
            placeholder="اختر تصنيف الألعاب...",
            min_values=1, max_values=1, options=options,
            custom_id="prime:game_catalog:category",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=_game_catalog_embed(self.values[0]),
            view=self.view,
        )


class GameCatalogView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)
        self.add_item(GameCatalogSelect())


class Games(commands.Cog):
    game = app_commands.Group(name="game", description="ألعاب PRIME التفاعلية")

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.party=PartyRuntime()
        self._shortcut_active=set()

    async def _send_arcade_portal(self, interaction: discord.Interaction) -> None:
        """Open the new visual arcade hub without removing legacy /game commands."""
        if interaction.guild is None:
            await interaction.response.send_message(
                "مركز الألعاب متاح داخل السيرفرات فقط.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            profiles={r["key"]:r for r in await catalog(interaction.guild_id) if r["family"]=="room"}
            view=ArcadePortalView(self._start_duel,profiles=profiles,on_room=self._open_room,on_stats=self._show_stats,on_rank=self._show_rank,on_practice=open_practice,on_quick_join=self._quick_join,on_private=self._open_private_room,on_shop=open_shop,on_world=open_world,on_legacy=self._open_party)
            banner=await asyncio.to_thread(render_arcade_banner)
            await interaction.followup.send(
                embed=build_portal_embed(game_key=view.selected_game,reward_coins=await get_reward(interaction.guild.id,view.selected_game),profiles=profiles),
                file=banner,
                view=view,
                ephemeral=True,
            )
        except Exception:
            logger.exception("Failed to render PRIME ARCADE portal for guild %s", interaction.guild_id)
            await interaction.followup.send(
                "تعذر فتح مركز الألعاب الآن. حاول مرة أخرى بعد قليل.",
                ephemeral=True,
            )

    @app_commands.command(name="arcade", description="منصة ألعاب برايم")
    @app_commands.guild_only()
    async def arcade(self, interaction: discord.Interaction) -> None:
        await self._send_arcade_portal(interaction)

    async def cog_load(self) -> None:
        await ensure_game_schema()
        await ensure_lobby_schema()
        for lobby in await list_lobbies(include_started=True):
            self.bot.add_view(ArcadeLobbyView(lobby["id"], self._publish_room_match), message_id=lobby["message_id"])

        # Expire abandoned games after 72 hours, but keep handlers registered for
        # old buttons even when a message cannot be edited or its channel is gone.
        expired_sessions = await expire_stale_sessions()
        for session in expired_sessions:
            expired_state = {**session, "status": "cancelled"}
            message_id = int(session.get("message_id") or 0)
            if message_id <= 0:
                continue
            self.bot.add_view(GameBoardView(expired_state), message_id=message_id)
            try:
                channel = self.bot.get_channel(int(session["channel_id"]))
                if channel is None:
                    channel = await self.bot.fetch_channel(int(session["channel_id"]))
                message = await channel.fetch_message(message_id)
                await message.edit(
                    embed=_game_embed(expired_state),
                    attachments=[],
                    view=GameBoardView(expired_state),
                )
            except (discord.HTTPException, AttributeError):
                logger.warning(
                    "Expired game session %s could not be visually closed; "
                    "its persistent handler remains registered",
                    session.get("id"),
                    exc_info=True,
                )

        for session in await list_active_sessions(limit=None):
            self.bot.add_view(
                GameBoardView(session),
                message_id=int(session["message_id"]),
            )

        if not self.auto_publish_matches.is_running():
            self.auto_publish_matches.start()

    def cog_unload(self):
        self.auto_publish_matches.cancel()
        self.party.cancel_all()

    @tasks.loop(seconds=60)
    async def auto_publish_matches(self):
        try:
            pending=await pending_auto_matches()
        except Exception:
            logger.exception("Arcade tournament auto-publication query failed")
            return
        for match in pending:
            guild=self.bot.get_guild(match["guild_id"])
            if guild is None or getattr(guild,"unavailable",False):
                continue
            try:
                await self.launch_bracket_match(guild,match["id"],match["game_key"],automatic=True)
            except ValueError:
                continue
            except Exception:
                logger.exception("Auto-publication failed for bracket match %s; staff may retry",match["id"])

    @auto_publish_matches.before_loop
    async def before_auto_publish_matches(self):
        await self.bot.wait_until_ready()

    async def _show_stats(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return await interaction.response.send_message("الإحصائيات متاحة داخل السيرفر.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        stats=await player_stats(interaction.guild.id,interaction.user.id)
        cosmetic=await equipped_cosmetic(interaction.guild.id,interaction.user.id)
        embed=discord.Embed(title="PRIME ARCADE | ملف اللاعب",color=cosmetic["color"] if cosmetic else 0x7459EF)
        if cosmetic:
            embed.description=f"**{cosmetic['name']}**"
        embed.set_author(name=interaction.user.display_name,icon_url=interaction.user.display_avatar.url)
        for key,label in (("matches","المباريات"),("wins","الانتصارات"),("losses","الخسائر"),("draws","التعادل"),("coins","مكافآت اللعب")):
            embed.add_field(name=label,value=str(stats[key]))
        from prime_games.ranked import player_rank
        rank=await player_rank(interaction.guild_id,interaction.user.id)
        embed.add_field(name="Ranked · "+rank["season"],value=f"{rank['tier']} · {rank['rating']} RP · {rank['matches']} مباراة",inline=False)
        if rank["season_title"]:embed.add_field(name="لقب موسم سابق",value=rank["season_title"],inline=False)
        daily=stats["daily"]
        lines=[]
        for key,label,metric in (("match","إكمال المباريات","matches"),("win","تحقيق الانتصارات","wins")):
            target=daily[key+"_target"]
            status="تم الاستلام" if key in daily["claimed"] else f"{daily[key+'_reward']} عملة" if daily[key+"_reward"] else "دون مكافأة"
            lines.append(f"{label}: {min(daily[metric],target)}/{target} · {status}")
        embed.add_field(name="تحديات اليوم (UTC)",value="\n".join(lines)+"\nاستلم المكافآت عبر /game claim_mission",inline=False)
        embed.add_field(name="الإنجازات",value=" · ".join(stats["achievements"]) or "لم تحصل على إنجاز بعد",inline=False)
        embed.set_footer(text="تحديات المحرك المحفوظ • المكافآت ضمن حد 250 عملة كل 24 ساعة")
        await interaction.followup.send(embed=embed,ephemeral=True)

    async def _show_rank(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return await interaction.response.send_message("التصنيف متاح داخل السيرفر.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        rows=await leaderboard(interaction.guild.id)
        description="\n".join(f"**#{i+1}** <@{row['user_id']}> — {row['wins']} انتصار" for i,row in enumerate(rows))
        embed=discord.Embed(title="PRIME ARCADE | تصنيف السيرفر",description=description or "لا توجد مباريات مكتملة حتى الآن.",color=0xF1BE55)
        await interaction.followup.send(embed=embed,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())

    async def _quick_join(self,interaction:discord.Interaction,game_key:str) -> None:
        if interaction.guild is None or interaction.channel is None:
            return await interaction.response.send_message("البحث متاح داخل السيرفر فقط.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        room=None
        try:
            room=await quick_join(interaction.guild.id,interaction.channel.id,interaction.user.id,game_key)
            if room is None:
                return await interaction.followup.send("لا توجد غرفة شاغرة. أنشئ غرفة عامة.",ephemeral=True)
            async with room_lock(room["id"]):
                current=await get_lobby(room["id"])
                message=await interaction.channel.fetch_message(room["message_id"])
                if current["status"]=="waiting":
                    view=ArcadeLobbyView(current["id"],self._publish_room_match)
                    try:
                        image=await room_file(current,interaction.guild)
                    except Exception:
                        logger.exception("Quick-join room art failed")
                        image=None
                    await message.edit(embed=lobby_embed(current,with_image=image is not None),attachments=[image] if image else [],view=view,allowed_mentions=discord.AllowedMentions.none())
                    self.bot.add_view(view,message_id=message.id)
                elif current["status"]!="started":
                    return await interaction.followup.send("أغلقت الغرفة أثناء البحث. حاول مجدداً.",ephemeral=True)
            await interaction.followup.send(f"غرفتك: {message.jump_url}",ephemeral=True)
        except ValueError:
            await interaction.followup.send("البحث غير متاح لهذه اللعبة.",ephemeral=True)
        except discord.NotFound:
            if room:
                await close_lobby_as_manager(room["id"],interaction.guild.id)
            await interaction.followup.send("حذفت رسالة الغرفة. ابحث مرة أخرى.",ephemeral=True)
        except Exception:
            logger.exception("Arcade quick join failed")
            await interaction.followup.send("تعذر عرض الغرفة؛ تحقق من لوحة القناة.",ephemeral=True)

    async def _open_private_room(self,interaction:discord.Interaction,game_key:str) -> None:
        await self._open_room(interaction,game_key,private=True)

    async def _open_room(self, interaction: discord.Interaction, game_key: str, *, private=False) -> None:
        interaction=LaunchContext.from_origin(interaction)
        if interaction.guild is None or interaction.channel is None:
            return await interaction.notify("الغرف متاحة داخل السيرفر فقط.")
        await interaction.ack()
        if private and interaction.interaction is None:
            return await interaction.notify("الغرف الخاصة متاحة من القائمة التفاعلية فقط.")
        lobby = None
        message = None
        try:
            game = registry.get(game_key)
            code=invite_code() if private else None
            lobby = await create_lobby(interaction.guild.id, interaction.channel.id, interaction.user.id, game.key, game.max_players,code=code)
            lobby["display_name"]=(await game_entry(interaction.guild.id,"room",game.key))["name"]
            try:
                artwork = await room_file(lobby, interaction.guild)
            except Exception:
                logger.exception("Room artwork unavailable")
                artwork = None
            view = ArcadeLobbyView(lobby["id"], self._publish_room_match)
            kwargs = {"embed": lobby_embed(lobby, with_image=artwork is not None), "view": view,
                      "allowed_mentions": discord.AllowedMentions.none()}
            if artwork:
                kwargs["file"] = artwork
            message = await interaction.channel.send(**kwargs)
            if not await bind_lobby_message(lobby["id"], interaction.guild.id, message.id):
                raise RuntimeError("room message binding failed")
            self.bot.add_view(view, message_id=message.id)
            info=f"تم إنشاء غرفة {lobby['display_name']} بنجاح. {message.jump_url}"
            if code:
                info+=f"\nرمز الدعوة: `{code}`\nأرسله فقط لمن تريد دعوته. اللوحة مرئية لأعضاء القناة، لكن الانضمام مقفل بالرمز."
            await interaction.notify(info)
        except Exception:
            logger.exception("Room publication failed")
            if lobby:
                await close_lobby_as_manager(lobby["id"], interaction.guild.id)
            if message:
                try:
                    await message.edit(view=None)
                except discord.HTTPException:
                    pass
            await interaction.notify("تعذر نشر الغرفة.")

    async def _publish_room_match(self, interaction: discord.Interaction, session: dict) -> None:
        embed, artwork = await _game_presentation(session, interaction)
        view = GameBoardView(session)
        await interaction.message.edit(embed=embed, attachments=[artwork] if artwork else [], view=view)
        self.bot.add_view(view, message_id=interaction.message.id)

    async def _start_duel(
        self,
        interaction: discord.Interaction,
        opponent: discord.Member,
        game_key: str,
        xo_mode: str | None = None,
        *, ranked: bool = False,
    ) -> None:
        if interaction.guild is None or interaction.channel is None:
            return await interaction.response.send_message(
                "هذه اللعبة متاحة داخل السيرفرات فقط.", ephemeral=True
            )
        if opponent.id == interaction.user.id:
            return await interaction.response.send_message(
                "اختر عضوًا آخر لتلعب معه.", ephemeral=True
            )
        if opponent.bot:
            return await interaction.response.send_message(
                "اللعب ضد البوت غير متاح في هذه النسخة.", ephemeral=True
            )

        if not interaction.response.is_done():
            await interaction.response.defer(ephemeral=True, thinking=True)
        session = None
        message = None
        game_name = registry.get(game_key).name
        try:
            session = await create_session(
                guild_id=interaction.guild.id,
                channel_id=interaction.channel.id,
                game_key=game_key,
                players=[interaction.user.id, opponent.id],
                xo_mode=xo_mode,
                modern_classics=True,
                ranked=ranked,
            )
            embed, image_file = await _game_presentation(session, interaction)
            send_options = {
                "content": (
                    f"⚔️ {interaction.user.mention} تحدّى {opponent.mention} "
                    f"في **{game_name}**!"
                ),
                "embed": embed,
                "view": GameBoardView(session),
                "allowed_mentions": discord.AllowedMentions(
                    users=[interaction.user, opponent]
                ),
            }
            if image_file is not None:
                send_options["file"] = image_file
            message = await interaction.channel.send(**send_options)
            if not await attach_message(int(session["id"]), int(message.id)):
                await message.edit(view=None)
                await cancel_session(int(session["id"]), guild_id=interaction.guild.id)
                raise RuntimeError("game message could not be attached to its session")
            restored = {**session, "message_id": int(message.id)}
            self.bot.add_view(GameBoardView(restored), message_id=int(message.id))
        except (discord.Forbidden, discord.HTTPException, RuntimeError, ValueError):
            logger.exception(
                "Could not create %s session in guild %s", game_key, interaction.guild.id
            )
            if session is not None:
                await cancel_session(int(session["id"]), guild_id=interaction.guild.id)
            if message is not None:
                try:
                    await message.edit(view=None)
                except (discord.Forbidden, discord.HTTPException):
                    pass
            await interaction.followup.send(
                "تعذر نشر المباراة الآن. لم تُسجل مباراة قابلة للعب؛ حاول مرة أخرى.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            f"✅ نُشرت مباراة **{game_name}** رقم {session['id']} في القناة.",
            ephemeral=True,
        )

    @game.command(name="xo", description="لعبة XO")
    @app_commands.guild_only()
    @app_commands.choices(mode=[
        app_commands.Choice(name="Neon Battle 3×3", value="tactical"),
        app_commands.Choice(name="Grand Arena 5×5", value="grand"),
        app_commands.Choice(name="Infinite Classic 3×3", value="classic"),
        app_commands.Choice(name="Server default", value="server"),
    ])
    async def xo(self, interaction: discord.Interaction, opponent: discord.Member, mode: str = "server") -> None:
        await self._start_duel(interaction, opponent, "xo", None if mode == "classic" else mode)

    @game.command(name="connect4", description="أربعة على التوالي")
    @app_commands.guild_only()
    async def connect4(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "connect4")

    @game.command(name="rps", description="حجر ورقة مقص")
    @app_commands.guild_only()
    async def rps(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "rps")

    @game.command(name="quiz", description="أسئلة عامة")
    @app_commands.guild_only()
    async def quiz(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "quiz")

    @game.command(name="memory", description="لعبة الذاكرة")
    @app_commands.guild_only()
    async def memory(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "memory")

    @game.command(name="dice", description="مبارزة النرد")
    @app_commands.guild_only()
    async def dice(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "dice")

    @game.command(name="word", description="فك الكلمة")
    @app_commands.guild_only()
    async def word(self, interaction: discord.Interaction, opponent: discord.Member) -> None:
        await self._start_duel(interaction, opponent, "word")

    async def launch_bracket_match(self,guild,bracket_match_id,game_key,*,automatic=False):
        session_id=await create_bracket_session(guild.id,bracket_match_id,game_key,automatic=automatic)
        session=await get_session(session_id)
        message=None
        try:
            channel=guild.get_channel_or_thread(session["channel_id"])
            if channel is None:
                channel=await guild.fetch_channel(session["channel_id"])
            if not hasattr(channel,"send"):
                raise ValueError("invalid_channel")
            presentation=SimpleNamespace(guild=guild,client=self.bot)
            embed,art=await _game_presentation(session,presentation)
            embed.description=(embed.description or "")+"\n\nبطولة PRIME · الفائز يتأهل تلقائياً. التعادل يتطلب إعادة المباراة."
            view=GameBoardView(session)
            kwargs={"embed":embed,"view":view,"allowed_mentions":discord.AllowedMentions.none()}
            if art:
                kwargs["file"]=art
            message=await channel.send(**kwargs)
            if not await attach_message(session_id,message.id):
                raise RuntimeError("bracket_message_binding_failed")
            self.bot.add_view(view,message_id=message.id)
            return {"session_id":session_id,"message_url":message.jump_url}
        except Exception:
            await cancel_session(session_id,guild_id=guild.id)
            if message:
                try:
                    await message.edit(view=None)
                except discord.HTTPException:
                    pass
            raise

    @game.command(name="tournament_match",description="نشر مباراة بطولة وتأهيل الفائز")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_events=True)
    async def tournament_match(self,interaction:discord.Interaction,match_id:str,game_key:str="xo") -> None:
        if not match_id.isdigit() or len(match_id)>18:
            return await interaction.response.send_message("معرف مباراة البطولة غير صالح.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        try:
            result=await self.launch_bracket_match(interaction.guild,int(match_id),game_key)
            await interaction.followup.send(f"تم نشر مباراة البطولة: {result['message_url']}",ephemeral=True)
        except ValueError:
            await interaction.followup.send("المباراة غير متاحة، أو بدأت مسبقاً، أو اللعبة معطلة.",ephemeral=True)
        except Exception:
            logger.exception("Tournament game launch failed")
            await interaction.followup.send("تعذر نشر مباراة البطولة.",ephemeral=True)

    @game.command(name="replay",description="إعادة المباراة")
    @app_commands.guild_only()
    async def replay(self,interaction:discord.Interaction,session_id:str) -> None:
        if not session_id.isdigit() or len(session_id)>18:
            return await interaction.response.send_message("معرف غير صالح.",ephemeral=True)
        session=await get_session(int(session_id))
        if not session or session["guild_id"]!=interaction.guild_id or interaction.user.id not in session["players"] or session["status"]!="finished":
            return await interaction.response.send_message("لا توجد مباراة مكتملة تخصك بهذا الرقم.",ephemeral=True)
        await self._open_room(interaction,session["game_key"])

    @game.command(name="claim_mission",description="استلام المكافأة اليومية")
    @app_commands.guild_only()
    @app_commands.choices(mission=[app_commands.Choice(name="إكمال المباريات",value="match"),app_commands.Choice(name="تحقيق الانتصارات",value="win")])
    async def claim_daily_mission(self,interaction:discord.Interaction,mission:str) -> None:
        await interaction.response.defer(ephemeral=True,thinking=True)
        try:
            amount=await claim_mission(interaction.guild_id,interaction.user.id,mission)
            await interaction.followup.send(f"تم إيداع {amount} عملة في محفظتك.",ephemeral=True)
        except ValueError as error:
            messages={"already_claimed":"استلمت هذه المكافأة اليوم.","mission_disabled":"لا توجد مكافأة مفعلة لهذا التحدي.","mission_incomplete":"أكمل التحدي أولاً.","daily_cap":"وصلت إلى حد مكافآت اللعب خلال 24 ساعة."}
            await interaction.followup.send(messages.get(str(error),"تعذر استلام المكافأة."),ephemeral=True)

    async def _open_party(self,interaction):
        await open_party_menu(interaction,self.party)

    async def handle_shortcut(self,message):
        if message.guild is None or message.author.bot or message.webhook_id is not None or not message.content.strip().startswith("."):
            return False
        try:
            target=await resolve_guild_shortcut(message.guild.id,message.content)
        except Exception:
            logger.exception('Could not resolve arcade shortcut')
            return False
        if target is None:return False
        return await self.launch_selected(message, *target)

    async def launch_selected(self, message, group, key, *, capacity=None):
        if capacity is not None and (group,key)!=("live","mafia"):
            raise ValueError("unsupported_capacity")
        context=LaunchContext(message=message)
        # The shortcut is an alternate entry point, not a policy bypass.
        policy_names=([key] if group=="live" else
                      ["game party","game geo"] if group=="party" and key=="geo" else
                      ["game party",f"game {key}"] if group=="party" else
                      ["arcade","game list",f"game {key}"] if group=="room" else
                      ["game party_stop"] if key=="stop" else ["arcade","game list"])
        lock_key=(context.guild_id,context.channel_id)
        if key!="stop" and lock_key in self._shortcut_active:
            await context.notify("لعبة قيد التشغيل، حاول بعد قليل.")
            return True
        if key!="stop":self._shortcut_active.add(lock_key)
        try:
            for name in policy_names:
                await ensure_command_policy(context.guild_id,name,context.user,context.channel_id)
            if group!="utility" and not (await game_entry(context.guild_id,group,key))["enabled"]:
                await context.notify("اللعبة معطلة في السيرفر.")
                return True
            if group=="live":
                cog=self.bot.get_cog(LEGACY_GAMES[key][1])
                if cog is None:
                    await context.notify("هذه اللعبة غير محملة حالياً.")
                else:
                    await cog.launch_arcade(context, **({"capacity":capacity} if capacity is not None else {}))
            elif group=="room":
                await self._open_room(context,key)
            elif group=="party":
                await self.party.open(context,key)
            elif key=="stop":
                await self.party.stop(context)
            else:
                embed=discord.Embed(title="PRIME ARCADE | اختصارات الألعاب",description="اكتب الاختصار في الروم مباشرة. ألعاب الغرف تفتح لوبي، وألعاب الروم تبدأ فوراً (Geo Hunt يفتح لوبي).",color=0x7893AD)
                async for label,lines in guild_shortcut_sections(context.guild_id):
                    embed.add_field(name=label,value=lines,inline=False)
                await context.publish(embed=embed,allowed_mentions=discord.AllowedMentions.none())
        except CommandPolicyDenied:
            await context.notify("هذا الأمر معطل أو غير مسموح لك في هذه القناة.")
        except discord.HTTPException:
            logger.warning("Arcade shortcut could not send Discord message",exc_info=True)
        except Exception:
            logger.exception("Arcade shortcut failed")
            try:await context.notify("تعذر تشغيل اللعبة الآن.")
            except discord.HTTPException:pass
        finally:
            if key!="stop":self._shortcut_active.discard(lock_key)
        return True

    @commands.Cog.listener()
    async def on_message(self,message):
        if not message.content.strip().startswith("."):
            await self.party.on_message(message)

    @game.command(name="party",description="ألعاب الروم السريعة")
    @app_commands.guild_only()
    async def party_menu(self,interaction:discord.Interaction) -> None:
        await self._open_party(interaction)

    @game.command(name="geo",description="تخمين الدول من الصور")
    @app_commands.guild_only()
    async def geo_hunt(self,interaction:discord.Interaction) -> None:
        await self.party.open(interaction,"geo")

    @game.command(name="party_ai",description="ألعاب الروم ضد الكمبيوتر")
    @app_commands.guild_only()
    @app_commands.choices(level=[app_commands.Choice(name="سهل",value="easy"),app_commands.Choice(name="متوسط",value="medium"),app_commands.Choice(name="صعب",value="hard"),app_commands.Choice(name="مختلط",value="mixed")])
    async def party_ai(self,interaction:discord.Interaction,game_key:str,count:app_commands.Range[int,1,7]=1,level:str="mixed") -> None:
        await self.party.open(interaction,game_key,bot_count=count,level=level)

    @game.command(name="party_stop",description="إيقاف ألعاب الروم")
    @app_commands.guild_only()
    async def party_stop(self,interaction:discord.Interaction) -> None:
        await self.party.stop(interaction)

    @game.command(name="world",description="مواجهة عالمية خاصة")
    @app_commands.guild_only()
    async def world(self,interaction:discord.Interaction) -> None:
        await open_world(interaction)

    @game.command(name="shop",description="متجر الألعاب")
    @app_commands.guild_only()
    async def shop(self,interaction:discord.Interaction) -> None:
        await open_shop(interaction)

    @game.command(name="ranked",description="تحدٍ تنافسي بموافقة الطرفين")
    @app_commands.guild_only()
    @app_commands.choices(game_key=[app_commands.Choice(name=k,value=k) for k in ("xo","connect4","rps","quiz","memory","dice","word")])
    async def ranked(self,interaction:discord.Interaction,opponent:discord.Member,game_key:str="xo") -> None:
        from prime_games.ranked_ui import challenge
        await challenge(self,interaction,opponent,game_key)

    @game.command(name="season",description="ترتيب الموسم")
    @app_commands.guild_only()
    async def season_rank(self,interaction:discord.Interaction) -> None:
        from prime_games.ranked import standings,season
        await interaction.response.defer(ephemeral=True,thinking=True)
        rows=await standings(interaction.guild_id)
        desc="\n".join(f"#{i+1} <@{row['user_id']}> · **{row['rating']}** · {row['tier']}" for i,row in enumerate(rows)) or "لا توجد مباريات تنافسية هذا الشهر."
        await interaction.followup.send(embed=discord.Embed(title="PRIME RANKED | "+season(),description=desc,color=0xD8B46A),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())

    @game.command(name="history",description="سجل المباريات")
    @app_commands.guild_only()
    async def game_history(self,interaction:discord.Interaction) -> None:
        from prime_games.ranked import history
        await interaction.response.defer(ephemeral=True,thinking=True)
        rows=await history(interaction.guild_id,interaction.user.id)
        desc="\n".join(f"#{row['id']} · {registry.get(row['game_key']).name} · {'Ranked' if row['rated_at'] else 'Casual'} · {'فوز' if row['winner_id']==interaction.user.id else 'تعادل' if row['result']=='draw' else 'خسارة'}" for row in rows) or "لا توجد مباريات مكتملة."
        from member_insights import HistoryView
        wins = sum(r["winner_id"] == interaction.user.id for r in rows)
        draws = sum(r["result"] == "draw" for r in rows)
        summary = f"آخر {len(rows)} مباراة • {wins} فوز · {draws} تعادل · {len(rows)-wins-draws} خسارة" if rows else "ابدأ مباراة لبناء سجلك"
        card = discord.Embed(title="سجل المنافسات",description=summary+"\n\n"+desc,color=0x8465EF)
        card.set_footer(text="اختر لاستعراض الحركات • /game replay يفتح مواجهة جديدة")
        options = {"view":HistoryView(interaction.user.id,interaction.guild_id,rows)} if rows else {}
        await interaction.followup.send(embed=card,ephemeral=True,**options)

    @game.command(name="smart",description="غرفة مع خصوم آليين")
    async def smart(self,interaction:discord.Interaction) -> None:
        from prime_games.smart_room import open_smart_room
        await open_smart_room(interaction)

    @game.command(name="practice",description="التدريب ضد الكمبيوتر")
    async def practice(self,interaction:discord.Interaction) -> None:
        await open_practice(interaction)

    @game.command(name="watch",description="مشاهدة مباراة عامة")
    @app_commands.guild_only()
    async def watch_game(self,interaction:discord.Interaction,session_id:str) -> None:
        if not session_id.isdigit() or len(session_id)>18:
            return await interaction.response.send_message("رقم المباراة غير صالح.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        session=await get_session(int(session_id))
        unavailable="لا توجد مباراة عامة متاحة لك بهذا الرقم."
        if not session or session["guild_id"]!=interaction.guild_id or not session["message_id"]:
            return await interaction.followup.send(unavailable,ephemeral=True)
        try:
            channel=interaction.guild.get_channel_or_thread(session["channel_id"])
            if channel is None:
                channel=await interaction.guild.fetch_channel(session["channel_id"])
            if not isinstance(interaction.user,discord.Member):
                return await interaction.followup.send(unavailable,ephemeral=True)
            permissions=channel.permissions_for(interaction.user)
            if not permissions.view_channel or not permissions.read_message_history:
                return await interaction.followup.send(unavailable,ephemeral=True)
            if isinstance(channel,discord.Thread) and channel.is_private() and not permissions.manage_threads:
                try:
                    await channel.fetch_member(interaction.user.id)
                except discord.HTTPException:
                    return await interaction.followup.send(unavailable,ephemeral=True)
            message=await channel.fetch_message(session["message_id"])
            await interaction.followup.send(f"شاهد المباراة من لوحتها الأصلية: {message.jump_url}",ephemeral=True)
        except (discord.HTTPException,AttributeError):
            await interaction.followup.send(unavailable,ephemeral=True)

    @game.command(name="resume",description="استعادة مباراة")
    @app_commands.guild_only()
    async def resume(self,interaction:discord.Interaction,session_id:str) -> None:
        if not session_id.isdigit() or len(session_id)>18:
            return await interaction.response.send_message("رقم المباراة غير صالح.",ephemeral=True)
        await interaction.response.defer(ephemeral=True,thinking=True)
        session=await get_session(int(session_id))
        if not session or session["guild_id"]!=interaction.guild_id or interaction.user.id not in session["players"] or not session["message_id"]:
            return await interaction.followup.send("لا توجد مباراة متاحة لك بهذا الرقم.",ephemeral=True)
        try:
            channel=interaction.guild.get_channel_or_thread(session["channel_id"])
            if channel is None:
                channel=await interaction.client.fetch_channel(session["channel_id"])
            permissions=channel.permissions_for(interaction.user)
            if not permissions.view_channel or not permissions.read_message_history:
                return await interaction.followup.send("لا تملك صلاحية الوصول إلى قناة المباراة.",ephemeral=True)
            message=await channel.fetch_message(session["message_id"])
            embed,artwork=await _game_presentation(session,interaction)
            view=GameBoardView(session)
            await message.edit(embed=embed,attachments=[artwork] if artwork else [],view=view)
            if session["status"]=="active":
                self.bot.add_view(view,message_id=message.id)
            await interaction.followup.send(f"تم تحديث لوحة المباراة: {message.jump_url}",ephemeral=True)
        except (discord.HTTPException,AttributeError):
            await interaction.followup.send("تعذر استعادة لوحة المباراة.",ephemeral=True)

    @game.command(name="crystal", description="صراع الكريستال")
    @app_commands.guild_only()
    async def crystal(self, interaction: discord.Interaction) -> None:
        await self._open_room(interaction, "crystal")

    @game.command(name="list", description="قائمة الألعاب")
    async def list_games(self, interaction: discord.Interaction) -> None:
        # Keep the old /game list entry point working, but route it to the new
        # visual portal so existing server guides and shortcuts do not break.
        await self._send_arcade_portal(interaction)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Games(bot))
