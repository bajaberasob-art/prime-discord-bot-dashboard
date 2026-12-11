"""Premium interactive entry point for PRIME ARCADE.

The portal is deliberately a presentation layer over PRIME's existing durable
session engine. It does not create a second game database or reward wallet.
"""
from __future__ import annotations

import io
import asyncio
from typing import Awaitable, Callable

import discord
from PIL import Image, ImageDraw

from game_engine import _font, draw_arabic_text
from prime_games.registry import GameDefinition, registry

StartGameCallback = Callable[[discord.Interaction, discord.Member, str], Awaitable[None]]

_CATEGORIES = {
    "all": {
        "label": "كل الألعاب",
        "emoji": "🎮",
        "description": "استعرض مكتبة ألعاب PRIME كاملة.",
        "keys": None,
    },
    "strategy": {
        "label": "المواجهات والتكتيك",
        "emoji": "⚔️",
        "description": "ألعاب المواجهة والتخطيط وردة الفعل.",
        "keys": {"xo", "connect4", "rps", "dice", "crystal"},
    },
    "mind": {
        "label": "الذكاء والتركيز",
        "emoji": "🧠",
        "description": "اختبر ذاكرتك ومعلوماتك ومهارات الكلمات.",
        "keys": {"memory", "word", "quiz", "math", "sequence", "color"},
    },
}

_GAME_DESCRIPTIONS = {
    "math": "حل مسائل حسابية متغيرة واجمع النقاط.",
    "sequence": "اكتشف الرقم التالي في المتتالية.",
    "color": "فك رموز لوحة الألوان المتغيرة.",
    "crystal": "استحوذ على البلورات واربط مربعاتك لجمع نقاط إضافية.",
    "xo": "لوحة XO تكتيكية بحركات متجددة.",
    "connect4": "أسقط الرموز ووصل أربعة قبل خصمك.",
    "rps": "اختيارات سرية ومواجهة على عدة جولات.",
    "quiz": "أسئلة معلومات عامة ونقاط للفائز.",
    "memory": "اكشف البطاقات واجمع الأزواج.",
    "dice": "مبارزة نرد بقدرات تكتيكية.",
    "word": "فك الشفرة واكتشف الكلمة الصحيحة.",
}


def games_for_category(category: str = "all") -> tuple[GameDefinition, ...]:
    """Return registered games in a stable category-specific order."""
    selected = _CATEGORIES.get(str(category), _CATEGORIES["all"])
    keys = selected["keys"]
    return tuple(
        game for game in registry.all()
        if keys is None or game.key in keys
    )


def build_portal_embed(category: str = "all", game_key: str | None = None, *, reward_coins=None, profiles=None) -> discord.Embed:
    """Build the portal's live selection summary from the real game registry."""
    games = games_for_category(category)
    if not games:
        games = games_for_category("all")
    selected = next((game for game in games if game.key == game_key), games[0])
    category_info = _CATEGORIES.get(category, _CATEGORIES["all"])
    profile=(profiles or {}).get(selected.key,{})
    game_description = _GAME_DESCRIPTIONS.get(selected.key, "لعبة PRIME تفاعلية.")
    if not profile.get("enabled",True):game_description+="\nهذه اللعبة معطلة من الإدارة."
    player_count = (
        str(selected.min_players)
        if selected.min_players == selected.max_players
        else f"{selected.min_players}–{selected.max_players}"
    )
    embed = discord.Embed(
        title="PRIME ARCADE",
        description=(
            "منصة ألعاب PRIME التفاعلية\n"
            "اختر اللعبة وأنشئ غرفة عامة، أو حدّد خصمك لمبارزة مباشرة.\n\n"
            f"**{category_info['emoji']} {category_info['label']}**"
            f"\n{category_info['description']}"
        ),
        color=0x7C3AED,
    )
    embed.add_field(
        name=f"🎯 اللعبة المحددة · {profile.get('name',selected.name)}",
        value=game_description,
        inline=False,
    )
    embed.add_field(name="👥 اللاعبون", value=f"{player_count} لاعب", inline=True)
    embed.add_field(
        name="🪙 مكافأة الفوز",
        value=f"{selected.reward_coins if reward_coins is None else reward_coins} عملة",
        inline=True,
    )
    embed.add_field(
        name="🕹️ طريقة البدء",
        value="اختر اللعبة والخصم من القوائم، ثم اضغط **ابدأ المباراة**.",
        inline=False,
    )
    embed.add_field(name="🎲 ألعاب جماعية إضافية", value="/mafia · /musical_chairs · /uno_visual · /roulette_royale · /bank_heist · /blind_vaults · /connect4_power · /buckshot",inline=False)
    embed.set_image(url="attachment://prime-arcade-portal.png")
    embed.set_footer(
        text=f"PRIME ARCADE • {len(registry.all())} ألعاب مسجلة • الجلسات والمكافآت تستخدم أنظمة PRIME الحالية"
    )
    return embed


def render_arcade_banner() -> discord.File:
    """Render a polished 1200×520 portal artwork without remote image dependencies."""
    from prime_games.banner_assets import banner_file
    approved = banner_file("hero", "prime-arcade-portal.png")
    if approved is not None:
        return approved
    width, height = 1200, 520
    image = Image.new("RGB", (width, height), "#080B16")
    pixels = image.load()
    left, right = (9, 13, 31), (42, 15, 76)
    for x in range(width):
        blend = x / max(1, width - 1)
        base = tuple(int(left[i] * (1 - blend) + right[i] * blend) for i in range(3))
        for y in range(height):
            glow = max(0.0, 1.0 - abs(y - 245) / 360) * 0.10
            pixels[x, y] = tuple(min(255, int(channel + 255 * glow)) for channel in base)

    draw = ImageDraw.Draw(image)
    # Decorative orbital rings and light accents.
    draw.ellipse((770, -180, 1320, 370), outline="#5732A8", width=5)
    draw.ellipse((835, -115, 1255, 305), outline="#244F83", width=3)
    draw.ellipse((910, -45, 1190, 235), outline="#1D887F", width=3)
    draw.rounded_rectangle((42, 38, 1158, 482), radius=34, outline="#6544B8", width=3)
    draw.rounded_rectangle((70, 70, 710, 448), radius=28, fill="#10182B", outline="#293B60", width=2)

    # Controller silhouette.
    draw.rounded_rectangle((145, 190, 425, 340), radius=58, fill="#202D4C", outline="#8B5CF6", width=6)
    draw.rounded_rectangle((205, 244, 285, 262), radius=7, fill="#F4F6FF")
    draw.rounded_rectangle((236, 213, 254, 293), radius=7, fill="#F4F6FF")
    draw.ellipse((330, 225, 365, 260), fill="#35E6D0")
    draw.ellipse((372, 270, 407, 305), fill="#F472B6")
    draw.ellipse((305, 290, 320, 305), fill="#A78BFA")

    # Three visual game tiles.
    tiles = [
        ((475, 135, 640, 330), "#172D48", "#35E6D0"),
        ((665, 135, 830, 330), "#281C48", "#A78BFA"),
        ((855, 135, 1020, 330), "#3A1D3B", "#F472B6"),
    ]
    for (x1, y1, x2, y2), fill, accent in tiles:
        draw.rounded_rectangle((x1, y1, x2, y2), radius=24, fill=fill, outline=accent, width=4)
    # XO tile.
    draw.line((510, 190, 605, 285), fill="#35E6D0", width=12)
    draw.line((605, 190, 510, 285), fill="#35E6D0", width=12)
    # Memory tile.
    for x, y, symbol in ((700, 185, "#A78BFA"), (765, 185, "#35E6D0"), (700, 250, "#F472B6"), (765, 250, "#FBBF24")):
        draw.rounded_rectangle((x, y, x + 48, y + 48), radius=10, fill="#11182A", outline=symbol, width=4)
    # Dice tile.
    draw.rounded_rectangle((900, 180, 975, 255), radius=18, fill="#17182B", outline="#F472B6", width=4)
    for x, y in ((920, 200), (950, 200), (935, 220), (920, 235), (950, 235)):
        draw.ellipse((x, y, x + 10, y + 10), fill="#F4F6FF")

    draw.text((112, 105), "PRIME ARCADE", font=_font(58, True), fill="#FFFFFF")
    draw.text((116, 390), "PLAY • COMPETE • WIN", font=_font(25, True), fill="#B9C6E8")
    draw_arabic_text(
        draw, (1090, 405), "ألعاب تفاعلية • تحديات • منافسات",
        font=_font(23, True), fill="#E6E9FF", anchor="ra",
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    return discord.File(buffer, filename="prime-arcade-portal.png")


class ArcadePortalView(discord.ui.View):
    """Interactive game/category/opponent picker for the new arcade entry point."""

    def __init__(self, on_start: StartGameCallback, *, on_room=None, on_stats=None, on_rank=None, on_practice=None, on_quick_join=None, on_private=None, on_shop=None, on_world=None, on_legacy=None, profiles=None):
        super().__init__(timeout=300)
        self.on_start_game = on_start
        self.opponent_id = None
        self._launch_lock = asyncio.Lock()
        self._selection_lock = asyncio.Lock()
        self.profiles=profiles or {}
        self.category = "all"
        self.selected_game = games_for_category("all")[0].key
        self.category_select = discord.ui.Select(
            placeholder="١ · اختر تصنيف الألعاب",
            min_values=1,
            max_values=1,
            row=0,
            options=[
                discord.SelectOption(
                    label=item["label"],
                    value=key,
                    emoji=item["emoji"],
                    description=item["description"],
                    default=key == self.category,
                )
                for key, item in _CATEGORIES.items()
            ],
            custom_id="prime:arcade:category",
        )
        self.category_select.callback = self._select_category
        self.add_item(self.category_select)

        self.game_select = discord.ui.Select(
            placeholder="٢ · اختر اللعبة",
            min_values=1,
            max_values=1,
            row=1,
            options=self._game_options(),
            custom_id="prime:arcade:game",
        )
        self.game_select.callback = self._select_game
        self.add_item(self.game_select)

        self.opponent_select = discord.ui.UserSelect(
            placeholder="٣ · اختر خصمك من السيرفر",
            min_values=1,
            max_values=1,
            row=2,
            custom_id="prime:arcade:opponent",
        )
        self.opponent_select.callback = self._select_opponent
        self.add_item(self.opponent_select)

        start = discord.ui.Button(
            label="ابدأ المباراة",
            emoji="🚀",
            style=discord.ButtonStyle.success,
            row=3,
            custom_id="prime:arcade:start",
        )
        start.callback = self._start_selected_game
        self.add_item(start)
        if on_room is not None:
            room = discord.ui.Button(label="إنشاء غرفة عامة",emoji="👥",style=discord.ButtonStyle.primary,row=3,custom_id="prime:arcade:room")
            async def open_room(interaction):
                if self._launch_lock.locked():
                    return await interaction.response.send_message("هناك عملية تشغيل قيد التنفيذ.",ephemeral=True)
                async with self._launch_lock:
                    await on_room(interaction,self.selected_game)
            room.callback = open_room
            self.add_item(room)
        if on_private is not None:
            private=discord.ui.Button(label='غرفة بدعوة',emoji='🔒',style=discord.ButtonStyle.secondary,row=3,custom_id='prime:arcade:private')
            async def create_private(interaction):
                if self._launch_lock.locked():
                    return await interaction.response.send_message('هناك عملية قيد التنفيذ.',ephemeral=True)
                async with self._launch_lock:
                    await on_private(interaction,self.selected_game)
            private.callback=create_private
            self.add_item(private)
        if on_quick_join is not None:
            quick=discord.ui.Button(label="بحث سريع",emoji="⚡",style=discord.ButtonStyle.secondary,row=3,custom_id="prime:arcade:quickjoin")
            async def join(interaction):
                if self._launch_lock.locked():
                    return await interaction.response.send_message("هناك عملية تشغيل قيد التنفيذ.",ephemeral=True)
                async with self._launch_lock:
                    await on_quick_join(interaction,self.selected_game)
            quick.callback=join
            self.add_item(quick)
        if on_legacy is not None:
            live=discord.ui.Button(label='ألعاب الروم والجماعية',emoji='🎲',style=discord.ButtonStyle.secondary,row=3,custom_id='prime:arcade:live')
            live.callback=on_legacy
            self.add_item(live)
        for key,label,callback in (("stats","ملف اللاعب",on_stats),("rank","المتصدرون",on_rank),("practice","تدريب AI",on_practice),("shop","المتجر",on_shop),("world","العالمي",on_world)):
            if callback is not None:
                button=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,row=4,custom_id=f"prime:arcade:{key}")
                button.callback=callback
                self.add_item(button)

    def _game_options(self) -> list[discord.SelectOption]:
        return [
            discord.SelectOption(
                label=(self.profiles.get(game.key,{}).get("name",game.name)+(" · معطلة" if not self.profiles.get(game.key,{}).get("enabled",True) else ""))[:100],
                value=game.key,
                description=_GAME_DESCRIPTIONS.get(game.key, "لعبة PRIME تفاعلية.")[:100],
                emoji="🎮",
                default=game.key == self.selected_game,
            )
            for game in games_for_category(self.category)
        ]

    async def _select_category(self, interaction: discord.Interaction) -> None:
        category=self.category_select.values[0]
        await interaction.response.defer()
        async with self._selection_lock:
            self.category=category
            allowed={game.key for game in games_for_category(category)}
            if self.selected_game not in allowed:
                self.selected_game=next(iter(games_for_category(category))).key
            for option in self.category_select.options:
                option.default=option.value==category
            self.game_select.options=self._game_options()
            await self._refresh_cover(interaction)

    async def _select_game(self, interaction: discord.Interaction) -> None:
        key=self.game_select.values[0]
        await interaction.response.defer()
        async with self._selection_lock:
            if key not in {game.key for game in games_for_category(self.category)}:
                return await interaction.followup.send("اختر لعبة من التصنيف الحالي.",ephemeral=True)
            self.selected_game=key
            self.game_select.options=self._game_options()
            await self._refresh_cover(interaction)

    async def _refresh_cover(self, interaction):
        from prime_games.arcade_art import render_game_cover
        from prime_games.rewards import get_reward
        from prime_games.game_catalog import catalog
        self.profiles={r["key"]:r for r in await catalog(interaction.guild_id) if r["family"]=="room"}
        self.game_select.options=self._game_options()
        reward=await get_reward(interaction.guild_id,self.selected_game)
        cover=await asyncio.to_thread(render_game_cover,self.selected_game)
        await interaction.edit_original_response(
            embed=build_portal_embed(self.category,self.selected_game,reward_coins=reward,profiles=self.profiles),
            attachments=[cover],view=self)

    async def _select_opponent(self, interaction: discord.Interaction) -> None:
        self.opponent_id = self.opponent_select.values[0].id if self.opponent_select.values else None
        await interaction.response.defer()

    async def _start_selected_game(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message(
                "تشغيل الألعاب متاح داخل السيرفرات فقط.", ephemeral=True
            )
            return
        if self.opponent_id is None:
            await interaction.response.send_message(
                "اختر خصمك أولاً من القائمة الثالثة.", ephemeral=True
            )
            return
        opponent = interaction.guild.get_member(int(self.opponent_id))
        if opponent is None:
            try:
                opponent = await interaction.guild.fetch_member(int(self.opponent_id))
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                await interaction.response.send_message(
                    "تعذر العثور على العضو المختار داخل هذا السيرفر.", ephemeral=True
                )
                return
        if self._launch_lock.locked():
            return await interaction.response.send_message("هناك مباراة قيد الإنشاء.",ephemeral=True)
        async with self._launch_lock:
            await self.on_start_game(interaction, opponent, self.selected_game)
