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
