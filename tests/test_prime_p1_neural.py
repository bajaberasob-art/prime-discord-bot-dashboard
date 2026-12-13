"""Safety regressions for optional local inference and expanded retrieval."""
import asyncio
import unittest
from unittest.mock import AsyncMock, patch

import prime_p1_neural as neural
import prime_p1_search as search


class NeuralTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_never_starts_process(self):
        with patch.object(neural, "_infer", new_callable=AsyncMock) as infer:
            self.assertIsNone(await neural.answer("مرحبا", {"natural_commands": {"local_neural": False}}))
            infer.assert_not_awaited()

    async def test_missing_or_low_memory_fails_closed(self):
        config = {"natural_commands": {"local_neural": True}}
        for free in (None, neural.START_HEADROOM - 1):
            with self.subTest(free=free), \
                 patch.object(neural, "_retry_after", 0), \
                 patch.object(neural, "_paths", return_value=("binary", "model", "hash", "stamp")), \
                 patch.object(neural, "_headroom", return_value=free), \
                 patch.object(neural, "_infer", new_callable=AsyncMock) as infer:
                self.assertIsNone(await neural.answer("مرحبا", config))
                infer.assert_not_awaited()

    async def test_hash_mismatch_never_starts(self):
        with patch.object(neural, "_retry_after", 0), \
             patch.object(neural, "_paths", return_value=("binary", "model", "hash", "stamp")), \
             patch.object(neural, "_headroom", return_value=neural.START_HEADROOM), \
             patch.object(neural, "_verify", return_value=False), \
             patch.object(neural, "_infer", new_callable=AsyncMock) as infer:
            self.assertIsNone(await neural.answer("مرحبا", {"natural_commands": {"local_neural": True}}))
            infer.assert_not_awaited()

    async def test_single_request_no_queue(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def slow(*_):
            started.set()
            await release.wait()
            return "جواب"
        with patch.object(neural, "_GATE", asyncio.Lock()), \
             patch.object(neural, "_retry_after", 0), \
             patch.object(neural, "_paths", return_value=("binary", "model", "hash", "stamp")), \
             patch.object(neural, "_headroom", return_value=neural.START_HEADROOM), \
             patch.object(neural, "_verify", return_value=True), \
             patch.object(neural, "_infer", side_effect=slow):
            config = {"natural_commands": {"local_neural": True}}
            first = asyncio.create_task(neural.answer("مرحبا", config))
            await started.wait()
            try:
                self.assertIsNone(await neural.answer("مرحبا مرة أخرى", config))
            finally:
                release.set()
                self.assertEqual(await first, "جواب")

    def test_only_content_no_tool_calls_or_thoughts(self):
        def payload(message):
            return {"choices": [{"message": message}]}
        self.assertEqual(neural.clean_answer(payload({"content": "<think>private</think> جواب"})), "جواب")
        self.assertIsNone(neural.clean_answer(payload({"content": "جواب", "tool_calls": [{"name": "ban"}]})))
        self.assertIsNone(neural.clean_answer(payload({"content": "<think>unfinished"})))
        self.assertIsNone(neural.clean_answer(None))


class RetrievalTests(unittest.TestCase):
    def test_title_candidate_filter_and_ambiguity(self):
        rows = [
            {"source_id": 1, "title": "متجر الزينة", "enabled": True, "content": "متجر الزينة متاح"},
            {"source_id": 2, "title": "متجر الزينة", "enabled": False, "content": "متجر الزينة خاص"},
            {"source_id": 3, "title": "قوانين", "enabled": True, "content": "القوانين"},
        ]
        self.assertEqual([r["source_id"] for r in search.title_candidates("وين شوب الزينة", rows)], [1])
        self.assertEqual([r["source_id"] for r in search.rank_live("وين شوب الزينة", [rows[0]])], [1])
        self.assertEqual(search.rank_live("وين شوب الزينة", [rows[0], dict(rows[0], source_id=4)]), [])
        self.assertEqual(search.title_candidates("مرحبا كيف الحال", rows), [])
