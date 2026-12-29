import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import database
from prime_ai import agent_brain, cloudflare, provider_health, providers
from prime_ai.concurrency import BoundedProviderGate
from prime_ai.errors import AIProviderUnavailable


class ProviderMeshTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.payload = {"messages": [{"role": "user", "content": "مرحبا"}], "max_tokens": 32}
        self.enterContext(patch.dict(os.environ, {
            "GROQ_API_KEY": "fake", "OPENROUTER_API_KEY": "fake",
            "CLOUDFLARE_API_TOKEN": "fake", "CLOUDFLARE_ACCOUNT_ID": "a" * 32,
            "CLOUDFLARE_AI_MODEL": cloudflare.DEFAULT_MODEL,
        }))

    async def route(self, message=None, **kwargs):
        options = {"allow_cloudflare": True, "allow_fallback": True, **kwargs}
        timeout = options.pop("timeout_seconds", 2)
        return await providers.request_with_gemini_openrouter_fallback(
            object(), self.payload if message is None else {"messages": [{"role": "user", "content": message}]},
            timeout_seconds=timeout, retry_count=0,
            logger=Mock(), guild_id=123,
            chat_order=("cloudflare", "groq", "openrouter", "gemini"),
            **options,
        )

    async def test_pressure_5_10_20_and_50_members(self):
        gate = BoundedProviderGate()
        peak = active = 0

        async def complete(_, payload, **kwargs):
            nonlocal peak, active
            active += 1
            peak = max(peak, active)
            try:
                await asyncio.sleep(.001)
                return payload["messages"][-1]["content"], 3
            finally:
                active -= 1

        async def turn(member):
            async with gate.slot(member=(123, member)):
                return (await self.route(str(member), allow_groq=False, allow_fallback=False))[0]

        with patch.object(cloudflare.CloudflareProvider, "complete", side_effect=complete) as calls:
            for members in (5, 10, 20, 50):
                with self.subTest(members=members):
                    output = await asyncio.gather(*(turn(actor) for actor in range(members)))
                    self.assertEqual(output, [str(actor) for actor in range(members)])
            self.assertEqual(calls.await_count, 85)
        self.assertEqual(peak, gate.max_active)
        self.assertEqual(gate.snapshot()["queued"], 0)

    async def test_quota_then_cloudflare_outage_then_provider_fallback(self):
        error = AIProviderUnavailable("cloudflare_status_429", status_code=429)
        error.retry_after = "30"
        history = {"messages": [{"role": "user", "content": "اسمي نوف"},
                                {"role": "assistant", "content": "هلا يا نوف"},
                                {"role": "user", "content": "وش اسمي؟"}]}
        self.payload = history
        with (patch.object(cloudflare.CloudflareProvider, "complete", AsyncMock(side_effect=error)) as cf,
              patch.object(providers.GroqProvider, "complete", AsyncMock(return_value=("نوف", 7))) as groq):
            self.assertEqual((await self.route())[0], "نوف")
            self.assertEqual((await self.route())[2], "Groq")
            self.assertEqual(groq.await_args.args[1]["messages"], history["messages"])
            cf.assert_awaited_once()
        state = provider_health.circuit("Cloudflare Workers AI", cloudflare.DEFAULT_MODEL)
        state.cooldown_until = 0
        with (patch.object(cloudflare.CloudflareProvider, "complete", AsyncMock(side_effect=TimeoutError())),
              patch.object(providers.GroqProvider, "complete", AsyncMock(side_effect=AIProviderUnavailable("down", status_code=503))),
              patch.object(providers.OpenRouterFreeProvider, "complete", AsyncMock(return_value=("رد", 3)))):
            self.assertEqual((await self.route())[2], "OpenRouter Free")
        metrics = provider_health.snapshot(123)
        self.assertGreaterEqual(metrics["groq"]["fallbacks"], 1)
        self.assertEqual(metrics["cloudflare"]["errors"]["rate_limit"], 1)

    async def test_slow_primary_and_total_failure_stay_bounded(self):
        async def slow(*args, **kwargs):
            await asyncio.sleep(1)
            return "late", 3

        with (patch.object(cloudflare.CloudflareProvider, "complete", side_effect=slow),
              patch.object(providers.GroqProvider, "complete", AsyncMock(return_value=("fallback", 4)))):
            async with asyncio.timeout(.5):
                self.assertEqual((await self.route(timeout_seconds=.2))[2], "Groq")
        failure = AIProviderUnavailable("offline", status_code=503)
        with (patch.object(cloudflare.CloudflareProvider, "complete", AsyncMock(side_effect=failure)),
              patch.object(providers.GroqProvider, "complete", AsyncMock(side_effect=failure)),
              patch.object(providers.OpenRouterFreeProvider, "complete", AsyncMock(side_effect=failure))):
            with self.assertRaises(AIProviderUnavailable):
                await self.route(timeout_seconds=.2)
        self.assertTrue(all(item["inflight"] == 0 for item in provider_health.snapshot(123).values()))

    async def test_member_limit_and_admin_priority(self):
        gate = BoundedProviderGate(max_active=1)
        order = []
        async def work(name, member, priority=False):
            async with gate.slot(member=member, priority=priority):
                order.append(name)
        async with gate.slot(member=1):
            first = asyncio.create_task(work("old", 1))
            await asyncio.sleep(0)
            with self.assertRaisesRegex(AIProviderUnavailable, "provider_member_busy"):
                async with gate.slot(member=1):
                    self.fail("Third same-member request must not fill the queue")
            admin = asyncio.create_task(work("admin", 2, True))
            await asyncio.sleep(0)
        await asyncio.gather(first, admin)
        self.assertEqual(order, ["admin", "old"])

    async def test_retry_after_survives_a_concurrent_success(self):
        loop = asyncio.get_running_loop()
        state = provider_health.Circuit()
        name, model = "Groq", "mock-model"
        failure = AIProviderUnavailable("groq_status_503", status_code=503)
        failure.retry_after = "40"

        async def record(error):
            token = provider_health.begin(state)
            await asyncio.sleep(0)
            provider_health.finish(state, token, guild_id=123, name=name, model=model,
                                   elapsed=.01, error=error)

        await asyncio.gather(record(failure), record(None))
        self.assertGreater(state.cooldown_until - loop.time(), 39)
        self.assertFalse(state.available(loop.time()))
        self.assertEqual(state.inflight, 0)

    async def test_neuron_budget_shared_and_durable(self):
        with TemporaryDirectory() as directory, patch.object(database, "DB_NAME", str(Path(directory) / "quota.db")):
            day = await cloudflare.reserve(9999)
            with self.assertRaisesRegex(AIProviderUnavailable, "cloudflare_local_daily_budget"):
                await cloudflare.reserve(2)
            await cloudflare.settle(day, 9999, 500)
            await cloudflare.reserve(9499)
            self.assertEqual((await cloudflare.budget_snapshot())["neurons"], 9999)

    async def test_cloudflare_http_request_and_reported_usage(self):
        response = MagicMock(status=200, headers={})
        response.json = AsyncMock(return_value={
            "choices": [{"message": {"content": "حياك"}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 5},
        })
        session = Mock()
        session.post.return_value.__aenter__ = AsyncMock(return_value=response)
        session.post.return_value.__aexit__ = AsyncMock(return_value=False)
        with (patch.object(cloudflare, "reserve", AsyncMock(return_value="today")),
              patch.object(cloudflare, "settle", AsyncMock()) as settle):
            result = await cloudflare.CloudflareProvider().complete(
                session, {**self.payload, "model": cloudflare.DEFAULT_MODEL}, timeout_seconds=3,
            )
        self.assertEqual(result, ("حياك", 85))
        url = session.post.call_args.args[0]
        self.assertEqual(url, f"https://api.cloudflare.com/client/v4/accounts/{'a' * 32}/ai/v1/chat/completions")
        self.assertEqual(session.post.call_args.kwargs["json"]["model"], cloudflare.DEFAULT_MODEL)
        self.assertFalse(session.post.call_args.kwargs["json"]["stream"])
        self.assertEqual(settle.await_args.args[2], cloudflare.neurons(cloudflare.DEFAULT_MODEL, 80, 5))

    async def test_obvious_greeting_uses_no_classifier_and_admin_remains_distinct(self):
        generate = AsyncMock()
        self.assertEqual((await agent_brain.decide(generate, None, None, "هلا", pending=None,
                                                 history=[], tools={})).route, "CHAT")
        generate.assert_not_awaited()
        self.assertTrue(agent_brain.administrative_text("احذف القناة"))
        self.assertFalse(agent_brain.ordinary_chat("احذف القناة"))
