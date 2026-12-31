"""P1 regression coverage for state, ACL filtering and single dispatch."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from prime_p1_local import LocalIntent, parse_local_intent
from prime_p1_router import P1Router, SessionStore, continuation, knowledge_answer, topic_for

A = "123456789012345678"
G = 123456789012345678
C = 223456789012345678
M = 323456789012345678


class SessionTests(unittest.TestCase):
    def test_scope_and_expiry(self):
        clock = Mock(return_value=10)
        store = SessionStore(clock)
        plan = LocalIntent("clarify", "timeout", A)
        store.put((1, 2, 3), plan, 99)
        self.assertIsNone(store.get((1, 2, 4)))
        self.assertIsNone(store.get((1, 3, 3)))
        self.assertIsNone(store.get((2, 2, 3)))
        self.assertEqual(store.get((1, 2, 3)).plan, plan)
        clock.return_value = 131
        self.assertIsNone(store.get((1, 2, 3)))

    def test_continuation_exact_slots(self):
        pending = LocalIntent("clarify", "timeout", A)
        result = continuation(pending, "عشر دقايق")
        self.assertEqual((result.command, result.arguments), ("timeout", A + " 10"))
        self.assertNotEqual(continuation(pending, "عشر دقايق وقفل الشات").status, "ready")
        self.assertEqual(continuation(pending, "الغاء").status, "blocked")
        result = continuation(LocalIntent("clarify", "clear"), "٢٠ رسالة")
        self.assertEqual((result.command, result.arguments, result.confirm), ("clear", "20", True))

    def test_dialect_knowledge(self):
        for phrase, topic in (("وين أقدم؟", "applications"), ("كيف افتح تكت؟", "tickets"),
                              ("متى الفعاليات؟", "events"), ("وش القوانين؟", "rules")):
            with self.subTest(phrase=phrase):
                self.assertEqual(topic_for(phrase), topic)


class RouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.utilities = NS(_claim_message_dispatch=Mock(return_value=True))
        self.bot = NS(get_cog=Mock(return_value=self.utilities))
        self.router = P1Router(self.bot)
        guild = NS(id=G)
        actor = NS(id=int(A), bot=False)
        self.message = NS(guild=guild, author=actor, channel=NS(id=C, mention="#chat"),
                          id=M, reply=AsyncMock(return_value=NS(id=7)), attachments=[], stickers=[])

    async def test_unaddressed_command_never_runs(self):
        with patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            self.assertFalse(await self.router.handle(self.message, "قفل الشات",
                             addressed=False, explicit_p1=False, referenced=None))
            execute.assert_not_awaited()
            self.message.reply.assert_not_awaited()

    async def test_pending_count_not_executed_without_confirmation(self):
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch.object(self.router, "_authorize", new_callable=AsyncMock), \
             patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            self.assertTrue(await self.router.handle(self.message, "نظف المحادثة",
                            addressed=True, explicit_p1=True, referenced=None))
            self.assertTrue(self.router.accepts_followup(self.message, "20 رسالة"))
            self.assertFalse(self.router.accepts_followup(self.message, "عادي عندي 20 رسالة"))
            self.assertTrue(await self.router.handle(self.message, "20 رسالة",
                            addressed=False, explicit_p1=False, referenced=None))
            self.assertIsNotNone(self.message.reply.await_args.kwargs.get("view"))
            execute.assert_not_awaited()

    async def test_addressed_help_without_wake_uses_local_path(self):
        self.message.guild.fetch_member = AsyncMock(return_value=NS(send=AsyncMock()))
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.knowledge_answer", new_callable=AsyncMock, return_value="استخدم /timeout") as lookup:
            self.assertTrue(await self.router.handle(self.message, "كيف اعطي تايم", addressed=True, explicit_p1=False, referenced=None))
            lookup.assert_awaited_once()
            self.message.guild.fetch_member.return_value.send.assert_not_awaited()
            self.assertEqual(self.message.reply.await_args.args[0], "استخدم /timeout")
            self.assertIsNone(self.message.reply.await_args.kwargs.get("view"))

    async def test_neural_reply_stays_local_when_model_unavailable(self):
        self.message.guild.fetch_member = AsyncMock(return_value=NS(send=AsyncMock()))
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.knowledge_answer", new_callable=AsyncMock, return_value=None), \
             patch("prime_p1_router.prime_ai_control.get_control_settings", new_callable=AsyncMock, return_value={"config": {"natural_commands": {"local_neural": True}}}), \
             patch("prime_p1_neural.answer", new_callable=AsyncMock, return_value=None) as neural, \
             patch("prime_p1_presentation.isolated_general_answer", new_callable=AsyncMock) as fallback:
            self.assertTrue(await self.router.handle(self.message, "باقي", addressed=True, explicit_p1=False, referenced=None, local_settings={"local_neural": True}))
            neural.assert_awaited_once()
            fallback.assert_not_awaited()

    async def test_inferred_action_requires_confirmation(self):
        from prime_p1_semantic import Interpretation
        plan = LocalIntent("ready", "clear", "20", confirm=True)
        config = {"natural_commands": {"local_neural": True}}
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.prime_ai_control.get_control_settings", new_callable=AsyncMock, return_value={"config":config}), \
             patch("prime_p1_semantic.interpret", new_callable=AsyncMock, return_value=Interpretation(plan=plan)), \
             patch.object(self.router, "_authorize", new_callable=AsyncMock), \
             patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            await self.router.handle(self.message, "شيل اخر عشرين من الكلام", addressed=True, explicit_p1=True, referenced=None, local_settings=config["natural_commands"])
            view = self.message.reply.await_args.kwargs["view"]
            self.assertEqual(view.plan.arguments, "20")
            execute.assert_not_awaited()
            view.stop()

    async def test_public_chat_never_publishes_verified_knowledge(self):
        from prime_p1_semantic import Interpretation
        actor = NS(id=int(A), send=AsyncMock())
        self.message.guild.fetch_member = AsyncMock(return_value=actor)
        config = {"natural_commands": {"local_neural": True, "local_public_chat": True}}
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.prime_ai_control.get_control_settings", new_callable=AsyncMock, return_value={"config":config}), \
             patch("prime_p1_semantic.interpret", new_callable=AsyncMock, return_value=Interpretation(text="هلا")), \
             patch("prime_p1_router.knowledge_answer", new_callable=AsyncMock, return_value="private verified data"):
            await self.router.handle(self.message, "معلومة عامة", addressed=True, explicit_p1=True, referenced=None, local_settings=config["natural_commands"])
            actor.send.assert_not_awaited()
            self.assertNotIn("private verified data", self.message.reply.await_args.args[0])
            self.assertIsNotNone(self.message.reply.await_args.kwargs.get("view"))

    async def test_duplicate_claim(self):
        self.utilities._claim_message_dispatch.return_value = False
        with patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            self.assertTrue(await self.router.handle(self.message, "قفل الشات",
                            addressed=True, explicit_p1=True, referenced=None))
            execute.assert_not_awaited()
            self.message.reply.assert_not_awaited()

    async def test_denial_does_not_dispatch(self):
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch.object(self.router, "_authorize", new_callable=AsyncMock,
                          side_effect=PermissionError("denied")), \
             patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            self.assertTrue(await self.router.handle(self.message, "قفل الشات",
                            addressed=True, explicit_p1=True, referenced=None))
            execute.assert_not_awaited()
            self.message.reply.assert_awaited_once()

    async def test_local_knowledge_never_calls_external_provider(self):
        self.message.guild.fetch_member = AsyncMock(return_value=NS(id=int(A), send=AsyncMock()))
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.knowledge_answer", new_callable=AsyncMock, return_value="local result"), \
             patch("prime_p1_router.prime_ai_service.generate_response", new_callable=AsyncMock) as provider:
            self.assertTrue(await self.router.handle(self.message, "وين أقدم؟",
                            addressed=True, explicit_p1=True, referenced=None))
            provider.assert_not_awaited()
            self.message.guild.fetch_member.return_value.send.assert_not_awaited()
            self.assertIn("عرضها", self.message.reply.await_args.args[0])


    async def test_context_repeat_requires_explicit_target_and_confirmation(self):
        self.router.action_context.put(self.router.key(self.message), LocalIntent("ready", "timeout", A + " 10"), M)
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch.object(self.router, "_authorize", new_callable=AsyncMock), \
             patch.object(self.router, "execute", new_callable=AsyncMock) as execute:
            await self.router.handle(self.message, "سو له نفس الشي", addressed=True, explicit_p1=True, referenced=None)
            self.assertIsNone(self.message.reply.await_args.kwargs.get("view"))
            await self.router.handle(self.message, f"سو له نفس الشي <@{M}>", addressed=True, explicit_p1=True, referenced=None)
            view = self.message.reply.await_args.kwargs["view"]
            self.assertEqual(view.plan.arguments, str(M) + " 10")
            execute.assert_not_awaited()
            view.stop()

    async def test_read_context_refreshes_canonical_topic_not_stored_answer(self):
        self.message.guild.fetch_member = AsyncMock(return_value=NS(id=int(A), send=AsyncMock()))
        with patch("prime_p1_router.prime_ai_service.allow_request", return_value=0), \
             patch("prime_p1_router.knowledge_answer", new_callable=AsyncMock, return_value="first") as answer:
            await self.router.handle(self.message, "وين أقدم؟", addressed=True, explicit_p1=True, referenced=None)
            answer.return_value = "updated"
            await self.router.handle(self.message, "وضح أكثر", addressed=True, explicit_p1=True, referenced=None)
            self.assertEqual(answer.await_args.args[2], "التقديم")
            self.message.guild.fetch_member.return_value.send.assert_not_awaited()
            self.assertIn("عرضها", self.message.reply.await_args.args[0])
            self.assertFalse(await self.router.handle(self.message, "وضح أكثر", addressed=False, explicit_p1=False, referenced=None))


class KnowledgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_cross_guild_deleted_sources_are_not_ranked(self):
        source = {"source_id": 1, "title": "رتب", "enabled": True,
                  "source_url": f"https://discord.com/channels/{G}/{C}/{M}"}
        cross = dict(source, source_id=2,
                     source_url=f"https://discord.com/channels/{G+1}/{C}/{M}")
        guild = NS(id=G, fetch_member=AsyncMock(return_value=NS(id=int(A))))
        actor = NS(id=int(A))
        with patch("prime_p1_router.prime_ai_knowledge.list_sources", new_callable=AsyncMock,
                   return_value=[cross, source]), \
             patch("prime_p1_router._live_message", new_callable=AsyncMock, return_value=None) as live, \
             patch("prime_p1_router.prime_ai_knowledge.rank_sources", return_value=[]) as rank:
            result = await knowledge_answer(guild, actor, "وش رتب الأعضاء؟")
            self.assertIn("ما عندي", result)
            live.assert_awaited_once()
            self.assertEqual(rank.call_args.args[1], [])

    async def test_live_content_not_stale_copy(self):
        source = {"source_id": 1, "title": "رتب", "enabled": True, "excerpt": "STALE",
                  "source_url": f"https://discord.com/channels/{G}/{C}/{M}"}
        msg = NS(id=M, channel=NS(id=C), content="رتب السيرفر الجديدة",
                 jump_url=source["source_url"])
        guild = NS(id=G, fetch_member=AsyncMock(return_value=NS(id=int(A))))
        with patch("prime_p1_router.prime_ai_knowledge.list_sources", new_callable=AsyncMock,
                   return_value=[source]), \
             patch("prime_p1_router._live_message", new_callable=AsyncMock, return_value=msg):
            result = await knowledge_answer(guild, NS(id=int(A)), "وش رتب الأعضاء؟")
            self.assertIn("الجديدة", result)
            self.assertNotIn("STALE", result)


    async def test_application_status_is_scoped_to_requester(self):
        actor = NS(id=int(A))
        rows = [{"user_id": int(A), "form_name": "طلبي", "status": "approved"},
                {"user_id": 999, "form_name": "SECRET", "status": "pending"}]
        with patch("community_applications_store.list_community_applications",
                   new_callable=AsyncMock, return_value=rows) as load:
            answer = await knowledge_answer(NS(id=G), actor, "وش صار بتقديمي؟")
            self.assertIn("مقبول", answer)
            self.assertNotIn("SECRET", answer)
            self.assertEqual(load.await_args.kwargs["user_id"], int(A))
            self.assertEqual(load.await_args.args[0], G)

    async def test_taught_exact_question_uses_authorized_live_source(self):
        source = {"source_id": 1, "title": "متى الاجتماع|وين الاجتماع", "enabled": True,
                  "source_url": f"https://discord.com/channels/{G}/{C}/{M}"}
        msg = NS(id=M, channel=NS(id=C), content="موعد الاجتماع اليوم",
                 jump_url=source["source_url"])
        actor = NS(id=int(A))
        guild = NS(id=G, fetch_member=AsyncMock(return_value=actor))
        with patch("prime_p1_router.prime_ai_knowledge.list_sources", new_callable=AsyncMock,
                   return_value=[source]), \
             patch("prime_p1_router._live_message", new_callable=AsyncMock, return_value=msg):
            answer = await knowledge_answer(guild, actor, "وين الاجتماع؟")
            self.assertIn("موعد الاجتماع", answer)
