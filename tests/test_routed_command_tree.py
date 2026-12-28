import unittest

import discord
from discord import app_commands

from routed_command_tree import RoutedCommandTree


def make_command(name: str):
    @app_commands.command(name=name, description="Test routed command")
    async def command(interaction: discord.Interaction) -> None:
        return None

    return command


class RoutedCommandTreeRollbackTests(unittest.TestCase):
    def setUp(self):
        self.client = discord.Client(intents=discord.Intents.none())
        self.client._active_cog_name = "ChatJailCog"
        self.tree = RoutedCommandTree(self.client)
        self.tree._slash_groups = {}

    def test_service_registration_stays_below_discord_limit(self):
        from routed_command_tree import SLASH_COMMAND_GROUPS
        self.client._active_cog_name = None
        for index in range(97):
            self.tree.add_command(make_command(f"existing_{index}"))
        for cog_name, group_name in (("Applications", "services"), ("SanctionsVoiceCog", "sanctions")):
            self.client._active_cog_name = cog_name
            names = SLASH_COMMAND_GROUPS[cog_name][group_name]
            for name in sorted(names):
                self.tree.add_command(make_command(name))
            self.assertEqual({item.name for item in self.tree.get_command(group_name).commands}, names)
        self.client._active_cog_name = "Applications"
        self.tree.add_command(make_command("apply"))
        self.assertEqual(len(self.tree.get_commands()), 100)

    def test_public_groups_remain_available_when_admin_commands_are_registered(self):
        from types import SimpleNamespace
        from discord import Permissions
        from routed_command_tree import MOVED_SLASH_PATHS
        from server_command_access import can_use, restrict_visibility

        commands_by_cog = {
            "Applications": ("service_search", "application_view"),
            "ToolsChannelsCog": ("ping", "channel_list", "snipe", "steal_emoji"),
            "Tournaments": ("bracket", "result"),
        }
        for cog, names in commands_by_cog.items():
            self.client._active_cog_name = cog
            for name in names:
                self.tree.add_command(make_command(name))
        restrict_visibility(self.tree)
        guild = SimpleNamespace(owner_id=10)
        member = SimpleNamespace(id=20, guild_permissions=Permissions.none())
        for root, name in (("tools", "ping"), ("tools", "channel_list"),
                           ("services", "service_search"), ("tournament", "bracket")):
            group = self.tree.get_command(root)
            self.assertIsNone(group.default_permissions)
            self.assertTrue(can_use(group.get_command(name), guild, member))
        group = self.tree.get_command("manage")
        self.assertTrue(group.default_permissions.administrator)
        for name in ("snipe", "steal_emoji", "result", "application_view"):
            self.assertFalse(can_use(group.get_command(name), guild, member))
        self.assertEqual(MOVED_SLASH_PATHS["services application_view"], "manage application_view")

    def test_guild_scoped_commands_are_not_routed_globally(self):
        guild = discord.Object(id=123456789012345678)
        single = make_command("clear_user")
        multiple = make_command("cleanup")
        decorated = app_commands.guilds(guild)(make_command("nuke"))
        self.tree.add_command(single, guild=guild)
        self.tree.add_command(multiple, guilds=[guild])
        self.tree.add_command(decorated)
        self.assertIsNone(self.tree.get_command("chat"))
        self.assertIs(self.tree.get_command("clear_user", guild=guild), single)
        self.assertIs(self.tree.get_command("cleanup", guild=guild), multiple)
        self.assertIs(self.tree.get_command("nuke", guild=guild), decorated)

    def test_explicit_global_registration_and_invalid_mixed_scope(self):
        command = make_command("clear_user")
        self.tree.add_command(command, guild=None)
        self.assertIs(self.tree.get_command("chat").get_command("clear_user"), command)
        with self.assertRaises(TypeError):
            self.tree.add_command(make_command("cleanup"), guild=None, guilds=[])
        self.assertIsNone(self.tree.get_command("chat").get_command("cleanup"))

    def test_remove_command_removes_nested_child_and_empty_group(self):
        command = make_command("clear_user")
        self.tree.add_command(command)

        self.assertIn("clear_user", [item.name for item in self.tree._slash_groups["chat"].commands])
        removed = self.tree.remove_command("clear_user")

        self.assertIs(removed, command)
        self.assertNotIn("chat", self.tree._slash_groups)
        self.assertIsNone(self.tree.get_command("chat"))

    def test_removing_one_child_preserves_other_group_commands(self):
        first = make_command("clear_user")
        second = make_command("cleanup")
        self.tree.add_command(first)
        self.tree.add_command(second)

        self.tree.remove_command("clear_user")

        group = self.tree._slash_groups["chat"]
        self.assertEqual([item.name for item in group.commands], ["cleanup"])
        self.assertIs(self.tree.get_command("chat"), group)

    def test_failed_load_orphan_is_purged_before_retry(self):
        stale_command = make_command("clear_user")
        self.tree.add_command(stale_command)

        self.tree.remove_cog_grouped_commands("ChatJailCog")
        self.assertNotIn("chat", self.tree._slash_groups)

        replacement = make_command("clear_user")
        self.tree.add_command(replacement)

        group = self.tree._slash_groups["chat"]
        self.assertEqual([item.name for item in group.commands], ["clear_user"])
        self.assertIs(self.tree.get_command("chat"), group)


if __name__ == "__main__":
    unittest.main()
