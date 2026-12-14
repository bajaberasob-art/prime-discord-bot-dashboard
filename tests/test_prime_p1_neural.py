"""Safety regressions for optional local inference and expanded retrieval."""
import asyncio
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

import prime_p1_neural as neural
import prime_p1_search as search


class StartupTests(unittest.TestCase):
    def test_installed_runtime_discovery_and_explicit_override(self):
        from prime_p1_install import RELEASE, MODEL_NAME, MODEL_SHA
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            home = Path(directory)
            root = home / ".local/share/prime-p1" / RELEASE
            binary = root / "runtime" / ("llama-" + RELEASE) / "llama-server"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"test")
            binary.chmod(0o700)
            model = root / MODEL_NAME
            model.write_bytes(b"GGUF test")
            self.assertEqual(neural.configure_installed_runtime(home), "missing")
            self.assertNotIn("P1_NEURAL_ENABLE", os.environ)
            (root / "environment.sh").write_text("not executed")
            self.assertEqual(neural.configure_installed_runtime(home), "configured")
            self.assertEqual(os.environ["P1_GGUF_SHA256"], MODEL_SHA)
            self.assertEqual(neural._paths()[0], binary)
            os.environ["P1_NEURAL_ENABLE"] = "0"
            self.assertEqual(neural.configure_installed_runtime(home), "explicit")
            self.assertIsNone(neural._paths())

    def test_incomplete_or_invalid_install_never_enables(self):
        from prime_p1_install import RELEASE, MODEL_NAME
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            home = Path(directory)
            self.assertEqual(neural.configure_installed_runtime(home), "missing")
            root = home / ".local/share/prime-p1" / RELEASE
            binary = root / "runtime" / ("llama-" + RELEASE) / "llama-server"
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"test")
            binary.chmod(0o700)
            (root / MODEL_NAME).write_bytes(b"invalid")
            (root / "environment.sh").write_text("")
            self.assertEqual(neural.configure_installed_runtime(home), "invalid")
            self.assertNotIn("P1_NEURAL_ENABLE", os.environ)
            os.environ["P1_GGUF_PATH"] = "/custom"
            self.assertEqual(neural.configure_installed_runtime(home), "explicit")
            self.assertNotIn("P1_NEURAL_ENABLE", os.environ)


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

    async def test_warm_process_cleanup_and_memory_threshold(self):
        from types import SimpleNamespace
        proc = SimpleNamespace(returncode=None)
        paths = ("binary", "model", "hash", "stamp")
        async def forever():
            await asyncio.Event().wait()
        watcher = asyncio.create_task(forever())
        idle = asyncio.create_task(forever())
        with patch.object(neural, "_warm", (proc, watcher, 1234, "key", paths, idle)), \
             patch.object(neural, "_headroom", return_value=neural._WARM_HEADROOM), \
             patch.object(neural, "_stop", new_callable=AsyncMock) as stop:
            self.assertTrue(neural._warm_available(paths))
            self.assertTrue(neural._can_start(paths))
            self.assertFalse(neural._can_start(("different",)))
            await neural._discard_warm()
            stop.assert_awaited_once_with(proc)
            self.assertIsNone(neural._warm)
        await asyncio.gather(idle, return_exceptions=True)

    async def test_cold_request_releases_warm_child_before_memory_check(self):
        paths = ("binary", "model", "hash", "stamp")
        config = {"natural_commands": {"local_neural": True, "local_warm": False}}
        async def discard():
            neural._warm = None
        def free():
            return neural._WARM_HEADROOM if neural._warm else neural.START_HEADROOM
        with patch.object(neural, "_GATE", asyncio.Lock()), \
             patch.object(neural, "_warm", object()), \
             patch.object(neural, "_retry_after", 0), \
             patch.object(neural, "_paths", return_value=paths), \
             patch.object(neural, "_headroom", side_effect=free), \
             patch.object(neural, "_discard_warm", side_effect=discard) as cleanup, \
             patch.object(neural, "_verify", return_value=True), \
             patch.object(neural, "_infer", new_callable=AsyncMock, return_value="جواب") as infer:
            self.assertEqual(await neural.answer("مرحبا", config), "جواب")
            cleanup.assert_awaited_once()
            infer.assert_awaited_once()

    def test_status_reports_matching_warm_model_threshold(self):
        from types import SimpleNamespace
        paths = ("binary", "model", "hash", "stamp")
        proc = SimpleNamespace(returncode=None)
        with patch.object(neural, "_warm", (proc, None, 1234, "key", paths, None)), \
             patch.object(neural, "_memory", return_value=(neural.HOST_BUDGET, 0)), \
             patch.object(neural, "_headroom", return_value=neural._WARM_HEADROOM), \
             patch.object(neural, "_retry_after", 0), \
             patch.object(neural, "_paths", return_value=paths):
            status = neural.status()
            self.assertTrue(status["warm"])
            self.assertTrue(status["ready"])
            self.assertEqual(status["required_mib"], neural._WARM_HEADROOM // neural.MIB)
        with patch.object(neural, "_warm", (proc, None, 1234, "key", paths, None)), \
             patch.object(neural, "_paths", return_value=None):
            status = neural.status()
            self.assertFalse(status["warm"])
            self.assertFalse(status["ready"])
            self.assertEqual(status["required_mib"], neural.START_HEADROOM // neural.MIB)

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
