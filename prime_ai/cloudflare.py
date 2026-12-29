"""Cloudflare Workers AI chat adapter with a durable estimated free-tier budget."""

import math
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone

import aiohttp

import database
from .errors import AIProviderUnavailable

DEFAULT_MODEL = "@cf/google/gemma-4-26b-a4b-it"
DAILY_NEURONS = 10_000
# Official per-million token rates. Only enable models with a known budget.
NEURON_RATES = {DEFAULT_MODEL: (9_091, 27_273)}
LOGGER = logging.getLogger("PrimeCloudflare")


def model_name():
    return os.getenv("CLOUDFLARE_AI_MODEL", "").strip() or DEFAULT_MODEL


def configured():
    return bool(
        os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        and re.fullmatch("[a-fA-F0-9]{32}", os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip())
        and model_name() in NEURON_RATES
    )


def neurons(model, incoming, outgoing):
    input_rate, output_rate = NEURON_RATES[model]
    return math.ceil((incoming * input_rate + outgoing * output_rate) / 1_000_000)


def utc_day():
    return datetime.now(timezone.utc).date().isoformat()


_CREATE = """CREATE TABLE IF NOT EXISTS prime_ai_cloudflare_budget
             (day TEXT PRIMARY KEY, estimate INTEGER NOT NULL)"""


async def reserve(amount):
    day = utc_day()
    async with database.connect() as db:
        await db.execute(_CREATE)
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT estimate FROM prime_ai_cloudflare_budget WHERE day=?", (day,)) as cursor:
            row = await cursor.fetchone()
        if (row[0] if row else 0) + amount > DAILY_NEURONS:
            await db.rollback()
            raise AIProviderUnavailable("cloudflare_local_daily_budget", status_code=429)
        await db.execute(
            """INSERT INTO prime_ai_cloudflare_budget VALUES (?, ?)
               ON CONFLICT(day) DO UPDATE SET estimate=estimate+excluded.estimate""", (day, amount),
        )
        await db.commit()
    return day


async def settle(day, reserved, actual_estimate):
    async with database.connect() as db:
        await db.execute(
            "UPDATE prime_ai_cloudflare_budget SET estimate=MAX(0,estimate+?) WHERE day=?",
            (actual_estimate - reserved, day),
        )
        await db.commit()


async def budget_snapshot():
    day = utc_day()
    async with database.connect() as db:
        await db.execute(_CREATE)
        async with db.execute("SELECT estimate FROM prime_ai_cloudflare_budget WHERE day=?", (day,)) as cur:
            row = await cur.fetchone()
    return {"kind": "estimated", "utc_day": day, "neurons": row[0] if row else 0, "limit": DAILY_NEURONS}


class CloudflareProvider:
    async def complete(self, session, payload, *, timeout_seconds):
        from .provider_health import observe_headers

        if not configured() or payload.get("model") != model_name():
            raise AIProviderUnavailable("cloudflare_not_configured")
        account = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
        token = os.environ["CLOUDFLARE_API_TOKEN"].strip()
        messages = [
            {"role": message["role"], "content": str(message["content"])}
            for message in payload["messages"]
        ]
        if any(message.get("media_parts") for message in payload["messages"]):
            raise AIProviderUnavailable("cloudflare_media_unsupported")
        model = model_name()
        max_tokens = min(1024, max(1, int(payload.get("max_tokens", 512))))
        # UTF-8 bytes and framing overhead provide a conservative local estimate.
        estimate = neurons(model, 64 + sum(len(m["content"].encode("utf-8")) + 16 for m in messages), max_tokens)
        try:
            day = await reserve(estimate)
        except (sqlite3.Error, OSError) as error:
            raise AIProviderUnavailable("cloudflare_budget_unavailable", status_code=503) from error
        url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
        async with session.post(
            url, headers={"Authorization": f"Bearer {token}"},
            json={"model": model, "messages": messages, "max_tokens": max_tokens,
                  "temperature": float(payload.get("temperature", 0.7)), "stream": False},
            timeout=aiohttp.ClientTimeout(total=timeout_seconds, connect=min(5, timeout_seconds)),
        ) as response:
            observe_headers(response.headers)
            if response.status != 200:
                error = AIProviderUnavailable(f"cloudflare_status_{response.status}", status_code=response.status)
                error.retry_after = response.headers.get("Retry-After")
                raise error
            try:
                data = await response.json()
            except (ValueError, aiohttp.ContentTypeError) as error:
                raise AIProviderUnavailable("cloudflare_invalid_response") from error
        try:
            answer = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise AIProviderUnavailable("cloudflare_invalid_response") from error
        usage = data.get("usage")
        if isinstance(usage, dict):
            input_count, output_count = usage.get("prompt_tokens"), usage.get("completion_tokens")
            if all(type(value) is int and value >= 0 for value in (input_count, output_count)):
                try:
                    await settle(day, estimate, neurons(model, input_count, output_count))
                except (sqlite3.Error, OSError):
                    LOGGER.warning("Workers AI budget settlement failed; retaining the reservation", exc_info=True)
                return answer, input_count + output_count
        return answer, None
