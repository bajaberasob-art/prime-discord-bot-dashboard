import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord import app_commands

from cogs.help_center import HelpCenter, PAGE_SIZE, command_usage, resolve_section, visible_sections


async def example(interaction, target: str, count: int = 1):
    pass


def command(name, description="شرح"):
    return app_commands.Command(name=name, description=description, callback=example)


class Tree:
    def __init__(self, global_commands, local_commands=()):
        self.global_commands = global_commands
        self.local_commands = local_commands

    def walk_commands(self, *, guild=None):
        return iter(self.local_commands if guild is not None else self.global_commands)


def member(admin=False):
    return SimpleNamespace(id=10, guild_permissions=discord.Permissions(administrator=admin))


def guild():
    return SimpleNamespace(id=11, owner_id=99, name="PRIME TEAM", member_count=123,
                           description="مجتمع اللاعبين", icon=None, text_channels=[1, 2],
                           voice_channels=[1], created_at=discord.utils.utcnow())


def bot(global_commands, local_commands=()):
    return SimpleNamespace(tree=Tree(global_commands, local_commands), latency=0.123,
                           guilds=[guild()], user=SimpleNamespace(display_avatar=None))


def test_loaded_leaf_paths_and_permissions():
    group = app_commands.Group(name="tools", description="Tools")
    game_list = command("list")
    group.add_command(game_list)
    memory = app_commands.Group(name="memory", description="Memory")
    private_list = command("list")
    memory.add_command(private_list)
    client = bot([group, game_list, memory, private_list, command("help"), command("unknown")])
    public = visible_sections(client, guild(), member())
    assert [item.qualified_name for item in public["tools"]] == ["tools list"]
    assert "ai" not in public
    assert [item.qualified_name for item in public["other"]] == ["unknown"]
    admin = visible_sections(client, guild(), member(True))
    assert [item.qualified_name for item in admin["ai"]] == ["memory list"]
    assert command_usage(game_list) == "/tools list <target> [count]"


def test_guild_registration_overrides_global_root():
    global_command = command("ping")
    replacement = command("ping", "local description")
    client = bot([global_command], [replacement])
    assert visible_sections(client, guild(), member())["server"] == [replacement]


def select(view):
    return next(child for child in view.walk_children() if isinstance(child, discord.ui.Select))


def buttons(view):
    return {child.label: child for child in view.walk_children() if isinstance(child, discord.ui.Button)}


def body(view):
    return view.to_components()[0]["components"][0]["content"]


def test_help_render_navigation_and_data(monkeypatch):
    for key in ("RENDER_EXTERNAL_URL", "RENDER_EXTERNAL_HOSTNAME", "RAILWAY_PUBLIC_DOMAIN",
                "DASHBOARD_PUBLIC_URL", "DASHBOARD_BASE_PATH", "REDIRECT_URI", "PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DASHBOARD_BASE_URL", "https://dashboard.example.com")
    monkeypatch.setenv("HELP_SUPPORT_URL", "https://discord.gg/example")
    monkeypatch.setenv("HELP_INVITE_URL", "javascript:invalid")

    async def run():
        client = bot([command(f"test_{index}") for index in range(PAGE_SIZE + 1)])
        view = HelpCenter(client, guild(), member())
        assert isinstance(view, discord.ui.LayoutView)
        assert view.has_components_v2() and len(view.children) == 1
        assert view.to_components()[0]["type"] == 17
        assert body(view).startswith("# AIGES")
        assert "`7` أوامر" in body(view) and "`123ms`" in body(view)
        assert [opt.value for opt in select(view).options] == ["other", "about"]
        assert not any(opt.default for opt in select(view).options)
        assert all(opt.emoji and opt.description for opt in select(view).options)
        assert set(buttons(view)) == {"English", "لوحة التحكم", "الدعم"}
        assert {button.url for button in buttons(view).values() if button.url} == {
            "https://dashboard.example.com/dashboard", "https://discord.gg/example",
        }

        itx = SimpleNamespace(response=AsyncMock(), data={"values": ["other"]})
        await select(view).callback(itx)
        assert body(view).count("/test_") == PAGE_SIZE
        assert buttons(view)["السابق"].disabled and not buttons(view)["التالي"].disabled
        await buttons(view)["التالي"].callback(itx)
        assert body(view).count("/test_") == 1
        assert buttons(view)["التالي"].disabled
        await buttons(view)["السابق"].callback(itx)
        assert view.page == 0
        itx.data["values"] = ["about"]
        await select(view).callback(itx)
        assert "PRIME TEAM" in body(view) and "مجتمع اللاعبين" in body(view)
        assert "`123`" in body(view) and set(buttons(view)) == {"الرئيسية"}
        await buttons(view)["الرئيسية"].callback(itx)
        await buttons(view)["English"].callback(itx)
        assert "7 commands" in body(view) and select(view).options[0].label == "More commands"
        await buttons(view)["العربية"].callback(itx)
        assert view.section == "home" and not view.english
        assert all(set(call.kwargs) == {"view", "allowed_mentions"} for call in itx.response.edit_message.await_args_list)
        view.stop()
    asyncio.run(run())


def test_interaction_ownership_and_permission_change():
    async def run():
        view = HelpCenter(bot([command("say")]), guild(), member(True), "mod")
        assert "/say" in body(view)
        itx = SimpleNamespace(response=AsyncMock(), guild=guild(), user=SimpleNamespace(id=99))
        assert not await view.interaction_check(itx)
        assert itx.response.send_message.await_args.kwargs["ephemeral"]
        itx.user = member()
        assert await view.interaction_check(itx)
        await view.update(itx)
        assert view.section == "home" and "/say" not in body(view)
        assert all(opt.value != "mod" for opt in select(view).options)
        view.stop()
    asyncio.run(run())


def test_no_commands_or_latency_in_dm():
    async def run():
        client = bot([])
        client.latency = float("nan")
        view = HelpCenter(client, None, member())
        assert "ما فيه أوامر" in body(view) and "nan" not in body(view)
        assert not any(isinstance(child, discord.ui.Select) for child in view.walk_children())
        view.stop()
    asyncio.run(run())


def test_large_command_pages_fit_discord_limit(monkeypatch):
    async def run():
        items = [command(f"test_{index}", "a" * 100) for index in range(7)]
        monkeypatch.setattr("cogs.help_center.command_usage", lambda cmd: f"/{cmd.name} " + "x" * 900)
        view = HelpCenter(bot(items), guild(), member(), "other")
        pages = []
        while True:
            assert view.content_length() <= 4000
            pages.append(body(view))
            if buttons(view)["التالي"].disabled:
                break
            await buttons(view)["التالي"].callback(SimpleNamespace(response=AsyncMock()))
        assert len(pages) == 3
        assert all("".join(pages).count(f"/{item.name} ") == 1 for item in items)
        view.stop()
    asyncio.run(run())


def test_slash_help_sends_only_private_layout():
    from cogs.utilities import Utilities
    from interaction_runtime import command_manages_response

    async def run():
        cog = SimpleNamespace(bot=bot([command("ping")]), help_icons={})
        itx = SimpleNamespace(guild=guild(), user=member(), response=AsyncMock())
        assert command_manages_response(Utilities.help_command)
        await Utilities.help_command.callback(cog, itx, "server")
        response = itx.response.send_message.await_args
        assert not response.args and "embed" not in response.kwargs and response.kwargs["ephemeral"]
        view = response.kwargs["view"]
        assert "/ping" in body(view) and view.has_components_v2()
        view.stop()
    asyncio.run(run())


def test_legacy_category_and_arabic_labels():
    assert resolve_section(" MOD ") == "mod"
    assert resolve_section("الألعاب والترفيه") is None
    assert resolve_section("نبذة") == "about"
    assert resolve_section("invalid") is None


def test_gold_help_emojis_are_discord_ready():
    from PIL import Image
    from cogs.help_center import EMOJI_DIR, SECTIONS

    expected = set(SECTIONS) | {
        "crown", "about", "calendar", "dashboard", "support", "invite",
        "globe", "latency", "prev", "home", "next",
    }
    files = list(EMOJI_DIR.glob("prime_*.png"))
    assert {path.stem.removeprefix("prime_") for path in files} == expected
    for path in files:
        assert path.stat().st_size < 256 * 1024
        with Image.open(path) as image:
            assert image.size == (128, 128) and image.mode == "RGBA"
            assert image.getbbox() and not set(image.getbbox()).intersection({0, 128})


def test_application_emojis_opt_in_and_no_duplicates(monkeypatch):
    from cogs.help_center import load_help_emojis

    async def run():
        existing = discord.PartialEmoji(name="prime_server", id=123456789012345678)
        client = bot([command("ping")])
        client.fetch_application_emojis = AsyncMock(return_value=[existing])
        client.create_application_emoji = AsyncMock()
        monkeypatch.delenv("PRIME_INSTALL_HELP_EMOJIS", raising=False)
        icons = await load_help_emojis(client)
        client.create_application_emoji.assert_not_awaited()
        view = HelpCenter(client, guild(), member(), icons=icons)
        assert select(view).options[0].emoji.id == existing.id
        assert select(view).options[-1].emoji.name == "🏰"
        assert "👑" in body(view)
        view.stop()

        monkeypatch.setenv("PRIME_INSTALL_HELP_EMOJIS", "1")
        client.create_application_emoji.side_effect = lambda name, image: discord.PartialEmoji(
            name=name, id=234567890123456789
        )
        installed = await load_help_emojis(client)
        assert len(installed) == 25 and client.create_application_emoji.await_count == 24
        assert installed["server"] == str(existing)
        view = HelpCenter(client, guild(), member(), icons=installed)
        assert installed["crown"] in body(view)
        assert buttons(view)["لوحة التحكم"].emoji.name == "prime_dashboard"
        assert select(view).options[-1].emoji.name == "prime_about"
        view.stop()

        client.fetch_application_emojis.side_effect = discord.DiscordException("offline")
        assert await load_help_emojis(client) == {}
        assert client.create_application_emoji.await_count == 24

    asyncio.run(run())


def test_dashboard_link_tracks_current_host_without_retired_fallback(monkeypatch):
    from cogs.help_center import current_dashboard_url
    for key in ("RENDER_EXTERNAL_URL", "RENDER_EXTERNAL_HOSTNAME", "RAILWAY_PUBLIC_DOMAIN",
                "DASHBOARD_PUBLIC_URL", "DASHBOARD_BASE_URL", "DASHBOARD_BASE_PATH",
                "REDIRECT_URI", "PUBLIC_URL"):
        monkeypatch.delenv(key, raising=False)
    assert current_dashboard_url() is None
    monkeypatch.setenv("DASHBOARD_BASE_URL", "https://prime-panel.discloud.app")
    assert current_dashboard_url() is None
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://current.onrender.com")
    assert current_dashboard_url() == "https://current.onrender.com/dashboard"
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://migrated.onrender.com/")
    assert current_dashboard_url() == "https://migrated.onrender.com/dashboard"
    monkeypatch.delenv("RENDER_EXTERNAL_URL")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "new-app.up.railway.app")
    assert current_dashboard_url() == "https://new-app.up.railway.app/dashboard"
