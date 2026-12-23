import asyncio
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from cogs.ai_tools import AITools
from prime_ai import agent_progress as ui
from prime_ai.agent_brain import Decision
import prime_ai_control as control


class ProgressTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = NS(id=123, edit=AsyncMock(), delete=AsyncMock())
        self.channel = NS(id=12, send=AsyncMock(), permissions_for=Mock(return_value=NS()))
        self.msg = NS(id=222, channel=self.channel, guild=NS(id=11, owner_id=13),
                      author=NS(id=13, bot=False, roles=[]), mentions=[], content="هلا",
                      reply=AsyncMock(return_value=self.sent))
        self.cfg = control.normalize_control_settings({})
        self.cfg["talk_channel"].update(enabled=True, channel_id="12", agent_routing=True)
        self.cfg["context"]["max_messages"] = 0
        self.cog = AITools(NS(user=NS(id=99), get_context=AsyncMock(return_value=NS(valid=False))))
        self.cog._runtime_policies = AsyncMock(return_value=(
            {"enabled": True, "allowed_channel_ids": []}, {"config": self.cfg}))
        self.cog.moderate_message = AsyncMock()
        self.cog._take_runtime_limits = AsyncMock(return_value=0)
        self.cog.services.handle = AsyncMock(return_value=False)
        self.enterContext(patch("prime_ai_runtime.access_allowed", return_value=(True, "")))
        self.enterContext(patch.object(control, "get_pending_action_context", AsyncMock(return_value=None)))

    async def test_staff_chat_edits_original_response_and_preserves_context_id(self):
        self.cog._agent_decision = AsyncMock(return_value=Decision("CHAT"))
        self.cog._generate_user_response = AsyncMock(return_value="هلا فيك")
        with patch("prime_ai_runtime.build_context", AsyncMock(return_value=({}, []))), \
                patch("prime_ai_runtime.detect_skill_request", return_value=None), \
                patch("prime_ai_persistence.set_assistant_message_id", AsyncMock()) as save:
            await self.cog.on_message(self.msg)
        self.msg.reply.assert_awaited_once()
        self.assertIn("أفكّر", self.msg.reply.await_args.kwargs["embed"].title)
        result = self.sent.edit.await_args.kwargs["embed"]
        self.assertIn("تم الرد", result.title)
        self.assertEqual(result.description, "هلا فيك")
        save.assert_awaited_once_with("222", 123)
        self.sent.delete.assert_not_awaited()

    async def test_denied_and_rate_limited_users_never_start_a_card(self):
        self.msg.guild.owner_id = 14
        await self.cog.on_message(self.msg)
        self.msg.guild.owner_id = 13
        self.cog._take_runtime_limits.return_value = 5
        await self.cog.on_message(self.msg)
        self.msg.reply.assert_not_awaited()

    async def test_approval_attaches_to_same_message_with_no_prompt_or_execution_claim(self):
        self.cog._register_persistent_view = Mock()
        with patch.object(control, "attach_operation_message", AsyncMock()) as attach:
            async with ui.StaffProgress(self.msg) as status:
                await self.cog._post_approval(self.msg.guild, self.msg.author, self.channel,
                                              {"operation_id": "op"}, "p1_agent", receipt=status)
        attach.assert_awaited_once_with("op", 123)
        self.channel.send.assert_not_awaited()
        kwargs = self.sent.edit.await_args.kwargs
        self.assertIn("بانتظار", kwargs["embed"].title)
        self.assertNotIn(self.msg.content, kwargs["embed"].description)
        self.assertTrue(kwargs["view"].children)

    async def test_timer_refresh_stops_before_final_edit(self):
        gate = asyncio.Event()
        original_sleep = asyncio.sleep
        async def tick(seconds):
            self.assertEqual(seconds, 5)
            if self.sent.edit.await_count:
                await gate.wait()
            await original_sleep(0)
        with patch.object(ui, "asyncio", NS(sleep=tick, create_task=asyncio.create_task, gather=asyncio.gather)):
            async with ui.StaffProgress(self.msg) as status:
                task = status.task
                await original_sleep(0)
                await original_sleep(0)
                self.assertIn("جاري العمل", self.sent.edit.await_args.kwargs["embed"].title)
                await status.finish("تم الرد", "جواب")
                self.assertTrue(task.done())
        self.assertEqual(self.sent.edit.await_count, 2)

    async def test_partial_execution_uses_step_status_only_and_real_elapsed_seconds(self):
        steps = [dict(tool="x", arguments={"content": "private"}) for _ in range(3)]
        with patch.object(ui, "time", NS(monotonic=Mock(side_effect=[100, 100, 157]))):
            async with ui.executing(self.sent, steps, {"x": {"name": "إرسال"}}):
                for step, state in zip(steps, ["SUCCESS", "FAILED", "SKIPPED"]):
                    step["status"] = state
        result = self.sent.edit.await_args.kwargs["embed"]
        self.assertIn("57 ث", result.title)
        self.assertIn("لم يكتمل", result.title)
        self.assertNotIn("private", result.description)
        for icon in ("✅", "⚠️", "⏭️"):
            self.assertIn(icon, result.description)
