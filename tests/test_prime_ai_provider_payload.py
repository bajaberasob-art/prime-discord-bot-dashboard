import asyncio
import unittest
from unittest.mock import Mock

from prime_ai.providers import (
    FALLBACK_PROVIDER_MODEL,
    PROVIDER_MODEL,
    request_with_fallback,
)


class ProviderFallbackPayloadTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_does_not_mutate_callers_payload(self):
        original_payload = {"model": PROVIDER_MODEL, "contents": [{"parts": [{"text": "hello"}]}]}
        seen_payloads = []
        selected_models = []

        async def complete(_session, payload, *, timeout_seconds, retry_count):
            seen_payloads.append(dict(payload))
            if payload["model"] == PROVIDER_MODEL:
                raise asyncio.TimeoutError()
            return "fallback answer", 12

        answer = await request_with_fallback(
            object(),
            original_payload,
            timeout_seconds=2,
            retry_count=0,
            complete=complete,
            logger=Mock(),
            on_model_used=selected_models.append,
        )

        self.assertEqual(answer, ("fallback answer", 12))
        self.assertEqual(original_payload["model"], PROVIDER_MODEL)
        self.assertEqual(seen_payloads[0]["model"], PROVIDER_MODEL)
        self.assertEqual(seen_payloads[1]["model"], FALLBACK_PROVIDER_MODEL)
        self.assertIsNot(seen_payloads[0], seen_payloads[1])
        self.assertEqual(selected_models, [PROVIDER_MODEL, FALLBACK_PROVIDER_MODEL])


if __name__ == "__main__":
    unittest.main()
