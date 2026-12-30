"""Opt-in Experiential text adapter; only provider-verified free aliases."""

import asyncio
import os
from weakref import WeakKeyDictionary

import aiohttp

from .errors import AIProviderUnavailable
from .provider_health import observe_headers

BASE_URL = "https://api.experientiallabs.ai/v1"
MODELS = ("gpt-6-luna:free", "deepseek-flash-latest:free", "deepseek-v4.1-flash:free")
DEFAULT_MODEL = MODELS[0]
_catalogs = WeakKeyDictionary()


def model_name():
    return os.getenv("EXPLABS_FREE_MODEL", "").strip() or DEFAULT_MODEL


def configured():
    return (os.getenv("PRIME_AI_ALLOW_EXPLABS", "").strip() == "1"
            and bool(os.getenv("EXPLABS_API_KEY", "").strip())
            and model_name() in MODELS)


async def _json(session, method, path, *, key, timeout_seconds, body=None):
    kwargs = {"headers": {"Authorization": f"Bearer {key}"},
              "allow_redirects": False,
              "timeout": aiohttp.ClientTimeout(total=timeout_seconds,
                                               connect=min(5, timeout_seconds))}
    if body is not None:
        kwargs["json"] = body
    async with session.request(method, BASE_URL + path, **kwargs) as response:
        if method == "POST":
            observe_headers(response.headers)
        if response.status != 200:
            error = AIProviderUnavailable(f"explabs_status_{response.status}",
                                          status_code=response.status)
            error.retry_after = response.headers.get("Retry-After")
            raise error
        try:
            data = await response.json(content_type=None)
        except (ValueError, aiohttp.ContentTypeError) as error:
            raise AIProviderUnavailable("explabs_invalid_response", status_code=502) from error
        if not isinstance(data, dict) or data.get("error") is not None:
            raise AIProviderUnavailable("explabs_invalid_response", status_code=502)
        return data


async def _verify_model(session, key, model, timeout_seconds):
    loop = asyncio.get_running_loop()
    state = _catalogs.get(loop)
    if state is None or state["key"] != key:
        state = _catalogs[loop] = {"key": key, "until": 0, "models": set(), "lock": asyncio.Lock()}
    async with state["lock"]:
        if state["until"] <= loop.time():
            data = await _json(session, "GET", "/models", key=key,
                               timeout_seconds=min(3, timeout_seconds))
            rows = data.get("data")
            if not isinstance(rows, list):
                raise AIProviderUnavailable("explabs_catalog_unverified", status_code=503)
            state["models"] = {row["id"] for row in rows if isinstance(row, dict)
                               and isinstance(row.get("id"), str) and row["id"] in MODELS}
            state["until"] = loop.time() + 30
        if model not in state["models"]:
            raise AIProviderUnavailable("explabs_free_alias_unavailable", status_code=403)


class ExperientialProvider:
    async def complete(self, session, payload, *, timeout_seconds):
        model = model_name()
        if not configured() or payload.get("model") != model:
            raise AIProviderUnavailable("explabs_not_configured", status_code=403)
        messages = payload.get("messages", [])
        if (not messages or payload.get("response_format") or payload.get("tools")
                or any(m.get("media_parts") for m in messages)
                or messages[-1].get("role") != "user"
                or not isinstance(messages[-1].get("content"), str)):
            raise AIProviderUnavailable("explabs_text_only", status_code=400)
        key = os.environ["EXPLABS_API_KEY"].strip()
        async with asyncio.timeout(timeout_seconds):
            await _verify_model(session, key, model, timeout_seconds)
            # The free service may use de-identified content: never forward stored
            # messages, member memory, server inventory, or the dynamic system prompt.
            body = {"model": model, "messages": [
                {"role": "system", "content": "أنت P1 مساعد مجتمع PRIME. أجب بالعربية بلهجة سعودية واضحة. لا تدّع تنفيذ إجراءات إدارية."},
                {"role": "user", "content": messages[-1]["content"][:12000]},
            ], "max_tokens": min(1024, max(1, int(payload.get("max_tokens", 512)))),
                "stream": False}
            data = await _json(session, "POST", "/chat/completions", key=key,
                               timeout_seconds=timeout_seconds, body=body)
        try:
            answer = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise AIProviderUnavailable("explabs_invalid_response", status_code=502) from error
        if not isinstance(answer, str) or not answer.strip():
            raise AIProviderUnavailable("explabs_empty_response", status_code=502)
        usage = data.get("usage")
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        return answer, tokens if type(tokens) is int and tokens >= 0 else None
