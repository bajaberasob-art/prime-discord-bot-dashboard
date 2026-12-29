import asyncio
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from prime_ai import provider_health, providers as p


class Backoff(unittest.IsolatedAsyncioTestCase):
    async def test_skip_rate_limited_and_resume(self):
        error = p.AIProviderUnavailable("limited", status_code=429)
        error.retry_after = "12"
        primary = AsyncMock(side_effect=[error, ("ok", 5)])
        fallback = AsyncMock(return_value=("backup", 10))
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "test", "GEMINI_API_KEY": "test"}), patch.object(
                p.OpenRouterFreeProvider, "complete", primary), patch.object(p.GeminiProvider, "complete", fallback):
            async def request():
                return await p.request_with_gemini_openrouter_fallback(
                    None, {"messages": []}, timeout_seconds=6, retry_count=1, logger=Mock(),
                    allow_groq=False, allow_fallback=True, allow_gemini_fallback=True)
            loop = asyncio.get_running_loop()
            start = loop.time()
            # Advance the clock without clearing provider state or sleeping in CI.
            with patch.object(loop, "time", return_value=start) as clock:
                self.assertEqual((await request())[0], "backup")
                route = provider_health.snapshot(None)["openrouter"]
                self.assertEqual(route["health"], "cooldown")
                self.assertEqual(route["cooldown_seconds"], 12)

                clock.return_value = start + 11
                self.assertEqual((await request())[0], "backup")
                primary.assert_awaited_once()

                clock.return_value = start + 12
                self.assertEqual(provider_health.snapshot(None)["openrouter"]["health"], "probe")
                self.assertEqual((await request())[0], "ok")
                self.assertEqual(provider_health.snapshot(None)["openrouter"]["health"], "available")
                self.assertEqual(primary.await_count, 2)
                self.assertEqual(fallback.await_count, 2)

    async def test_cooldown_display_rounds_up_without_enabling_early_probe(self):
        loop = asyncio.get_running_loop()
        state = provider_health.circuit(provider_health.LABELS["openrouter"], "test")
        state.opened = True
        with patch.object(loop, "time", return_value=100.0) as clock:
            state.cooldown_until = 111.9
            route = provider_health.snapshot(None)["openrouter"]
            self.assertEqual(route["cooldown_seconds"], 12)
            self.assertFalse(state.available(loop.time()))

            clock.return_value = 111.89
            self.assertEqual(provider_health.snapshot(None)["openrouter"]["cooldown_seconds"], 1)
            self.assertFalse(state.available(loop.time()))

            clock.return_value = 111.9
            route = provider_health.snapshot(None)["openrouter"]
            self.assertEqual(route["cooldown_seconds"], 0)
            self.assertEqual(route["health"], "probe")
            self.assertTrue(state.available(loop.time()))

    async def test_all_limited_no_retry(self):
        error = p.AIProviderUnavailable("limited", status_code=429, retryable=True)
        fallback = AsyncMock(side_effect=error)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), patch.object(p.GeminiProvider, "complete", fallback):
            for _ in range(2):
                with self.assertRaises(p.AIProviderUnavailable) as ctx:
                    await p.request_with_gemini_openrouter_fallback(
                        None, {"messages": []}, timeout_seconds=6, retry_count=1, logger=Mock(),
                        allow_groq=False, allow_gemini_fallback=True)
                self.assertEqual(ctx.exception.status_code, 429)
            fallback.assert_awaited_once()

    async def test_routing_without_remote_classifier(self):
        from prime_ai.agent_brain import decide
        generate = AsyncMock()
        result = await decide(generate, None, None, "هلا", pending=None, history=[], tools={})
        self.assertEqual(result.route, "CHAT")
        result = await decide(generate, None, None, "افحص السيرفر", pending=None, history=[], tools={},
                              read_tools={"fetch_server_data", "fetch_roles", "fetch_channels"})
        self.assertEqual(result.route, "AUDIT")
        generate.assert_not_awaited()
