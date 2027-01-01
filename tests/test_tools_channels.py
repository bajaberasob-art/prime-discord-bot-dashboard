import ast
import unittest
from pathlib import Path

from cogs.command_meta import MASTER_COMMANDS_REGISTRY


def _command_names():
    tree = ast.parse(Path("cogs/tools_channels.py").read_text())
    names = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if not (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr == "command"
            ):
                continue
            for keyword in decorator.keywords:
                if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                    names.append(keyword.value.value)
    return names


class ToolsChannelsTests(unittest.TestCase):
    def test_step_five_commands_are_unique_and_have_metadata(self):
        names = _command_names()
        self.assertEqual(len(names), 43)
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(set(names).issubset(MASTER_COMMANDS_REGISTRY))

    def test_step_five_groups_are_present_in_routed_command_tree(self):
        source = Path("routed_command_tree.py").read_text()
        self.assertIn('"ToolsChannelsCog"', source)
        self.assertIn('"security_report"', source)
        self.assertIn('"steal_sticker"', source)

    def test_website_is_a_grouped_embed_only_command(self):
        from routed_command_tree import SLASH_COMMAND_GROUPS
        self.assertIn("website", SLASH_COMMAND_GROUPS["ToolsChannelsCog"]["tools"])
        self.assertLessEqual(len(SLASH_COMMAND_GROUPS["ToolsChannelsCog"]["tools"]), 25)


class WebsiteShareTests(unittest.IsolatedAsyncioTestCase):
    async def test_sends_only_clickable_card(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from cogs.tools_channels import ToolsChannelsCog

        for deferred in (False, True):
            with self.subTest(deferred=deferred):
                interaction = SimpleNamespace(
                    response=SimpleNamespace(is_done=Mock(return_value=deferred), send_message=AsyncMock()),
                    followup=SimpleNamespace(send=AsyncMock()),
                )
                with patch("web_server._public_share_base", return_value="https://aiges.example/"), \
                     patch("cogs.tools_channels.set_command_outcome"):
                    await ToolsChannelsCog.website.callback(None, interaction)
                send = interaction.followup.send if deferred else interaction.response.send_message
                send.assert_awaited_once()
                payload = send.await_args.kwargs
                self.assertNotIn("content", payload)
                self.assertFalse(payload["ephemeral"])
                self.assertEqual(payload["embed"].url, "https://aiges.example/")
                self.assertEqual(payload["embed"].image.url, "https://aiges.example/static/aiges-share-v1.png")
