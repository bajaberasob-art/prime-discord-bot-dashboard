import asyncio
from types import SimpleNamespace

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
    group = app_commands.Group(name="game", description="Games")
    game_list = command("list")
    group.add_command(game_list)
    memory = app_commands.Group(name="memory", description="Memory")
    private_list = command("list")
    memory.add_command(private_list)
    client = bot([group, game_list, memory, private_list, command("help"), command("unknown")])
    public = visible_sections(client, guild(), member())
    assert [item.qualified_name for item in public["games"]] == ["game list"]
    assert "ai" not in public
    assert [item.qualified_name for item in public["other"]] == ["unknown"]
    admin = visible_sections(client, guild(), member(True))
    assert [item.qualified_name for item in admin["ai"]] == ["memory list"]
    assert command_usage(game_list) == "/game list <target> [count]"


def test_guild_registration_overrides_global_root():
    global_command = command("ping")
    replacement = command("ping", "local description")
    client = bot([global_command], [replacement])
    assert visible_sections(client, guild(), member())["server"] == [replacement]


def test_help_render_navigation_and_data(monkeypatch):
    monkeypatch.setenv("DASHBOARD_BASE_URL", "https://dashboard.example.com")
    monkeypatch.setenv("HELP_SUPPORT_URL", "https://discord.gg/example")
    monkeypatch.setenv("HELP_INVITE_URL", "javascript:invalid")
    async def run():
        client = bot([command(f"test_{index}") for index in range(PAGE_SIZE + 1)])
        view = HelpCenter(client, guild(), member())
        home = view.render()
        assert home.title.startswith("AIGES")
        assert any(field.value == "**123**" for field in home.fields)
        assert len(view.category_select.options) == 3
        assert {child.url for child in view.children if isinstance(child, discord.ui.Button) and child.url} == {
            "https://dashboard.example.com", "https://discord.gg/example",
        }
        view.section = "other"
        assert len(view.render().fields) == PAGE_SIZE
        assert not view.next_page.disabled
        view.page += 1
        assert len(view.render().fields) == 1
        assert view.next_page.disabled
        view.section = "about"
        about = view.render()
        assert "PRIME TEAM" in about.title
        assert about.description == "مجتمع اللاعبين"
        view.stop()
    asyncio.run(run())


def test_legacy_category_and_arabic_labels():
    assert resolve_section(" MOD ") == "mod"
    assert resolve_section("الألعاب والترفيه") == "games"
    assert resolve_section("نبذة") == "about"
    assert resolve_section("invalid") is None
