import asyncio
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch

from prime_ai import providers as p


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
            self.assertEqual((await request())[0], "backup")
            self.assertEqual((await request())[0], "backup")
            primary.assert_awaited_once()
            loop = asyncio.get_running_loop()
            self.assertAlmostEqual(next(iter(p._ROUTE_BACKOFF[loop].values()))[0] - loop.time(), 12, delta=1)
            p._ROUTE_BACKOFF[loop].clear()
            self.assertEqual((await request())[0], "ok")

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
