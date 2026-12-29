import asyncio
import os
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import prime_ai_control
from prime_ai import provider_health, providers, xkiro
from prime_ai.errors import AIProviderUnavailable


def free_row(model=xkiro.DEFAULT_MODEL, **overrides):
    return {"id": model, "modality": "chat", "access_tier": "free", "billing": "free",
            "pricing": {"currency": "USD", "unit": "per_1m_tokens", "input": 0, "output": 0},
            "access": {"available": True}, **overrides}


class Session:
    def __init__(self, rows, *, outcome=None, status=200, headers=None):
        self.rows, self.status, self.headers = rows, status, headers or {}
        self.outcome = outcome or {"choices": [{"message": {"content": "هلا والله"}}],
                                   "usage": {"total_tokens": 42}}
        self.calls = []

    @asynccontextmanager
    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if url.endswith("/models"):
            status, data, headers = 200, {"data": self.rows}, {}
        elif url.endswith("/usage"):
            status, data, headers = 200, {"free_tokens": {"used_today": 125, "remaining": 875,
                                                          "limit_per_day": 1000},
                                          "wallet": {"balance_usd": "private"}}, {}
        else:
            status, data, headers = self.status, self.outcome, self.headers
        yield SimpleNamespace(status=status, headers=headers, json=AsyncMock(return_value=data))


class XKiroTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"XKIRO_API_KEY": "test-only", "GROQ_API_KEY": "fake"}))
        self.payload = {"model": xkiro.DEFAULT_MODEL, "messages": [
            {"role": "system", "content": "رد باللهجة الخليجية"},
            {"role": "user", "content": "وش علومك؟"},
        ]}

    async def test_catalog_preflight_and_plain_chat(self):
        session = Session([free_row()])
        for _ in range(2):
            result = await xkiro.XKiroProvider().complete(
                session, {**self.payload, "web_search": True, "tools": [{"type": "function"}]}, timeout_seconds=3)
            self.assertEqual(result, ("هلا والله", 42))
        self.assertEqual([entry[0] for entry in session.calls], ["GET", "POST", "POST"])
        for _, url, request in session.calls:
            self.assertTrue(url.startswith("https://api.xkiro.com/v1/"))
            self.assertFalse(request["allow_redirects"])
        body = session.calls[1][2]["json"]
        self.assertEqual(body["messages"], self.payload["messages"])
        self.assertEqual(body["reasoning_effort"], "off")
        self.assertNotIn("web_search", body)
        self.assertNotIn("tools", body)

    async def test_catalog_missing_or_paid_fields_fail_closed(self):
        for row in (free_row(billing="wallet"), free_row(billing=None), free_row(access_tier="premium"),
                    free_row(pricing={"currency": "USD", "unit": "per_1m_tokens", "input": 0, "output": 1}),
                    free_row(access={"available": False}), free_row(pricing=None)):
            with self.subTest(row=row):
                xkiro._account().catalog_expires = 0
                session = Session([row])
                with self.assertRaises(AIProviderUnavailable):
                    await xkiro.XKiroProvider().complete(session, self.payload, timeout_seconds=3)
                self.assertEqual([call[0] for call in session.calls], ["GET"])

    async def test_daily_quota_blocks_other_models_and_falls_back(self):
        second = "cohere/aya-expanse-32b"
        session = Session([free_row(), free_row(second)], status=429, headers={"Retry-After": "3"},
                          outcome={"error": {"code": "free_token_quota_exceeded"}})
        with (patch.object(xkiro, "seconds_until_reset", return_value=300),
              patch.object(providers.GroqProvider, "complete", AsyncMock(return_value=("بديل", 3)))):
            for model in (xkiro.DEFAULT_MODEL, second):
                result = await providers.request_with_gemini_openrouter_fallback(
                    session, self.payload, timeout_seconds=3, retry_count=0, logger=Mock(),
                    xkiro_model=model, chat_order=("xkiro", "groq"), guild_id=5)
                self.assertEqual(result[2], "Groq")
        self.assertEqual(len(session.calls), 2)
        self.assertGreaterEqual(xkiro.quota_wait(), 299)
        selected = provider_health.snapshot(5, xkiro_model=xkiro.DEFAULT_MODEL)["xkiro"]
        self.assertEqual(selected["errors"], {"quota": 1})

    async def test_status_codes_and_retry_after(self):
        for status in (401, 403, 429, 503):
            with self.subTest(status=status):
                xkiro._account().catalog_expires = 0
                session = Session([free_row()], status=status, headers={"Retry-After": "180"},
                                  outcome={"error": {"code": "some_other_code", "message": "never log me"}})
                with self.assertRaises(AIProviderUnavailable) as failure:
                    await xkiro.XKiroProvider().complete(session, self.payload, timeout_seconds=3)
                self.assertEqual(failure.exception.status_code, status)
                self.assertEqual(failure.exception.retry_after, "180")
                self.assertNotIn("never log me", str(failure.exception))
                self.assertEqual(len(session.calls), 2)

    async def test_2_qwen_slots_and_timeout_releases_capacity(self):
        entered = asyncio.Event()
        active = 0
        async def hang(*args, **kwargs):
            nonlocal active
            active += 1
            if active == 2:
                entered.set()
            await asyncio.Future()

        with patch.object(xkiro, "_catalog", side_effect=hang):
            tasks = [asyncio.create_task(xkiro.XKiroProvider().complete(
                None, self.payload, timeout_seconds=.25)) for _ in range(2)]
            await asyncio.wait_for(entered.wait(), 1)
            self.assertFalse(xkiro.has_capacity("qwen/qwen3.8-max:free"))
            self.assertTrue(xkiro.has_capacity("cohere/aya-expanse-32b"))
            self.assertTrue(all(isinstance(result, TimeoutError)
                                for result in await asyncio.gather(*tasks, return_exceptions=True)))
        self.assertTrue(xkiro.has_capacity(xkiro.DEFAULT_MODEL))

    async def test_usage_reports_only_free_counters(self):
        session = Session([free_row()])
        await xkiro.refresh_usage(session)
        result = xkiro.usage_snapshot()
        self.assertEqual((result["kind"], result["used"], result["remaining"]), ("actual", 125, 875))
        self.assertNotIn("wallet", result)
        self.assertEqual(len(session.calls), 1)

    def test_saved_order_migrates_and_paid_model_rejected(self):
        legacy = ["cloudflare", "openrouter", "gemini", "groq"]
        config = prime_ai_control.normalize_control_settings({"provider": {"chat_order": legacy}})
        self.assertEqual(config["provider"]["chat_order"], [*legacy, "xkiro"])
        self.assertFalse(config["agent"]["xkiro"])
        with self.assertRaisesRegex(ValueError, "invalid_xkiro_model"):
            prime_ai_control.normalize_control_settings({"provider": {"xkiro_model": "qwen/qwen3.8-max"}})
