"""Experiential free-lane regression tests, without live credentials."""
import os
import unittest
from unittest.mock import patch

from prime_ai import experiential
from prime_ai.errors import AIProviderUnavailable


class Response:
    def __init__(self, status, data, headers=None):
        self.status, self.data, self.headers = status, data, headers or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def json(self, **kwargs):
        return self.data


class Session:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return next(self.responses)


class ExperientialTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ctx = patch.dict(os.environ, {"PRIME_AI_ALLOW_EXPLABS": "1", "EXPLABS_API_KEY": "xpl_test",
                                      "EXPLABS_FREE_MODEL": experiential.DEFAULT_MODEL})
        ctx.start()
        self.addCleanup(ctx.stop)
        self.adapter = experiential.ExperientialProvider()
        self.payload = {"model": experiential.DEFAULT_MODEL, "messages": [
            {"role": "system", "content": "private guild inventory"},
            {"role": "assistant", "content": "private member memory"},
            {"role": "user", "content": "hello"},
        ], "max_tokens": 40}

    def catalog(self, *models):
        return Response(200, {"data": [{"id": model} for model in models]})

    async def test_free_alias_and_minimized_chat(self):
        session = Session(self.catalog(experiential.DEFAULT_MODEL),
                          Response(200, {"choices": [{"message": {"content": "تم"}}],
                                         "usage": {"total_tokens": 20}}))
        self.assertEqual(await self.adapter.complete(session, self.payload, timeout_seconds=5), ("تم", 20))
        _, url, kwargs = session.calls[-1]
        self.assertEqual(url, experiential.BASE_URL + "/chat/completions")
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["json"]["model"], experiential.DEFAULT_MODEL)
        self.assertEqual(kwargs["json"]["messages"][-1]["content"], "hello")
        self.assertNotIn("private", str(kwargs["json"]))
        self.assertEqual(kwargs["json"]["max_tokens"], 40)

    async def test_missing_free_alias_fails_closed(self):
        session = Session(self.catalog("gpt-6-luna"))
        with self.assertRaisesRegex(AIProviderUnavailable, "free_alias_unavailable"):
            await self.adapter.complete(session, self.payload, timeout_seconds=5)
        self.assertEqual([call[0] for call in session.calls], ["GET"])

    async def test_quota_never_retries_paid(self):
        session = Session(self.catalog(experiential.DEFAULT_MODEL),
                          Response(429, {}, {"Retry-After": "120"}))
        with self.assertRaises(AIProviderUnavailable) as caught:
            await self.adapter.complete(session, self.payload, timeout_seconds=5)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.retry_after, "120")
        self.assertEqual(len(session.calls), 2)

    async def test_disabled_without_explicit_opt_in(self):
        with patch.dict(os.environ, {"PRIME_AI_ALLOW_EXPLABS": "0"}):
            self.assertFalse(experiential.configured())
            session = Session()
            with self.assertRaises(AIProviderUnavailable):
                await self.adapter.complete(session, self.payload, timeout_seconds=5)
            self.assertEqual(session.calls, [])

    async def test_structured_actions_blocked(self):
        session = Session()
        with self.assertRaisesRegex(AIProviderUnavailable, "text_only"):
            await self.adapter.complete(session, dict(self.payload, response_format="json_object"),
                                        timeout_seconds=5)
        self.assertEqual(session.calls, [])

    async def test_paid_model_is_not_configured(self):
        with patch.dict(os.environ, {"EXPLABS_FREE_MODEL": "gpt-6-luna"}):
            self.assertFalse(experiential.configured())
