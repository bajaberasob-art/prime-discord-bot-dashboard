import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from cogs.ai_tools import AITools
from prime_ai import admin_intent
from prime_ai.linked_commands import preflight_linked_action
from prime_ai.errors import AccessDenied
import prime_ai_control as control

CID = 222222222222222222
UID = 444444444444444444
RID = 555555555555555555


class IntakeFlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = NS(id=777, edit=AsyncMock(), delete=AsyncMock())
        self.channel = NS(id=CID, name="◇ 𝕎𝕖𝕝𝕔𝕠𝕞𝕖", type=NS(value=0), send=AsyncMock())
        self.author = NS(id=UID, name="leon", display_name="ليون", bot=False)
        self.role = NS(id=RID, name="𝕍𝕀ℙ")
        self.guild = NS(id=111111111111111111, owner_id=UID, channels=[self.channel],
                        roles=[self.role], members=[self.author], chunked=True)
        self.msg = NS(id=888, guild=self.guild, channel=self.channel, author=self.author,
                      reference=None, reply=AsyncMock(return_value=self.sent))
        self.cog = AITools(NS(user=NS(id=999)))
        self.cog._run_action_request = AsyncMock(return_value="نتيجة فعلية")
        self.config = control.normalize_control_settings({})

    async def test_local_request_produces_one_reviewed_plan_without_model(self):
        handled = await self.cog._local_admin_turn(self.msg, "سكر قناة Welcome", None,
                                                   self.config, None, 999)
        self.assertTrue(handled)
        self.cog._run_action_request.assert_awaited_once()
        args, kwargs = self.cog._run_action_request.await_args
        self.assertEqual(args[3], f"اقفل القناة <#{CID}>")
        self.assertEqual(kwargs["forced_tool"], "set_channel_mode")
        self.assertTrue(kwargs["require_review"])
        self.assertTrue(kwargs["preflight_linked"])
        self.assertEqual(kwargs["normalized_request"], args[3])
        self.msg.reply.assert_awaited_once()
        self.assertEqual(self.sent.edit.await_args.kwargs["embed"].description, "نتيجة فعلية")

    async def test_ambiguous_role_stores_then_resolves_only_the_missing_field(self):
        self.guild.roles.append(NS(id=666666666666666666, name="VIP"))
        with patch.object(control, "save_pending_action_context", AsyncMock()) as save, \
             patch.object(control, "clear_pending_action_context", AsyncMock()) as clear:
            self.assertTrue(await self.cog._local_admin_turn(
                self.msg, "عطي ليون رتبة VIP", None, self.config, None, 999))
            self.cog._run_action_request.assert_not_awaited()
            pending = save.await_args.args[3]
            self.assertTrue(pending.startswith(admin_intent.PENDING))
            self.assertTrue(await self.cog._local_admin_turn(
                self.msg, f"<@&{RID}>", pending, self.config, None, 999))
            clear.assert_awaited_once_with(self.guild.id, self.channel.id, self.author.id)
            self.cog._run_action_request.assert_awaited_once()
            self.assertEqual(self.cog._run_action_request.await_args.args[3], f"عط <@{UID}> رتبة <@&{RID}>")

    async def test_status_uses_only_requester_owned_operation(self):
        rows = [{"operation_id": "foreign", "request": "p1_agent:rename_channel", "user_id": 1,
                 "status": "SUCCESS", "steps": [{"status": "SUCCESS"}]},
                {"operation_id": "mine", "request": "p1_agent:rename_channel", "user_id": UID,
                 "status": "FAILED", "steps": [{"status": "FAILED", "error": "AccessDenied",
                                                 "error_detail": "protected_channel"}]}]
        with patch.object(control, "list_operations", AsyncMock(return_value=rows)):
            self.assertTrue(await self.cog._local_admin_turn(
                self.msg, "وش صار على آخر أمر؟", None, self.config, None, 999))
        self.cog._run_action_request.assert_not_awaited()
        text = self.msg.reply.await_args.args[0]
        self.assertIn("mine", text)
        self.assertNotIn("foreign", text)
        self.assertIn("محمي", text)


class PreflightTests(unittest.IsolatedAsyncioTestCase):
    async def test_preflight_checks_command_and_handler_without_dispatch(self):
        handler = AsyncMock()
        cog = NS(execute_timeout_command=handler)
        bot = NS(get_cog=lambda name: cog)
        step = {"tool": "timeout_member", "arguments": {"user_id": str(UID), "minutes": 10}}
        with patch("prime_ai.linked_commands.ensure_command_policy_binding", AsyncMock()) as policy:
            actual = await preflight_linked_action(bot, NS(id=1), NS(id=2), NS(id=3), step, {"targets": {}})
            self.assertIs(actual, cog)
            self.assertEqual(policy.await_args.args[-1], "timeout")
            handler.assert_not_awaited()
        bot.get_cog = lambda name: None
        with patch("prime_ai.linked_commands.ensure_command_policy_binding", AsyncMock()):
            with self.assertRaisesRegex(AccessDenied, "linked_command_handler_unavailable"):
                await preflight_linked_action(bot, NS(id=1), NS(id=2), NS(id=3), step, {"targets": {}})
