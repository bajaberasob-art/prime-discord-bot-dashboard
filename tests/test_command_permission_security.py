"""Regression coverage for sensitive command permissions and quote isolation."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from cogs.tools_channels import ToolsChannelsCog


class CommandPermissionSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_quote_denies_unreadable_source_before_fetch(self):
        channel = SimpleNamespace(
            permissions_for=lambda actor: discord.Permissions.none(),
            fetch_message=AsyncMock(),
        )
        self.assertFalse(await ToolsChannelsCog._may_read_quote_source(SimpleNamespace(id=42), channel))
        channel.fetch_message.assert_not_awaited()

    async def test_quote_requires_history_permission(self):
        channel = SimpleNamespace(
            permissions_for=lambda actor: discord.Permissions(view_channel=True),
            fetch_message=AsyncMock(),
        )
        self.assertFalse(await ToolsChannelsCog._may_read_quote_source(SimpleNamespace(id=42), channel))

    async def test_quote_accepts_readable_source(self):
        channel = SimpleNamespace(
            permissions_for=lambda actor: discord.Permissions(view_channel=True, read_message_history=True),
            fetch_message=AsyncMock(),
        )
        self.assertTrue(await ToolsChannelsCog._may_read_quote_source(SimpleNamespace(id=42), channel))

    async def test_cross_channel_quote_is_private_and_audit_excludes_content(self):
        cog = ToolsChannelsCog(SimpleNamespace())
        source = SimpleNamespace(
            permissions_for=lambda actor: discord.Permissions(view_channel=True, read_message_history=True),
            fetch_message=AsyncMock(return_value=SimpleNamespace(
                author=SimpleNamespace(mention="<@42>"), content="private source content",
                jump_url="https://discord.com/channels/1/2/3",
            )),
        )
        interaction = SimpleNamespace(guild=SimpleNamespace(id=1, get_channel=lambda ident: source),
                                      user=SimpleNamespace(id=42), channel_id=4)
        cog._reply = AsyncMock()
        await ToolsChannelsCog.quote.callback(cog, interaction, "https://discord.com/channels/1/2/3")
        cog._reply.assert_awaited_once()
        self.assertTrue(cog._reply.await_args.kwargs["ephemeral"])
        self.assertNotIn("private source content", cog._reply.await_args.kwargs["audit_text"])

    async def test_deleted_and_edited_message_commands_require_moderator_permission(self):
        for command in (ToolsChannelsCog.snipe, ToolsChannelsCog.editsnipe):
            interaction = SimpleNamespace(permissions=discord.Permissions.none())
            denied = False
            for check in command.checks:
                try:
                    await check(interaction)
                except discord.app_commands.MissingPermissions:
                    denied = True
                    break
            self.assertTrue(denied, command.name)

    async def test_management_commands_have_administrator_visibility_and_runtime_gate(self):
        from types import SimpleNamespace
        from discord import app_commands
        from server_command_access import can_use, restrict_visibility

        async def callback(interaction):
            pass

        group = app_commands.Group(name="channels", description="Channel management")
        rename = app_commands.Command(name="rename_channel",description="Rename channel",callback=callback)
        group.add_command(rename)
        wallet = app_commands.Command(name="wallet",description="Wallet",callback=callback)
        summon = app_commands.Command(name="summon",description="Summon",callback=callback)
        restrict_visibility(SimpleNamespace(walk_commands=lambda:[group,rename,wallet,summon]))
        self.assertTrue(group.default_permissions.administrator)
        self.assertTrue(summon.default_permissions.administrator)
        self.assertIsNone(wallet.default_permissions)
        guild = SimpleNamespace(owner_id=5)
        member = SimpleNamespace(id=10,guild_permissions=discord.Permissions(manage_channels=True))
        self.assertFalse(can_use(rename,guild,member))
        self.assertFalse(can_use(summon,guild,member))
        self.assertTrue(can_use(wallet,guild,member))
        member.guild_permissions = discord.Permissions(administrator=True)
        self.assertTrue(can_use(rename,guild,member))
