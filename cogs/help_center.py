"""Interactive, permission-aware help for the commands loaded by AIGES."""
from __future__ import annotations

import math
import os
from urllib.parse import urlsplit

import discord
from discord import app_commands

from server_command_access import can_use


# The order is deliberate: member features first, management features last.
SECTIONS = {
    "server": ("🏠", "السيرفر والمعلومات", "معلومات السيرفر والأعضاء وحالة البوت"),
    "tools": ("🧰", "الأدوات", "أدوات يومية ومعلومات مفيدة"),
    "ai": ("🧠", "الذكاء الاصطناعي", "المساعد الذكي وأدوات الذاكرة والذكاء"),
    "games": ("🎮", "الألعاب والترفيه", "الألعاب الفردية والجماعية والتحديات"),
    "tournament": ("🏆", "البطولات والمنافسات", "المباريات والفرق وترتيب البطولات"),
    "profile": ("🏅", "البروفايل والمستويات", "الملف الشخصي والرتب والنشاط"),
    "economy": ("💰", "الاقتصاد", "المحفظة والنقاط والتحويلات"),
    "giveaway": ("🎁", "السحوبات والفعاليات", "الجوائز والفعاليات المجتمعية"),
    "tickets": ("🎫", "التذاكر والدعم", "التذاكر والاقتراحات وبلاغات الأعضاء"),
    "applications": ("📋", "مركز الخدمات والتقديمات", "الطلبات والخدمات ومتابعتها"),
    "community": ("💬", "المجتمع والتفاعل", "الاستطلاعات والتذكيرات والاستقبال"),
    "voice": ("🎙️", "الرومات والصوت", "القنوات الصوتية المؤقتة والإذاعة"),
    "subscription": ("💎", "الاشتراكات", "إدارة الاشتراكات ومتابعتها"),
    "mod": ("⚔️", "الإدارة والإشراف", "العقوبات والرتب وإدارة المحادثات"),
    "security": ("🛡️", "الحماية والأمان", "التحقق والأمان والسجن والسجلات الأمنية"),
    "other": ("📦", "أوامر إضافية", "الأوامر الأخرى المسجلة في البوت"),
}

NAMED_SECTIONS = {
    "server": {"ping", "status", "serverinfo", "userinfo", "avatar", "banner", "serverheader",
               "roleinfo", "whois", "roles", "emojis", "joinposition", "channelinfo", "rolemembers"},
    "profile": {"profile", "rank", "top", "give_level", "take_level"},
    "giveaway": {"giveaway"},
    "tickets": {"setup_tickets", "ticket_reply", "suggest"},
    "community": {"poll", "remind", "reminders", "reminder_cancel", "streakreminders", "setup_counters",
                  "setup_roles", "setup_rules"},
    "voice": {"setup_voice", "radio", "stop_radio"},
    "security": {"setup_captcha", "security_report", "jail", "unjail", "solo_jail", "jail_setup"},
    "mod": {"say"},
}
MODULE_SECTIONS = {
    "ai_tools": "ai", "economy": "economy", "profile": "profile", "rank_commands": "profile",
    "levels": "profile", "games": "games", "buckshot": "games", "bank_heist": "games",
    "blind_vaults": "games", "connect4_power": "games", "mafia": "games",
    "musical_chairs": "games", "uno_visual": "games", "roulette_royale": "games",
    "gaming": "tournament", "tournaments": "tournament", "community_events": "giveaway",
    "community_reports": "tickets", "applications": "applications", "engagement": "community",
    "community": "community", "temp_voice": "voice", "subscription_commands": "subscription",
    "moderation": "mod", "sanctions_voice": "mod", "chat_jail": "mod",
    "admin": "mod", "admin_advanced": "mod", "security": "security", "tools_channels": "tools",
    "utilities": "tools",
}
ROOT_SECTIONS = {
    "game": "games", "arcade": "games", "memory": "ai", "subscription": "subscription",
    "tournament": "tournament", "services": "applications", "jail": "security",
    "security": "security", "sanctions": "mod", "admin": "mod", "chat": "mod",
    "channels": "mod",
}
PAGE_SIZE = 6
COLOR = 0xD4AF37


def section_for(command):
    root = command.qualified_name.split()[0]
    # A grouped leaf such as /memory list must not be confused with another /... list.
    if root in ROOT_SECTIONS:
        return ROOT_SECTIONS[root]
    for section, names in NAMED_SECTIONS.items():
        if command.name in names:
            return section
    module = getattr(command.callback, "__module__", "").rsplit(".", 1)[-1]
    return MODULE_SECTIONS.get(module, "other")


def visible_sections(bot, guild, user):
    """Use registered leaf paths, excluding groups, hidden and restricted commands."""
    commands = list(bot.tree.walk_commands())
    if guild is not None:
        local = list(bot.tree.walk_commands(guild=guild))
        # Guild commands take precedence over a global command of the same name.
        local_roots = {command.qualified_name.split()[0] for command in local}
        commands = [command for command in commands
                    if command.qualified_name.split()[0] not in local_roots] + local
    sections = {key: [] for key in SECTIONS}
    seen = set()
    for command in commands:
        if not isinstance(command, app_commands.Command):
            continue
        name = command.qualified_name
        if (name == "help" or name in seen or getattr(command, "hidden", False)
                or (guild is None and (getattr(command, "guild_only", False)
                                       or getattr(command.root_parent, "guild_only", False)))
                or not can_use(command, guild, user)):
            continue
        seen.add(name)
        sections[section_for(command)].append(command)
    return {key: sorted(items, key=lambda command: command.qualified_name)
            for key, items in sections.items() if items}


def resolve_section(value):
    normalized = str(value or "").strip().casefold()
    if normalized in ("", "home", "الرئيسية"):
        return "home"
    if normalized in ("about", "نبذة", "عن السيرفر"):
        return "about"
    for key, (_, label, _) in SECTIONS.items():
        if normalized in (key, label.casefold()):
            return key
    return None


def command_usage(command):
    arguments = [
        f"<{parameter.display_name}>" if parameter.required else f"[{parameter.display_name}]"
        for parameter in command.parameters
    ]
    return " ".join([f"/{command.qualified_name}", *arguments])


def _asset_url(asset):
    return str(asset.url) if asset else None


def _safe_url(value):
    value = (value or "").strip()
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and not parts.username and not parts.password and len(value) <= 512:
            return value
    except ValueError:
        pass
    return None


def link_buttons():
    dashboard = next((url for key in ("DASHBOARD_BASE_URL", "RENDER_EXTERNAL_URL")
                      if (url := _safe_url(os.getenv(key)))), None)
    if dashboard is None:
        dashboard = "https://prime-panel.discloud.app"
    return [
        ("لوحة التحكم", "🖥️", dashboard),
        ("الدعم", "🤝", _safe_url(os.getenv("HELP_SUPPORT_URL"))),
        ("دعوة البوت", "🔗", _safe_url(os.getenv("HELP_INVITE_URL"))),
    ]


class HelpCenter(discord.ui.View):
    """Private, paginated help; re-evaluate visibility on every navigation."""
    def __init__(self, bot, guild, user, section="home"):
        super().__init__(timeout=300)
        self.bot = bot
        self.guild = guild
        self.owner_id = user.id
        self.user = user
        self.section = section
        self.page = 0
        for label, emoji, url in link_buttons():
            if url:
                self.add_item(discord.ui.Button(label=label, emoji=emoji, url=url, row=2))

    def refresh(self):
        sections = visible_sections(self.bot, self.guild, self.user)
        if self.section not in sections and self.section not in ("home", "about"):
            self.section = "home"
            self.page = 0
        options = [discord.SelectOption(label="الصفحة الرئيسية", value="home", emoji="🏠",
                                       default=self.section == "home"),
                   discord.SelectOption(label="عن السيرفر", value="about", emoji="ℹ️",
                                       default=self.section == "about")]
        for key, items in sections.items():
            emoji, label, description = SECTIONS[key]
            options.append(discord.SelectOption(label=label, emoji=emoji, value=key,
                                                description=f"{len(items)} أمر • {description}"[:100],
                                                default=self.section == key))
        self.category_select.options = options
        items = sections.get(self.section, [])
        total_pages = max(1, math.ceil(len(items) / PAGE_SIZE))
        self.page = min(max(0, self.page), total_pages - 1)
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page >= total_pages - 1
        self.home.disabled = self.section == "home"
        return sections, total_pages

    def render(self):
        sections, total_pages = self.refresh()
        guild = self.guild
        member_count = getattr(guild, "member_count", None)
        latency = getattr(self.bot, "latency", float("nan"))
        latency_label = f"{round(latency * 1000)} ms" if math.isfinite(latency) and latency >= 0 else "غير متاح"
        bot_avatar = _asset_url(getattr(self.bot.user, "display_avatar", None))
        icon = _asset_url(getattr(guild, "icon", None))
        if self.section == "home":
            embed = discord.Embed(
                title="AIGES | مركز المساعدة",
                description="مرحبًا بك! هنا دليلك لاكتشاف أوامر البوت وأنظمته.\n"
                            "اختر القسم من القائمة لعرض الأوامر المتاحة لك وطريقة استخدامها.",
                color=COLOR,
            )
            embed.add_field(name="الأوامر المتاحة لك", value=f"**{sum(map(len, sections.values()))}**")
            embed.add_field(name="الأقسام", value=f"**{len(sections)}**")
            embed.add_field(name="الاستجابة", value=f"**{latency_label}**")
            embed.add_field(name="السيرفرات", value=f"**{len(self.bot.guilds)}**")
            if guild is not None:
                embed.add_field(name="السيرفر الحالي", value=discord.utils.escape_markdown(guild.name), inline=True)
                embed.add_field(name="الأعضاء", value=f"**{member_count:,}**" if member_count is not None else "غير متاح")
            if bot_avatar:
                embed.set_thumbnail(url=bot_avatar)
            embed.set_footer(text="تظهر الأوامر بحسب صلاحياتك العامة؛ وقد تتطلب شروطًا إضافية عند التنفيذ.")
        elif self.section == "about":
            embed = discord.Embed(title="ℹ️ عن السيرفر", color=COLOR)
            if guild is None:
                embed.description = "استخدم الدليل داخل السيرفر للاطلاع على بياناته."
            else:
                embed.title = f"ℹ️ {guild.name}"[:256]
                embed.description = (getattr(guild, "description", None) or
                                     "هذا هو السيرفر الذي تتصفح دليل أوامر AIGES من خلاله.")[:4096]
                embed.add_field(name="الأعضاء", value=f"{member_count:,}" if member_count is not None else "غير متاح")
                embed.add_field(name="القنوات النصية", value=str(len(guild.text_channels)))
                embed.add_field(name="القنوات الصوتية", value=str(len(guild.voice_channels)))
                embed.add_field(name="تاريخ الإنشاء", value=discord.utils.format_dt(guild.created_at, style="D"))
                if icon:
                    embed.set_thumbnail(url=icon)
            embed.set_footer(text="AIGES • بيانات السيرفر من Discord")
        else:
            emoji, label, description = SECTIONS[self.section]
            items = sections[self.section]
            embed = discord.Embed(title=f"{emoji} {label}", description=description, color=COLOR)
            for command in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
                text = f"{command.description or 'لا يوجد وصف'}\n`{command_usage(command)[:780]}`"
                embed.add_field(name=f"/{command.qualified_name}"[:256], value=text[:1024], inline=False)
            embed.set_footer(text=f"صفحة {self.page + 1} من {total_pages} • {len(items)} أمر")
        return embed

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("هذا الدليل خاص بصاحب الأمر. استخدم /help لفتح دليلك.", ephemeral=True)
            return False
        self.user = interaction.user
        self.guild = interaction.guild
        return True

    async def update(self, interaction):
        await interaction.response.edit_message(embed=self.render(), view=self)

    @discord.ui.select(placeholder="استكشف أقسام AIGES", options=[discord.SelectOption(label="الرئيسية", value="home")], row=0)
    async def category_select(self, interaction, select):
        self.section = select.values[0]
        self.page = 0
        await self.update(interaction)

    @discord.ui.button(label="السابق", emoji="◀️", style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction, button):
        self.page -= 1
        await self.update(interaction)

    @discord.ui.button(label="الرئيسية", emoji="🏠", style=discord.ButtonStyle.primary, row=1)
    async def home(self, interaction, button):
        self.section = "home"
        self.page = 0
        await self.update(interaction)

    @discord.ui.button(label="التالي", emoji="▶️", style=discord.ButtonStyle.secondary, row=1)
    async def next_page(self, interaction, button):
        self.page += 1
        await self.update(interaction)
