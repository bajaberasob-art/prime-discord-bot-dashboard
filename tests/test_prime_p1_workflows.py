"""Regression tests for opt-in P1 composites, reminders and knowledge backup."""
import os
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import database
import prime_ai_knowledge as knowledge
from prime_p1_local import parse_composite
from prime_p1_reminders import (parse_reminder, create_reminder, list_reminders,
                               cancel_reminder, claim_due)
from prime_p1_router import P1Router


class CompositeTests(unittest.IsolatedAsyncioTestCase):
    def test_composite_exact_grammar(self):
        plans = parse_composite("قفل الشات ثم نظف آخر ٢٠ رسالة", addressed=True)
        self.assertEqual([(p.command, p.arguments) for p in plans], [("lockdown", "true"), ("clear", "20")])
        self.assertIsNone(parse_composite("قفل الشات ثم نظف 20", addressed=False))
        self.assertEqual(parse_composite("قفل الشات ثم نظف 101", addressed=True), ())
        self.assertEqual(parse_composite("افتح الشات ثم نظف 20", addressed=True), ())
        self.assertEqual(parse_composite("قفل الشات ثم نظف 20 ثم افتح الشات", addressed=True), ())

    async def test_batch_stops_after_failure(self):
        router = P1Router(NS())
        message = NS(guild=NS(id=1), channel=NS(send=AsyncMock()), reply=AsyncMock())
        plans = parse_composite("قفل الشات ثم نظف 20", addressed=True)
        with patch.object(router, "authorize_batch", new_callable=AsyncMock), \
             patch("prime_p1_router.prime_ai_control.get_control_settings", new_callable=AsyncMock,
                   return_value={"config": {"natural_commands": {"local_composite": True}}}), \
             patch.object(router, "execute", new_callable=AsyncMock, return_value=False) as execute:
            await router.execute_batch(message, plans)
            execute.assert_awaited_once_with(message, plans[0])
        self.assertIn("0", message.channel.send.await_args.args[0])

    async def test_batch_stops_when_disabled_between_steps(self):
        router = P1Router(NS())
        message = NS(guild=NS(id=1), channel=NS(send=AsyncMock()), reply=AsyncMock())
        plans = parse_composite("قفل الشات ثم نظف 20", addressed=True)
        with patch.object(router, "authorize_batch", new_callable=AsyncMock), \
             patch("prime_p1_router.prime_ai_control.get_control_settings", new_callable=AsyncMock,
                   side_effect=[{"config": {"natural_commands": {"local_composite": True}}},
                                {"config": {"natural_commands": {"local_composite": False}}}]), \
             patch.object(router, "execute", new_callable=AsyncMock, return_value=True) as execute:
            await router.execute_batch(message, plans)
            execute.assert_awaited_once_with(message, plans[0])

    async def test_batch_preflight_denied(self):
        router = P1Router(NS())
        message = NS(reply=AsyncMock())
        plans = parse_composite("قفل الشات ثم نظف 20", addressed=True)
        with patch.object(router, "authorize_batch", new_callable=AsyncMock, side_effect=PermissionError), \
             patch.object(router, "execute", new_callable=AsyncMock) as execute:
            await router.execute_batch(message, plans)
            execute.assert_not_awaited()


class StorageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.old_name = database.DB_NAME
        database.DB_NAME = os.path.join(self.directory.name, "p1.sqlite3")

    async def asyncTearDown(self):
        database.DB_NAME = self.old_name
        self.directory.cleanup()

    def test_reminder_parsing(self):
        self.assertEqual(parse_reminder("ذكرني بعد ١٠ دقائق: مراجعة الطلبات"), ("create", 10, "مراجعة الطلبات"))
        self.assertEqual(parse_reminder("ذكرني بعد 2 ساعة: الاجتماع"), ("create", 120, "الاجتماع"))
        self.assertEqual(parse_reminder("ذكرني بعد 1 دقيقة: الاجتماع"), ("invalid",))
        self.assertEqual(parse_reminder("تذكيراتي"), ("list",))
        self.assertEqual(parse_reminder("الغي تذكير 14"), ("cancel", 14))
        self.assertIsNone(parse_reminder("اطرد العضو بعد ساعة"))

    async def test_reminder_scope_and_claim_once(self):
        rid, due = await create_reminder(1, 2, 3, 10, "first", now=1000)
        await create_reminder(2, 2, 3, 10, "other guild", now=1000)
        self.assertEqual(due, 1600)
        self.assertEqual(await list_reminders(1, 999), [])
        self.assertFalse(await cancel_reminder(2, 2, rid))
        self.assertFalse(await cancel_reminder(1, 999, rid))
        self.assertEqual(await claim_due(1, 1599), [])
        rows = await claim_due(1, 1600)
        self.assertEqual([row["body"] for row in rows], ["first"])
        self.assertEqual(await claim_due(1, 1601), [])
        self.assertEqual(len(await list_reminders(2, 2)), 1)

    async def test_reminder_cap(self):
        for i in range(5):
            await create_reminder(1, 2, 3, 10, str(i), now=1000)
        with self.assertRaises(ValueError):
            await create_reminder(1, 2, 3, 10, "extra", now=1000)

    async def test_knowledge_import_disabled_scoped_and_atomic(self):
        await knowledge.create_source(1, 2, "Rules", "First", enabled=True)
        await knowledge.create_source(2, 2, "Secret", "Other")
        bundle = await knowledge.export_sources(1)
        self.assertEqual([s["title"] for s in bundle["sources"]], ["Rules"])
        self.assertEqual(await knowledge.import_sources(3, 2, bundle), 1)
        imported = await knowledge.list_sources(3)
        self.assertEqual(len(imported), 1)
        self.assertFalse(imported[0]["enabled"])
        broken = {"format": "prime-knowledge-v1", "sources": bundle["sources"] + [{"title": "", "content": ""}]}
        with self.assertRaises(knowledge.KnowledgeBaseError):
            await knowledge.import_sources(3, 2, broken)
        self.assertEqual(len(await knowledge.list_sources(3)), 1)
