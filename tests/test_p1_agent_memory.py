"""Exercise real on-disk SQLite, with a fresh connection on every operation."""
import importlib.util
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import aiosqlite

from prime_ai.agent_brain import action_text, parse_decision


class TestAgentMemory(unittest.IsolatedAsyncioTestCase):
    def reopen(self):
        spec = importlib.util.spec_from_file_location(
            "isolated_persistence", Path(__file__).resolve().parents[1] / "prime_ai_persistence.py"
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"database": SimpleNamespace(connect=self.connect)}):
            spec.loader.exec_module(module)
        return module

    @asynccontextmanager
    async def connect(self, factory=None):
        async with aiosqlite.connect(self.file) as db:
            db.row_factory = factory
            yield db

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "test.db"
        self.p = self.reopen()
        async with self.connect() as db:
            await db.execute("""CREATE TABLE prime_ai_conversation_turns(
                turn_key TEXT PRIMARY KEY, guild_id INTEGER, channel_id INTEGER,
                thread_id INTEGER, user_id INTEGER, topic_key TEXT, user_message_id INTEGER,
                assistant_message_id INTEGER, reference_message_id INTEGER,
                mentioned_user_ids_json TEXT, user_content TEXT, assistant_content TEXT,
                created_at TEXT, expires_at TEXT)""")
            await db.commit()

    async def add(self, mid, key=(1, 2, 3), topic="general", text="hello", days=7):
        return await self.p.record_turn(
            turn_key=str(mid), guild_id=key[0], channel_id=key[1], user_id=key[2],
            topic_key=topic, user_content=text, assistant_content=str(mid),
            assistant_message_id=mid, retention_days=days,
        )

    async def test_restart_and_follow_up(self):
        await self.add(40, topic="games and events", text="بطولة الجمعة")
        fresh = self.reopen()
        for text in ("خليها السبت", "نفس اللي قبل", "عدله", "هو", "هذه", "كملها"):
            self.assertTrue(fresh.is_follow_up(text))
        topic = await fresh.resolve_topic_key(1, 2, 3, "general", allow_inherit=True)
        self.assertEqual(topic, "games and events")
        self.assertEqual((await fresh.load_turns(1, 2, 3, topic))[0]["content"], "بطولة الجمعة")
        self.assertEqual(await fresh.resolve_topic_key(1, 2, 3, "design", allow_inherit=True), "design")

    async def test_reply_does_not_receive_later_edits(self):
        await self.add(40, topic="design")
        await self.add(41, topic="design")
        await self.add(42, topic="discord roles")
        self.assertEqual(await self.p.resolve_topic_key(1, 2, 3, "discord roles", 40), "design")
        turns = await self.p.load_turns(1, 2, 3, reference_message_id=40)
        self.assertEqual([t["content"] for t in turns], ["hello", "40"])

    async def test_isolation_and_missing_reference(self):
        await self.add(10)
        for n, key in enumerate(((9, 2, 3), (1, 9, 3), (1, 2, 9)), 20):
            await self.add(n, key)
            self.assertEqual(await self.p.load_turns(*key, reference_message_id=10), [])
            self.assertEqual(await self.p.load_turns(1, 2, 3, reference_message_id=n), [])
        self.assertEqual(await self.p.load_turns(1, 2, 3, reference_message_id=99), [])

    async def test_channel_clear_is_scoped(self):
        for n, key in enumerate(((1, 2, 3), (1, 4, 3), (1, 2, 5), (9, 2, 3)), 30):
            await self.add(n, key)
        self.assertEqual(await self.p.forget_conversation_user(1, 3, 2), 1)
        self.assertEqual(await self.p.load_turns(1, 2, 3), [])
        for key in ((1, 4, 3), (1, 2, 5), (9, 2, 3)):
            self.assertEqual(len(await self.p.load_turns(*key)), 2)

    async def test_social_statistics_and_own_topic_delete(self):
        await self.add(101, topic="public_chat", text="my own")
        await self.add(102, key=(1, 2, 4), topic="public_chat", text="another member")
        await self.add(103, key=(1, 3, 3), topic="public_chat", text="other room")
        await self.add(104, topic="general", text="admin history")
        await self.add(105, key=(9, 2, 3), topic="public_chat", text="other guild")
        self.assertEqual(await self.p.public_social_stats(1, 2, 3),
            {"turns": 2, "members": 2, "own_turns": 1})
        self.assertEqual(await self.p.forget_public_social(1, 2, 3), 1)
        self.assertEqual(await self.p.load_turns(1, 2, 3, "public_chat"), [])
        self.assertEqual((await self.p.load_turns(1, 2, 3, "general"))[0]["content"], "admin history")
        self.assertEqual(await self.p.public_social_stats(1, 2, 3),
            {"turns": 1, "members": 1, "own_turns": 0})
        self.assertEqual(len(await self.p.load_turns(1, 3, 3, "public_chat")), 2)
        self.assertEqual(len(await self.p.load_turns(9, 2, 3, "public_chat")), 2)

    async def test_recall_older_relevant_turns_without_cross_scope_or_anchor_leak(self):
        await self.add(301, topic="public_chat", text="مشروع البرمجة في عدن")
        await self.add(302, key=(1, 2, 9), topic="public_chat", text="secret البرمجة")
        await self.add(303, topic="general", text="private البرمجة")
        for mid in range(310, 330):
            await self.add(mid, topic="public_chat", text="ordinary conversation")
        turns = await self.p.load_turns(1, 2, 3, "public_chat", limit=4, recall_query="البرمجه", recent_turns=2)
        content = [t["content"] for t in turns]
        self.assertIn("مشروع البرمجة في عدن", content)
        self.assertNotIn("secret البرمجة", content)
        self.assertNotIn("private البرمجة", content)
        self.assertIn("329", content)
        self.assertEqual(len(turns),8)
        anchor = await self.p.load_turns(1,2,3,"public_chat", reference_message_id=301, recall_query="ordinary")
        self.assertEqual([t["content"] for t in anchor], ["مشروع البرمجة في عدن", "301"])
        await self.p.forget_public_social(1,2,3)
        self.assertEqual(await self.p.load_turns(1,2,3,"public_chat",recall_query="البرمجة"), [])

    async def test_expiry_and_disabled_history(self):
        self.assertIsNone(await self.add(40, days=0))
        await self.add(41)
        self.assertEqual(await self.p.load_turns(1, 2, 3, limit=0), [])
        async with self.connect() as db:
            await db.execute("UPDATE prime_ai_conversation_turns SET expires_at='2000-01-01'")
            await db.commit()
        self.assertEqual(await self.p.load_turns(1, 2, 3, reference_message_id=41), [])
        self.assertEqual(await self.p.load_turns(1, 2, 3), [])

    async def test_redaction_and_window(self):
        await self.add(40)
        await self.add(41, text="password=privatevalue")
        turns = await self.p.load_turns(1, 2, 3, limit=1)
        self.assertEqual(len(turns), 2)
        self.assertNotIn("privatevalue", turns[0]["content"])


class TestPending(unittest.TestCase):
    def test_two_clarifications_preserve_original_target(self):
        raw = '{"route":"MORE","missing":"duration"}'
        self.assertEqual(parse_decision(raw, {}).route, "STOP")
        more = parse_decision(raw, {}, pending=True)
        pending = action_text(more, "<@42>", "اعطه تايم", None, 1500)
        finish = parse_decision('{"route":"CONTINUE","tool":"timeout_member"}',
                                {"timeout_member"}, pending=True)
        request = action_text(finish, "١٠ دقائق", pending, None, 1500)
        for part in ("اعطه تايم", "<@42>", "١٠ دقائق"):
            self.assertIn(part, request)
        self.assertIsNone(action_text(finish, "<@99>", pending, None, 1500))


class TestMemoryPolicy(unittest.TestCase):
    def policy(self, config):
        spec = importlib.util.spec_from_file_location(
            "isolated_dialogue", Path(__file__).resolve().parents[1] / "prime_ai/dialogue.py"
        )
        module = importlib.util.module_from_spec(spec)
        dependencies = {name: SimpleNamespace() for name in (
            "prime_ai_intelligence", "prime_ai_persistence", "prime_ai_service"
        )}
        with patch.dict(sys.modules, {**dependencies, spec.name: module}):
            spec.loader.exec_module(module)
            return module.ConversationPolicy.from_config(config)

    def test_profile_switches(self):
        for key in ("enabled", "user_memory_enabled"):
            policy = self.policy({"memory": {key: False}})
            self.assertFalse(policy.read_profile or policy.write_profile)
        self.assertFalse(self.policy({"memory": {"creation_enabled": False}}).write_profile)
        self.assertFalse(self.policy({"memory": {"retrieval_enabled": False}}).read_profile)

    def test_history_bounds(self):
        self.assertEqual(self.policy({"context": {"max_messages": 99}}).messages, 30)
        self.assertEqual(self.policy({"context": {"max_messages": 7}}).messages, 6)
        self.assertEqual(self.policy({"retention": {"conversation_days": 0}}).retention_days, 0)
