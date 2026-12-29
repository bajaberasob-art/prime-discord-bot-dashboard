import json
import os
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from prime_ai import agent_brain as brain
from prime_ai import providers


class TestDecisions(unittest.TestCase):
    def test_invalid_outputs_stop(self):
        for raw in ('{}', 'null', '[]', 'شرح {"route":"CHAT"}',
                    '{"route":"CHAT","route":"ACTION","tool":"ban_member"}',
                    '{"route":"ACTION","tool":"ban_member","user_id":"1"}',
                    '{"route":"CONTINUE","tool":"ban_member"}',
                    '{"route":"ACTION","tool":"delete_channel"}',
                    '{"route":"ACTION","tool":[]}', '{"route":"CANCEL"}',
                    '{"route":"CLARIFY","missing":"@everyone"}', "x" * 513):
            with self.subTest(raw=raw):
                self.assertIs(brain.parse_decision(raw, {"ban_member"}), brain.INVALID)

    def test_action_and_reply(self):
        d = brain.parse_decision('{"route":"ACTION","tool":"ban_member"}', {"ban_member"})
        self.assertEqual(d.route, "ACTION")
        self.assertIn("<@12>", brain.action_text(d, "احظر هذا", None, 12, 2000))
        self.assertIsNone(brain.action_text(d, "احظر <@34>", None, 12, 2000))
        self.assertIsNone(brain.action_text(d, "احظر هذا", None, 12, 4))

    def test_continue_only_uses_explicit_pending(self):
        d = brain.parse_decision('{"route":"CONTINUE","tool":"timeout_member"}',
                                 {"timeout_member"}, pending=True)
        self.assertIsNone(brain.action_text(d, "10m", None, None, 2000))
        self.assertIn("10m", brain.action_text(d, "10m", "تايم <@42>", None, 2000))

    def test_clarification_preserves_reply(self):
        d = brain.parse_decision('{"route":"CLARIFY","missing":"duration"}', {})
        self.assertIn("المدة", d.question)
        self.assertIn("<@42>", brain.action_text(d, "اسكته", None, 42, 1500))


class TestRouting(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.generate = AsyncMock(return_value='{"route":"CHAT"}')
        self.msg = NS(guild=NS(id=1), channel=NS(id=2), author=NS(id=3, roles=[NS(id=4)]))

    async def route(self, text, pending=None, **options):
        return await brain.decide(self.generate, None, self.msg, text, tools={},
                                  history=[{"role":"user","content":str(i)} for i in range(10)],
                                  pending=pending, **options)

    async def test_chat_keeps_identity_and_bounded_history(self):
        result = await self.route("هلا", pending="احظر فلان")
        self.assertEqual(result.route, "CHAT")
        args, kw = self.generate.await_args
        self.assertEqual(args[1:4], (1, 3, 2))
        self.assertEqual(kw["role_ids"], [4])
        self.assertTrue(kw["agent_routing"])
        self.assertFalse(kw["include_memories"])
        # The router deliberately retains eight recent same-user messages.
        # Verify both the bound and chronological truncation, not just the size.
        self.assertEqual(json.loads(args[4])["recent"], [["user", str(i)] for i in range(2, 10)])

    async def test_cancel_and_negation_do_not_need_provider(self):
        self.assertEqual((await self.route("إلغاء", "اطرد")).route, "CANCEL")
        self.assertEqual((await self.route("لا تحظره", negated=True)).route, "CHAT")
        self.generate.assert_not_awaited()

    async def test_timeout_never_retries_an_action(self):
        self.generate.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            await self.route("احظر هذا")
        self.generate.assert_awaited_once()

    async def test_fallback_without_network(self):
        primary = AsyncMock(side_effect=providers.AIProviderUnavailable("busy"))
        secondary = AsyncMock(return_value=('{"route":"CHAT"}', 15))
        with patch.dict(os.environ, {"GROQ_API_KEY":"test", "OPENROUTER_API_KEY":"test"}, clear=True), \
                patch.object(providers.GroqProvider, "complete", primary), \
                patch.object(providers.OpenRouterFreeProvider, "complete", secondary):
            result = await providers.request_with_gemini_openrouter_fallback(
                None, {"messages":[]}, timeout_seconds=5, retry_count=0,
                logger=Mock(), allow_fallback=True,
            )
        self.assertEqual(result[2], "OpenRouter Free")
        self.assertEqual(brain.parse_decision(result[0], {}).route, "CHAT")
        primary.assert_awaited_once()
        secondary.assert_awaited_once()
