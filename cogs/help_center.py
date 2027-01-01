"""Interactive, permission-aware help for the commands loaded by AIGES."""
from __future__ import annotations

import logging
import math
import os
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

import discord
from discord import app_commands

from server_command_access import can_use


# The order is deliberate: member features first, management features last.
SECTIONS = {
    "server": ("🏠", "السيرفر والمعلومات", "تعرّف على الأعضاء والرتب وحالة البوت"),
    "tools": ("🧰", "الأدوات", "اختصر مهامك اليومية بأدوات سريعة"),
    "ai": ("🧠", "الذكاء الاصطناعي", "اسأل المساعد وتحكّم بذاكرته"),
    "profile": ("🏅", "البروفايل والمستويات", "شوف بروفايلك وترتيبك وتقدّمك"),
    "economy": ("💰", "الاقتصاد", "تابع رصيدك وحوّل النقاط"),
    "giveaway": ("🎁", "السحوبات والفعاليات", "نظّم فعاليات ووزّع جوائز"),
    "tickets": ("🎫", "التذاكر والدعم", "افتح تذكرة أو أرسل اقتراح أو بلاغ"),
    "applications": ("📋", "مركز الخدمات والتقديمات", "قدّم طلبك وتابع حالته"),
    "community": ("💬", "المجتمع والتفاعل", "سوّ تصويت أو حدّد تذكير"),
    "voice": ("🎙️", "الرومات والصوت", "تحكّم بالرومات المؤقتة والإذاعة"),
    "subscription": ("💎", "الاشتراكات", "تابع اشتراكاتك وعدّل إعداداتها"),
    "mod": ("⚔️", "الإدارة والإشراف", "أدِر الرتب والمحادثات والعقوبات"),
    "security": ("🛡️", "الحماية والأمان", "اضبط التحقّق وراجع سجلات الأمان"),
    "other": ("📦", "أوامر إضافية", "اكتشف باقي أدوات برايم"),
}

EN_SECTIONS = {
    "server": ("Server & members", "Look up members, roles and server details"),
    "tools": ("Tools", "Find everyday utilities"),
    "ai": ("AI assistant", "Ask for help and manage memories"),
    "profile": ("Profile & levels", "Check your rank and progress"),
    "economy": ("Economy", "Check your wallet and transfer points"),
    "giveaway": ("Giveaways & events", "Explore events and prizes"),
    "tickets": ("Tickets & support", "Open tickets, suggest ideas and report issues"),
    "applications": ("Services & applications", "Submit and track requests"),
    "community": ("Community", "Set reminders and run polls"),
    "voice": ("Voice channels", "Manage temporary rooms and radio"),
    "subscription": ("Subscriptions", "View and manage subscriptions"),
    "mod": ("Moderation", "Manage roles, messages and sanctions"),
    "security": ("Security", "Review verification and security logs"),
    "other": ("More commands", "Explore other available features"),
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
    "levels": "profile", 
    
    
    "community_events": "giveaway",
    "community_reports": "tickets", "applications": "applications", "engagement": "community",
    "community": "community", "temp_voice": "voice", "subscription_commands": "subscription",
    "moderation": "mod", "sanctions_voice": "mod", "chat_jail": "mod",
    "admin": "mod", "admin_advanced": "mod", "security": "security", "tools_channels": "tools",
    "utilities": "tools",
}
ROOT_SECTIONS = {
    "clean": "mod", "tools": "tools", "memory": "ai", "subscription": "subscription",
    "services": "applications", "jail": "security",
    "security": "security", "sanctions": "mod", "admin": "mod", "chat": "mod",
    "channels": "mod",
}
PAGE_SIZE = 6
COLOR = 0xD4AF37
EMOJI_DIR = Path(__file__).resolve().parents[1] / "assets" / "help_emojis"
LOGGER = logging.getLogger(__name__)


async def load_help_emojis(bot):
    """Read application emojis once per ready event, outside the interaction deadline."""
    try:
        existing = await bot.fetch_application_emojis()
    except (discord.DiscordException, OSError):
        LOGGER.warning("Could not read application emojis. Using standard help icons.", exc_info=True)
        return {}

    icons = {e.name.removeprefix("prime_"): str(e) for e in existing if e.name.startswith("prime_")}
    if os.getenv("PRIME_INSTALL_HELP_EMOJIS") == "1":
        for path in sorted(EMOJI_DIR.glob("prime_*.png")):
            key = path.stem.removeprefix("prime_")
            if key in icons:
                continue
            try:
                emoji = await bot.create_application_emoji(name=path.stem, image=path.read_bytes())
            except (discord.DiscordException, OSError):
                LOGGER.warning("Stopped installing help emojis at %s. Retry on restart.", path.name, exc_info=True)
                break
            icons[key] = str(emoji)
    return icons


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


def _safe_url(value):
    value = (value or "").strip()
    try:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and not parts.username and not parts.password and len(value) <= 512:
            return value
    except ValueError:
        pass
    return None


def current_dashboard_url():
    """Resolve the running deployment, never fall back to a retired hostname."""
    # Platform-provided URLs take priority over stale manually set values.
    for raw in (
        os.getenv("RENDER_EXTERNAL_URL"),
        "https://" + os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip(),
        "https://" + os.getenv("RAILWAY_PUBLIC_DOMAIN", "").strip(),
        os.getenv("DASHBOARD_PUBLIC_URL"),
        os.getenv("DASHBOARD_BASE_URL"),
        os.getenv("PUBLIC_URL"),
    ):
        url = _safe_url(raw)
        if not url:
            continue
        parts = urlsplit(url)
        if parts.hostname == "prime-panel.discloud.app":
            continue  # Retired deployment; do not re-advertise it.
        # Render and Railway expose the origin, not the dashboard route.
        path = parts.path.rstrip("/")
        if not path:
            base_path = os.getenv("DASHBOARD_BASE_PATH", "").strip().rstrip("/")
            path = base_path if base_path.endswith("/dashboard") else base_path + "/dashboard"
        elif not path.endswith("/dashboard"):
            path += "/dashboard"
        return parts._replace(path=path, query="", fragment="").geturl()
    # OAuth's explicitly configured public callback can identify a host on
    # providers that do not expose a public URL environment variable.
    callback = _safe_url(os.getenv("REDIRECT_URI"))
    if callback and urlsplit(callback).hostname != "prime-panel.discloud.app":
        return urlsplit(callback)._replace(path="/dashboard", query="", fragment="").geturl()
    return None


def link_buttons(english, icons):
    dashboard = current_dashboard_url()
    return [
        ("Dashboard" if english else "لوحة التحكم", icons.get("dashboard", "💎"), dashboard),
        ("Support" if english else "الدعم", icons.get("support", "🤝"), _safe_url(os.getenv("HELP_SUPPORT_URL"))),
        ("Invite" if english else "دعوة برايم", icons.get("invite", "🔗"), _safe_url(os.getenv("HELP_INVITE_URL"))),
    ]


def command_count(count, english):
    if english:
        return f"{count} command" if count == 1 else f"{count} commands"
    return f"{count} أوامر" if 3 <= count % 100 <= 10 else f"{count} أمر"


def command_pages(items):
    """Keep even long slash command signatures inside Discord's 4000-character view limit."""
    pages = [[]]
    size = 0
    for command in items:
        entry = f"`{command_usage(command)}`\n{command.description or '—'}"
        if len(pages[-1]) == PAGE_SIZE or size + len(entry) > 3500:
            pages.append([])
            size = 0
        pages[-1].append(entry)
        size += len(entry) + 2
    return pages


class HelpCenter(discord.ui.LayoutView):
    """Private, paginated help. Recheck command visibility on every interaction."""

    def __init__(self, bot, guild, user, section="home", *, icons=None):
        super().__init__(timeout=300)
        self.bot = bot
        self.icons = icons or {}
        self.guild = guild
        self.owner_id = user.id
        self.user = user
        self.section = section
        self.page = 0
        self.english = False
        self.render()

    def section_info(self, key):
        emoji, label, description = SECTIONS[key]
        if self.english:
            label, description = EN_SECTIONS[key]
        return self.icons.get(key, emoji), label, description

    def menu(self, sections):
        options = []
        for key, items in sections.items():
            emoji, label, description = self.section_info(key)
            count = command_count(len(items), self.english)
            options.append(discord.SelectOption(
                label=label, emoji=emoji, value=key, description=f"{count} • {description}"[:100],
                default=self.section == key,
            ))
        if self.guild:
            options.append(discord.SelectOption(
                label="Server info" if self.english else "عن السيرفر", value="about", emoji=self.icons.get("about", "🏰"),
                description="Members, channels and creation date" if self.english else "الأعضاء والقنوات وتاريخ إنشاء السيرفر",
                default=self.section == "about",
            ))
        if options:
            select = discord.ui.Select(
                placeholder="📂 Explore Prime" if self.english else "📂 وش تبي تستكشف في برايم؟",
                options=options,
            )
            select.callback = self.select_section
            return discord.ui.ActionRow(select)

    def home_text(self, sections):
        name = discord.utils.escape_markdown(getattr(self.bot.user, "name", None) or "PRIME")
        commands = sum(map(len, sections.values()))
        servers = len(self.bot.guilds)
        globe = self.icons.get("globe", "🌐")
        signal = self.icons.get("latency", "📡")
        crown = self.icons.get("crown", "👑")
        latency = getattr(self.bot, "latency", float("nan"))
        ping = f"{round(latency * 1000)}ms" if math.isfinite(latency) and latency >= 0 else "—"
        actions = {
            "profile": ("شوف ترتيبك", "check your rank"),
            "ai": ("اسأل المساعد الذكي", "ask the AI assistant"),
            "security": ("راجع أمان سيرفرك", "check server security"),
            "mod": ("نظّم المحادثات", "moderate chats"),
            "economy": ("تابع رصيدك", "check your balance"),
        }
        highlights = [pair[1] if self.english else pair[0] for key, pair in actions.items() if key in sections][:3]
        features = ""
        if len(highlights) >= 2:
            if self.english:
                features = ", ".join(highlights[:-1]) + " or " + highlights[-1] + ".\n\n"
                features = features[0].upper() + features[1:]
            else:
                features = "، ".join(highlights[:-1]) + " أو " + highlights[-1] + ".\n\n"
        if self.english:
            categories = "category" if len(sections) == 1 else "categories"
            summary = f"You can use `{command_count(commands, True)}` across `{len(sections)} {categories}`."
            prompt = "Choose a category to see how to use each command." if commands else "No commands available here."
            stats = f"{globe} `{servers}` {'server' if servers == 1 else 'servers'}  •  {signal} `{ping}`"
            title = "Your guide to Prime"
        else:
            unit = "أوامر" if 3 <= commands % 100 <= 10 else "أمر"
            categories = "أقسام" if 3 <= len(sections) <= 10 else "قسم"
            summary = f"متاح لك `{commands}` {unit} ضمن `{len(sections)}` {categories}."
            prompt = "اختر قسم من القائمة عشان تشوف طريقة استخدام كل أمر." if commands else "ما فيه أوامر متاحة لك هنا حاليًا."
            stats = f"{globe} السيرفرات `{servers}`  •  {signal} الاستجابة `{ping}`"
            title = "دليلك لأوامر برايم"
        return f"# {name} {crown}\n**{title}**\n{features}{summary}\n\n**{prompt}**\n\n{stats}"

    def about_text(self):
        guild = self.guild
        if guild is None:
            return "Open /help in a server to see its details." if self.english else "افتح /help داخل السيرفر لعرض بياناته."
        count = guild.member_count
        members = f"{count:,}" if count is not None else "—"
        created = discord.utils.format_dt(guild.created_at, style="D")
        lines = [f"## {self.icons.get('about', '🏰')} {discord.utils.escape_markdown(guild.name)}"]
        if guild.description:
            lines.append(discord.utils.escape_markdown(guild.description)[:600])
        lines.extend([
            f"{self.icons.get('profile', '👥')} {'Members' if self.english else 'الأعضاء'} `{members}`",
            f"{self.icons.get('community', '💬')} {'Text channels' if self.english else 'القنوات النصية'} `{len(guild.text_channels)}`",
            f"{self.icons.get('voice', '🎙️')} {'Voice channels' if self.english else 'القنوات الصوتية'} `{len(guild.voice_channels)}`",
            f"{self.icons.get('calendar', '📅')} {'Created' if self.english else 'تاريخ الإنشاء'} {created}",
        ])
        return "\n".join(lines)

    def button(self, label, emoji, action, *, disabled=False, style=discord.ButtonStyle.secondary):
        button = discord.ui.Button(label=label, emoji=emoji, style=style, disabled=disabled)
        button.callback = partial(self.navigate, action)
        return button

    def render(self):
        sections = visible_sections(self.bot, self.guild, self.user)
        if self.section not in sections and self.section not in ("home", "about"):
            self.section = "home"
            self.page = 0

        card = discord.ui.Container(accent_color=COLOR)
        pages = 1
        if self.section == "home":
            text = self.home_text(sections)
        elif self.section == "about":
            text = self.about_text()
        else:
            emoji, label, description = self.section_info(self.section)
            items = sections[self.section]
            entries = command_pages(items)
            pages = len(entries)
            self.page = min(max(0, self.page), pages - 1)
            counter = (f"Page {self.page + 1} of {pages}" if self.english else f"صفحة {self.page + 1} من {pages}")
            counter += f" • {command_count(len(items), self.english)}"
            text = f"## {emoji} {label}\n{description}\n\n" + "\n\n".join(entries[self.page]) + f"\n\n-# {counter}"
        card.add_item(discord.ui.TextDisplay(text))
        if menu := self.menu(sections):
            card.add_item(discord.ui.Separator())
            card.add_item(menu)

        if self.section == "home":
            hint = ("Manage your server settings from the dashboard." if self.english
                    else "تقدر تضبط إعدادات سيرفرك من لوحة التحكم.")
            card.add_item(discord.ui.TextDisplay(f"-# {self.icons.get('dashboard', '🖥️')} {hint}"))
            card.add_item(discord.ui.Separator())
            buttons = [self.button("العربية" if self.english else "English", self.icons.get("globe", "🌐"), "language")]
            for index, (label, emoji, url) in enumerate(link_buttons(self.english, self.icons)):
                if url:
                    buttons.append(discord.ui.Button(label=label, emoji=emoji, url=url))
                elif index == 0:
                    buttons.append(discord.ui.Button(label=label, emoji=emoji, disabled=True))
            for start in range(0, len(buttons), 2):
                card.add_item(discord.ui.ActionRow(*buttons[start:start + 2]))
        else:
            nav = discord.ui.ActionRow()
            if pages > 1:
                nav.add_item(self.button("Back" if self.english else "السابق", self.icons.get("prev", "◀️"), "prev", disabled=self.page == 0))
            nav.add_item(self.button("Home" if self.english else "الرئيسية", self.icons.get("home", "🏠"), "home", style=discord.ButtonStyle.primary))
            if pages > 1:
                nav.add_item(self.button("Next" if self.english else "التالي", self.icons.get("next", "▶️"), "next", disabled=self.page == pages - 1))
            card.add_item(nav)

        self.clear_items()
        self.add_item(card)

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("هذا الدليل خاص بصاحب الأمر. استخدم /help لفتح دليلك.", ephemeral=True)
            return False
        self.user = interaction.user
        self.guild = interaction.guild
        return True

    async def update(self, interaction):
        self.render()
        await interaction.response.edit_message(view=self, allowed_mentions=discord.AllowedMentions.none())

    async def select_section(self, interaction):
        self.section = interaction.data["values"][0]
        self.page = 0
        await self.update(interaction)

    async def navigate(self, action, interaction):
        if action == "language":
            self.english = not self.english
        elif action == "home":
            self.section = "home"
            self.page = 0
        else:
            self.page += 1 if action == "next" else -1
        await self.update(interaction)
