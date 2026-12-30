"""HTTP adapters and bounded request policy; no guild, database or Discord state."""

from __future__ import annotations

import asyncio
import base64
import copy
import binascii
import json
import os
import re
from weakref import WeakKeyDictionary
from urllib.parse import quote

import aiohttp

from .errors import AIProviderUnavailable
from . import cloudflare, experiential, provider_health as health, xkiro

PROVIDER_NAME = "Groq"
PROVIDER_MODEL = "qwen/qwen3.8-27b"
GEMINI_FALLBACK_MODEL = "gemini-3.8-flash"
FALLBACK_PROVIDER_MODEL = "gemini-3.5-flash-lite"
GROQ_API_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
RETRYABLE_PROVIDER_STATUSES = frozenset({408, 425, 500, 502, 503, 504})
FALLBACK_PROVIDER_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})


class PollinationsProvider:
    """URL adapter for the existing image command."""

    image_endpoint = "https://image.pollinations.ai/prompt"

    @staticmethod
    def image_url(prompt: str, *, width: int = 800, height: int = 600) -> str:
        value = str(prompt or "").strip()
        if not value:
            raise ValueError("invalid_image_prompt")
        if (
            isinstance(width, bool) or not isinstance(width, int)
            or not 64 <= width <= 2048 or isinstance(height, bool)
            or not isinstance(height, int) or not 64 <= height <= 2048
        ):
            raise ValueError("invalid_image_dimensions")
        return (
            f"{PollinationsProvider.image_endpoint}/{quote(value, safe='')}"
            f"?width={width}&height={height}&nologo=true"
        )


class GeminiImageProvider:
    """Generate real image bytes with Gemini's native image-generation model."""

    api_endpoint = "https://generativelanguage.googleapis.com/v1beta/interactions"
    default_model = "gemini-3.1-flash-image"

    @staticmethod
    def _image_output(data: dict) -> tuple[bytes, str]:
        if not isinstance(data, dict):
            raise AIProviderUnavailable("gemini_image_invalid_response")
        direct = data.get("output_image")
        if isinstance(direct, dict) and isinstance(direct.get("data"), str):
            candidates = [direct]
        else:
            candidates = []

            def walk(node):
                if isinstance(node, dict):
                    if (
                        isinstance(node.get("data"), str)
                        and (
                            str(node.get("type", "")).lower() in {"image", "image_output", "output_image"}
                            or str(node.get("mime_type", "")).lower().startswith("image/")
                        )
                    ):
                        candidates.append(node)
                    # Walk output steps; request echoes / user input are not model results.
                    for key in ("output", "steps", "content", "parts", "model_output"):
                        if key in node:
                            walk(node[key])
                elif isinstance(node, list):
                    for item in node:
                        walk(item)

            walk(data.get("output", []))
            walk(data.get("steps", []))
        for item in reversed(candidates):
            encoded = item.get("data")
            mime = str(item.get("mime_type") or item.get("mimeType") or "image/png").lower()
            if mime not in {"image/png", "image/jpeg", "image/webp"}:
                continue
            try:
                image_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError, binascii.Error):
                continue
            if image_bytes and len(image_bytes) <= 8 * 1024 * 1024:
                return image_bytes, mime
        raise AIProviderUnavailable("gemini_image_missing_output")

    async def generate(
        self,
        session: aiohttp.ClientSession,
        prompt: str,
        *,
        reference_image: dict | None = None,
        timeout_seconds: int = 120,
        aspect_ratio: str = "1:1",
    ) -> tuple[bytes, str]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise AIProviderUnavailable("gemini_api_key_missing")
        value = str(prompt or "").strip()
        if not value or len(value) > 1800:
            raise ValueError("invalid_image_prompt")
        if session is None or getattr(session, "closed", False):
            raise AIProviderUnavailable("shared_http_session_unavailable")
        ratios = {"1:1", "3:2", "2:3", "4:3", "3:4", "16:9", "9:16"}
        if aspect_ratio not in ratios:
            raise ValueError("invalid_image_aspect_ratio")

        input_parts = [{"type": "text", "text": value}]
        if reference_image is not None:
            if not isinstance(reference_image, dict):
                raise ValueError("invalid_image_reference")
            mime = str(reference_image.get("mime_type") or "").lower()
            encoded = reference_image.get("data")
            if mime not in {"image/png", "image/jpeg", "image/webp"} or not isinstance(encoded, str):
                raise ValueError("invalid_image_reference")
            if len(encoded) > 8 * 1024 * 1024:
                raise ValueError("image_reference_too_large")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError, binascii.Error):
                raise ValueError("invalid_image_reference") from None
            if not raw or len(raw) > 6 * 1024 * 1024:
                raise ValueError("image_reference_too_large")
            input_parts.append({
                "type": "image",
                "mime_type": mime,
                "data": encoded,
            })

        model = os.getenv("PRIME_IMAGE_MODEL", self.default_model).strip()
        if not model or len(model) > 100:
            raise AIProviderUnavailable("gemini_image_model_invalid")
        body = {
            "model": model,
            "input": input_parts,
            "store": False,
            "response_format": {
                "type": "image",
                "mime_type": "image/png",
                "aspect_ratio": aspect_ratio,
                "image_size": "1K",
            },
        }
        async with session.post(
            self.api_endpoint,
            json=body,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            timeout=aiohttp.ClientTimeout(
                total=max(10, min(int(timeout_seconds), 180)),
                connect=8,
            ),
        ) as response:
            if response.status != 200:
                reason_code = ""
                try:
                    payload = await response.json(content_type=None)
                    err = payload.get("error", {}) if isinstance(payload, dict) else {}
                    status = str(err.get("status", "")).upper() if isinstance(err, dict) else ""
                    if re.fullmatch(r"[A-Z0-9_]{1,40}", status):
                        reason_code = "_" + status.lower()
                except (aiohttp.ClientError, ValueError, TypeError, AttributeError):
                    pass
                raise AIProviderUnavailable(
                    f"gemini_image_status_{response.status}{reason_code}",
                    retryable=response.status in RETRYABLE_PROVIDER_STATUSES,
                    status_code=response.status,
                )
            try:
                payload = await response.json(content_type=None)
            except (aiohttp.ClientError, ValueError, TypeError) as error:
                raise AIProviderUnavailable("gemini_image_invalid_response") from error
        return self._image_output(payload)


class GeminiProvider:
    """Gemini REST adapter preserving PRIME's messages and generation settings."""

    api_endpoint = "https://generativelanguage.googleapis.com/v1beta/models/"

    @staticmethod
    def _request_body(payload: dict) -> dict:
        messages = payload.get("messages", [])
        system_text = "\n\n".join(
            str(item.get("content", "")).strip()
            for item in messages
            if item.get("role") == "system" and str(item.get("content", "")).strip()
        )
        contents = []
        for item in messages:
            role = item.get("role")
            if role not in {"user", "assistant"}:
                continue
            parts = []
            text = item.get("content", "")
            if isinstance(text, str) and text.strip():
                parts.append({"text": text})
            media_parts = item.get("media_parts", [])
            if media_parts is not None:
                if not isinstance(media_parts, list):
                    raise ValueError("invalid_media_parts")
                for media in media_parts:
                    if not isinstance(media, dict):
                        raise ValueError("invalid_media_part")
                    media_type = media.get("type")
                    if media_type == "text":
                        extra_text = media.get("text")
                        if isinstance(extra_text, str) and extra_text.strip():
                            parts.append({"text": extra_text})
                        continue
                    mime_type = str(media.get("mime_type") or "").strip().lower()
                    encoded = media.get("data")
                    if (
                        media_type not in {"image", "audio", "document"}
                        or not isinstance(encoded, str)
                        or not encoded
                        or not re.fullmatch(r"[a-z0-9.+-]+/[a-z0-9.+-]+", mime_type)
                    ):
                        raise ValueError("invalid_media_part")
                    parts.append({
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": encoded,
                        }
                    })
            if not parts:
                continue
            gemini_role = "model" if role == "assistant" else "user"
            if contents and contents[-1]["role"] == gemini_role:
                # Preserve the former newline-joined shape for adjacent
                # text-only messages. Keep explicit media and its explanatory
                # text as separate, ordered parts within the same request.
                if (
                    not media_parts
                    and len(parts) == 1
                    and set(parts[0]) == {"text"}
                    and len(contents[-1]["parts"]) == 1
                    and set(contents[-1]["parts"][0]) == {"text"}
                ):
                    contents[-1]["parts"][0]["text"] += "\n" + parts[0]["text"]
                else:
                    contents[-1]["parts"].extend(parts)
            else:
                contents.append({"role": gemini_role, "parts": parts})
        body = {
            "contents": contents,
            "generationConfig": {
                "maxOutputTokens": payload.get("max_tokens", 1200),
                "thinkingConfig": {
                    "thinkingLevel": str(payload.get("thinking_level", "medium")).lower(),
                },
            },
        }
        if system_text:
            body["systemInstruction"] = {"parts": [{"text": system_text}]}
        return body

    @staticmethod
    def _text_parts(data: dict) -> list[str]:
        candidates = data.get("candidates", [])
        if not isinstance(candidates, list):
            raise ValueError("invalid_candidates")
        if not candidates:
            return []
        parts = candidates[0].get("content", {}).get("parts", [])
        # Thought summaries are optional internal reasoning artifacts, not
        # user-facing answers. Never forward them to Discord even if a future
        # request enables includeThoughts or a provider returns them by default.
        return [
            part["text"] for part in parts
            if (
                isinstance(part, dict)
                and isinstance(part.get("text"), str)
                and not bool(part.get("thought", False))
            )
        ]

    async def complete(
        self, session: aiohttp.ClientSession, payload: dict,
        *, timeout_seconds: int,
    ) -> tuple[str, int | None]:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise AIProviderUnavailable("gemini_api_key_missing")
        model = str(payload.get("model") or GEMINI_FALLBACK_MODEL).strip()
        if not model or len(model) > 100:
            raise AIProviderUnavailable("gemini_model_invalid")
        streaming = bool(payload.get("stream"))
        action = "streamGenerateContent" if streaming else "generateContent"
        url = f"{self.api_endpoint}{quote(model, safe='-._')}:{action}"
        options = {
            "json": self._request_body(payload),
            "headers": {
                "Accept": "text/event-stream" if streaming else "application/json",
                "x-goog-api-key": api_key,
            },
            "timeout": aiohttp.ClientTimeout(
                total=timeout_seconds, connect=min(8, timeout_seconds),
            ),
        }
        if streaming:
            options["params"] = {"alt": "sse"}
        async with session.post(url, **options) as response:
            health.observe_headers(getattr(response, "headers", {}))
            if response.status != 200:
                # Google returns a structured error status (for example
                # INVALID_ARGUMENT or RESOURCE_EXHAUSTED). Preserve only that
                # safe category, not provider response text that could echo
                # user-supplied request content.
                reason_code = ""
                try:
                    error_payload = await response.json(content_type=None)
                    error_info = (
                        error_payload.get("error", {})
                        if isinstance(error_payload, dict) else {}
                    )
                    if isinstance(error_info, dict):
                        raw_reason = str(error_info.get("status", "")).upper()
                        if re.fullmatch(r"[A-Z0-9_]{1,40}", raw_reason):
                            reason_code = "_" + raw_reason.lower()
                except (aiohttp.ClientError, ValueError, TypeError, AttributeError):
                    pass
                failure = AIProviderUnavailable(
                    f"gemini_status_{response.status}{reason_code}",
                    retryable=response.status in RETRYABLE_PROVIDER_STATUSES,
                    status_code=response.status,
                )
                failure.retry_after = getattr(response, "headers", {}).get("Retry-After")
                raise failure
            try:
                tokens_used = None
                if streaming:
                    chunks = []
                    while True:
                        raw_line = await response.content.readline()
                        if not raw_line:
                            break
                        line = raw_line.decode("utf-8", errors="ignore").strip()
                        if not line.startswith("data:"):
                            continue
                        content = line[5:].strip()
                        if content == "[DONE]":
                            break
                        try:
                            event = json.loads(content)
                            chunks.extend(self._text_parts(event))
                            usage = event.get("usageMetadata", {})
                            if isinstance(usage, dict):
                                tokens_used = usage.get("totalTokenCount", tokens_used)
                        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
                            # Ignore malformed SSE events, not transport failures.
                            continue
                    answer = "".join(chunks)
                else:
                    data = await response.json(content_type=None)
                    if not isinstance(data, dict):
                        raise AIProviderUnavailable("gemini_invalid_response")
                    candidates = data.get("candidates", [])
                    if not isinstance(candidates, list) or not candidates:
                        raise AIProviderUnavailable("gemini_no_text_candidate")
                    answer = "".join(self._text_parts(data))
                    usage = data.get("usageMetadata", {})
                    if isinstance(usage, dict):
                        tokens_used = usage.get("totalTokenCount")
            except (AIProviderUnavailable, aiohttp.ClientError):
                raise
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
                raise AIProviderUnavailable("gemini_invalid_response") from error
        return answer.strip(), tokens_used


def trim_history(messages, budget=6000):
    """Retain the system instructions, current input and complete recent turns."""
    if len(messages) < 3 or any(m.get("media_parts") or not isinstance(m.get("content"), str)
                               for m in messages):
        return messages
    start = 1 if messages[0].get("role") == "system" else 0
    cut = len(messages) - 1
    for i in range(cut - 1, start - 1, -1):
        item = messages[i]
        if item.get("role") not in ("assistant", "user"):
            return messages
        budget -= len(item.get("content", ""))
        if budget < 0:
            break
        cut = i
    if cut == start:
        return messages
    while cut < len(messages) - 1 and messages[cut].get("role") == "assistant":
        cut += 1
    return messages[:start] + messages[cut:]


class GroqProvider:
    """Groq OpenAI-compatible adapter for PRIME text and image requests.

    The default Qwen model is pinned to avoid silently selecting a paid or
    unsupported model. Groq account quotas still apply and are not guaranteed.
    """

    api_endpoint = GROQ_API_ENDPOINT
    default_model = PROVIDER_MODEL

    # Bound to the running bot loop, shared across requests but not restarts.
    retry_at = WeakKeyDictionary()

    async def complete(self, session, payload: dict, *, timeout_seconds: int):
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            raise AIProviderUnavailable("groq_api_key_missing")
        model = str(os.getenv("PRIME_GROQ_MODEL", "").strip() or self.default_model)
        if model != self.default_model:
            raise AIProviderUnavailable("groq_model_not_allowed")
        messages = []
        for item in payload.get("messages", []):
            if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
                continue
            text = item.get("content", "")
            if not isinstance(text, str):
                raise AIProviderUnavailable("groq_invalid_message")
            media_parts = item.get("media_parts") or []
            if not isinstance(media_parts, list):
                raise AIProviderUnavailable("groq_invalid_media")
            content_parts = []
            if text.strip():
                content_parts.append({"type": "text", "text": text})
            for media in media_parts:
                if not isinstance(media, dict):
                    raise AIProviderUnavailable("groq_invalid_media")
                media_type = media.get("type")
                if media_type == "text":
                    extra = media.get("text")
                    if isinstance(extra, str) and extra.strip():
                        content_parts.append({"type": "text", "text": extra})
                    continue
                if media_type != "image":
                    raise AIProviderUnavailable("groq_media_unsupported")
                mime = str(media.get("mime_type") or "").lower()
                encoded = media.get("data")
                if mime not in {"image/png", "image/jpeg", "image/webp"} or not isinstance(encoded, str) or not encoded:
                    raise AIProviderUnavailable("groq_invalid_media")
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime};base64,{encoded}"},
                })
            if not content_parts:
                continue
            content = content_parts[0]["text"] if len(content_parts) == 1 and content_parts[0]["type"] == "text" else content_parts
            messages.append({"role": item["role"], "content": content})
        if not messages:
            raise AIProviderUnavailable("groq_empty_messages")
        body = {
            "model": model,
            "messages": messages,
            "max_tokens": max(1, min(int(payload.get("max_tokens", 1200)), 4096)),
            "temperature": max(0.0, min(float(payload.get("temperature", 0.4)), 1.5)),
            "stream": False,
        }
        if payload.get("response_format") == "json_object":
            body["response_format"] = {"type": "json_object"}
        effort = str(payload.get("thinking_level") or "medium").lower()
        if effort in {"low", "medium", "high"} and not payload.get("_omit_effort"):
            body["reasoning_effort"] = effort
        async with session.post(
            self.api_endpoint,
            json=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=aiohttp.ClientTimeout(
                total=max(3, min(int(timeout_seconds), 45)), connect=8,
            ),
        ) as response:
            if response.status != 200:
                if response.status == 429:
                    header = getattr(response, "headers", {}).get("Retry-After", "")
                    delay = health.retry_delay(header)
                    loop = asyncio.get_running_loop()
                    deadline = loop.time() + delay
                    self.retry_at[loop] = max(deadline, self.retry_at.get(loop, 0))
                failure = AIProviderUnavailable(
                    f"groq_status_{response.status}",
                    retryable=response.status in RETRYABLE_PROVIDER_STATUSES,
                    status_code=response.status,
                )
                failure.retry_after = getattr(response, "headers", {}).get("Retry-After")
                health.observe_headers(getattr(response, "headers", {}))
                raise failure
            health.observe_headers(getattr(response, "headers", {}))
            try:
                data = await response.json(content_type=None)
            except (aiohttp.ClientError, ValueError, TypeError) as error:
                raise AIProviderUnavailable("groq_invalid_response") from error
        try:
            choices = data.get("choices", []) if isinstance(data, dict) else []
            message = choices[0].get("message", {}) if choices else {}
            answer = message.get("content", "") if isinstance(message, dict) else ""
            if isinstance(answer, list):
                answer = "\\n".join(
                    str(part.get("text", "")) for part in answer
                    if isinstance(part, dict) and isinstance(part.get("text"), str)
                )
            usage = data.get("usage", {}) if isinstance(data, dict) else {}
            tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                raise AIProviderUnavailable("groq_no_text_candidate")
            if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens < 0:
                tokens = None
            return answer.strip(), tokens
        except (IndexError, KeyError, TypeError, AttributeError) as error:
            raise AIProviderUnavailable("groq_invalid_response") from error


class OpenRouterFreeProvider:
    """Strict free-only OpenRouter adapter for text requests.

    The runtime enables this route only when OPENROUTER_API_KEY is configured.
    Prompts are sent to a third-party provider; the router may select among
    eligible free models and does not guarantee availability or response quality.
    """

    api_endpoint = "https://openrouter.ai/api/v1/chat/completions"

    async def complete(self, session, payload: dict, *, timeout_seconds: int):
        api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not api_key:
            raise AIProviderUnavailable("openrouter_api_key_missing")
        # An explicit deployment override wins; otherwise use the validated
        # free-only model selected in the Dashboard settings.
        model = (
            os.getenv("OPENROUTER_FREE_MODEL", "").strip()
            or str(payload.get("model") or "openrouter/free").strip()
        )
        # Hard free-only guard: never allow a configurable paid model through
        # this provider. The OpenRouter free router is accepted, as are explicit
        # model IDs ending in :free. A plain model ID is not proof of zero cost.
        if (
            not model or len(model) > 80
            or (model != "openrouter/free" and not model.endswith(":free"))
        ):
            raise AIProviderUnavailable("openrouter_paid_model_blocked")
        messages = []
        for item in payload.get("messages", []):
            if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
                continue
            # Do not silently discard multimodal inputs and then answer as if
            # they had been analyzed. This adapter is text-only by design.
            if item.get("media_parts"):
                raise AIProviderUnavailable("openrouter_text_only")
            content = item.get("content", "")
            if not isinstance(content, str):
                raise AIProviderUnavailable("openrouter_invalid_message")
            # Keep adjacent same-role messages readable and compatible across
            # the previous Gemini adapter and OpenRouter's chat-completions API.
            if messages and messages[-1]["role"] == item["role"]:
                messages[-1]["content"] += "\n" + content
            else:
                messages.append({"role": item["role"], "content": content})
        if not messages:
            raise AIProviderUnavailable("openrouter_empty_messages")
        body = {
            "model": model,
            "messages": messages,
            "max_tokens": max(1, min(int(payload.get("max_tokens", 1200)), 1600)),
            "temperature": max(0.0, min(float(payload.get("temperature", 0.7)), 1.5)),
            "stream": False,
        }
        async with session.post(
            self.api_endpoint,
            json=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://prime-panel.discloud.app"),
                "X-Title": "AIGES Discord Bot",
            },
            timeout=aiohttp.ClientTimeout(
                total=max(3, min(int(timeout_seconds), 45)), connect=8,
            ),
        ) as response:
            health.observe_headers(getattr(response, "headers", {}))
            if response.status != 200:
                failure = AIProviderUnavailable(
                    f"openrouter_status_{response.status}",
                    retryable=response.status in FALLBACK_PROVIDER_STATUSES,
                    status_code=response.status,
                )
                failure.retry_after = getattr(response, "headers", {}).get("Retry-After")
                raise failure
            try:
                data = await response.json(content_type=None)
            except (aiohttp.ClientError, ValueError, TypeError) as error:
                raise AIProviderUnavailable("openrouter_invalid_response") from error
        try:
            choices = data.get("choices", []) if isinstance(data, dict) else []
            message = choices[0].get("message", {}) if choices else {}
            answer = message.get("content", "") if isinstance(message, dict) else ""
            usage = data.get("usage", {}) if isinstance(data, dict) else {}
            tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
            if not isinstance(answer, str) or not answer.strip():
                raise AIProviderUnavailable("openrouter_no_text_candidate")
            if isinstance(tokens, bool) or not isinstance(tokens, int) or tokens < 0:
                tokens = None
            return answer.strip(), tokens
        except (IndexError, KeyError, TypeError, AttributeError) as error:
            raise AIProviderUnavailable("openrouter_invalid_response") from error


async def request_with_openrouter_fallback(
    session, payload: dict, *, timeout_seconds: float, retry_count: int,
    logger, allow_fallback: bool = False,
) -> tuple[str, int | None]:
    """Route text requests through a verified free model only; never call paid Gemini."""
    total_budget = max(3.0, min(float(timeout_seconds), 120.0))
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    # Free-only is the default and intentionally cannot be disabled by an
    # environment flag. Gemini API calls can become billable when account
    # billing/quotas change, so they are not invoked in this route.
    fallback_enabled = bool(api_key and allow_fallback)
    if not fallback_enabled:
        raise AIProviderUnavailable("no_free_text_provider_configured", status_code=503)
    if any(
        isinstance(message, dict) and message.get("media_parts")
        for message in payload.get("messages", [])
    ):
        raise AIProviderUnavailable("openrouter_text_only")
    fallback = OpenRouterFreeProvider()
    try:
        return await fallback.complete(
            session, payload, timeout_seconds=max(3, min(int(total_budget), 45)),
        )
    except (AIProviderUnavailable, aiohttp.ClientError, asyncio.TimeoutError) as error:
        logger.warning(
            "[AI] Free OpenRouter route unavailable (%s); no paid provider will be attempted.",
            str(error)[:100],
        )
        raise


async def complete_with_retries(
    session, payload: dict, *, provider: GeminiProvider,
    timeout_seconds: int, retry_count: int,
) -> tuple[str, int | None]:
    retries = max(0, min(int(retry_count), 3))
    for attempt in range(retries + 1):
        try:
            return await provider.complete(
                session, payload, timeout_seconds=timeout_seconds,
            )
        except AIProviderUnavailable as error:
            if (error.status_code == 429 or getattr(error, "retry_after", None)
                    or not error.retryable or attempt >= retries):
                raise
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if attempt >= retries:
                raise
        await asyncio.sleep(min(0.5 * (2 ** attempt), 2.0))
    raise AIProviderUnavailable("provider_request_failed")


async def request_with_gemini_openrouter_fallback(
    session, payload: dict, *, timeout_seconds: float, retry_count: int,
    logger, allow_fallback: bool = False, primary_provider=None,
    allow_gemini_fallback: bool = False, allow_groq: bool = True,
    allow_cloudflare: bool = False, xkiro_model=None, chat_order=None, guild_id=None, only_provider=None,
    allow_explabs: bool = False,
) -> tuple[str, int | None, str, str]:
    """Select among eligible providers within a shared deadline.

    Each provider receives an isolated payload and a bounded share of one
    caller-visible deadline. Binary media is never silently dropped: Groq
    accepts supported images, OpenRouter is text-only, and Gemini handles the
    remaining multimodal types when explicitly enabled.
    """
    request_payload = copy.deepcopy(payload)
    messages = request_payload.get("messages", [])
    binary_media = [
        part
        for message in messages if isinstance(message, dict)
        for part in (message.get("media_parts") or [])
        if isinstance(part, dict) and part.get("type") not in {"text"}
    ]
    groq_media_supported = all(
        part.get("type") == "image"
        and str(part.get("mime_type") or "").lower() in {"image/png", "image/jpeg", "image/webp"}
        for part in binary_media
    )
    attempts = []
    loop = asyncio.get_running_loop()
    xkiro_enabled = (isinstance(xkiro_model, str) and xkiro_model in xkiro.MODELS and xkiro.configured()
                     and not binary_media and not payload.get("response_format"))
    explabs_enabled = (allow_explabs and experiential.configured() and not binary_media
                       and not payload.get("response_format") and not payload.get("tools"))
    if (allow_groq and groq_media_supported and os.getenv("GROQ_API_KEY", "").strip()
            and (primary_provider is None or type(primary_provider) is GroqProvider)
            and loop.time() < GroqProvider.retry_at.get(loop, 0)):
        allow_groq = False
        if not ((allow_fallback and os.getenv("OPENROUTER_API_KEY", "").strip() and not binary_media)
                or (allow_cloudflare and cloudflare.configured() and not binary_media)
                or xkiro_enabled or explabs_enabled
                or (allow_gemini_fallback and os.getenv("GEMINI_API_KEY", "").strip())):
            raise AIProviderUnavailable("groq_status_429", status_code=429)
    if allow_groq and os.getenv("GROQ_API_KEY", "").strip() and groq_media_supported:
        attempts.append(("Groq", PROVIDER_MODEL, primary_provider or GroqProvider()))
    if (
        allow_fallback
        and os.getenv("OPENROUTER_API_KEY", "").strip()
        and not binary_media
    ):
        attempts.append((
            "OpenRouter Free",
            os.getenv("OPENROUTER_FREE_MODEL", "").strip() or "openrouter/free",
            OpenRouterFreeProvider(),
        ))
    if allow_cloudflare and cloudflare.configured() and not binary_media and not payload.get("response_format"):
        attempts.append(("Cloudflare Workers AI", cloudflare.model_name(), cloudflare.CloudflareProvider()))
    if xkiro_enabled:
        attempts.append(("xKiro", xkiro_model, xkiro.XKiroProvider()))
    if explabs_enabled:
        attempts.append(("Experiential Labs", experiential.model_name(), experiential.ExperientialProvider()))
    if allow_gemini_fallback and os.getenv("GEMINI_API_KEY", "").strip():
        gemini_model = (
            os.getenv("PRIME_GEMINI_FALLBACK_MODEL", "").strip()
            or GEMINI_FALLBACK_MODEL
        )
        if not gemini_model.startswith("gemini-") or len(gemini_model) > 100:
            raise AIProviderUnavailable("gemini_fallback_model_invalid")
        attempts.append(("Google Gemini", gemini_model, GeminiProvider()))

    if only_provider:
        attempts = [attempt for attempt in attempts if health.KEYS[attempt[0]] == only_provider]
    if not attempts:
        if os.getenv("GEMINI_API_KEY", "").strip() and not allow_gemini_fallback:
            raise AIProviderUnavailable("gemini_fallback_disabled")
        raise AIProviderUnavailable("no_free_provider_configured")

    total_budget = max(0.1, min(float(timeout_seconds), 90.0))
    deadline = loop.time() + total_budget
    last_error = None
    async with asyncio.timeout(total_budget):
        for index in range(min(len(attempts), 3)):
            remaining = deadline - loop.time()
            if remaining <= 0.05:
                break
            available = [a for a in attempts if health.circuit(*a[:2]).available(loop.time())
                         and (a[0] != "xKiro" or xkiro.has_capacity(a[1]))]
            if not available:
                if last_error:
                    break
                if all(a[0] == "xKiro" for a in attempts) and xkiro.quota_wait():
                    raise xkiro.quota_error()
                states = [health.circuit(*a[:2]) for a in attempts]
                if all(state.cooldown_until > loop.time() for state in states):
                    raise AIProviderUnavailable("provider_cooldown", status_code=min(states, key=lambda s: s.cooldown_until).status)
                raise AIProviderUnavailable("provider_capacity", status_code=503)
            attempt = health.choose(available, chat_order) if chat_order is not None else available[0]
            attempts.remove(attempt)
            name, model, adapter = attempt
            state = health.circuit(name, model)
            # Leave a meaningful window for a healthy fallback without waiting on
            # every route for the entire request timeout.
            provider_budget = remaining if len(available) == 1 or index == 2 else min(remaining * .6, 12)
            provider_payload = copy.deepcopy(request_payload)
            provider_payload["model"] = model
            started = loop.time()
            token = health.begin(state)
            outcome, tokens, cancelled = None, None, False
            try:
                async with asyncio.timeout(provider_budget):
                    if name in {"OpenRouter Free", "Cloudflare Workers AI", "xKiro", "Experiential Labs"}:
                        answer, tokens = await adapter.complete(
                            session, provider_payload,
                            timeout_seconds=max(3, int(provider_budget)),
                        )
                    else:
                        try:
                            answer, tokens = await complete_with_retries(
                                session, provider_payload, provider=adapter,
                                timeout_seconds=max(3, int(provider_budget)),
                                retry_count=0 if len(available) > 1 else min(1, retry_count),
                            )
                        except AIProviderUnavailable as exc:
                            if name != "Groq" or binary_media:
                                raise
                            if exc.status_code == 400:
                                # Preserve JSON mode, safety instructions and the model pin.
                                provider_payload["_omit_effort"] = True
                            elif exc.status_code == 413 and not provider_payload.get("response_format"):
                                reduced = trim_history(messages, 800)
                                if len(reduced) == len(messages):
                                    raise
                                provider_payload["messages"] = reduced
                            else:
                                raise
                            answer, tokens = await adapter.complete(
                                session, provider_payload, timeout_seconds=max(3, int(provider_budget))
                            )
                if not isinstance(answer, str) or not answer.strip():
                    raise AIProviderUnavailable(f"{name.lower().replace(' ', '_')}_empty_response")
                return answer.strip(), tokens, name, model
            except (AIProviderUnavailable, aiohttp.ClientError, asyncio.TimeoutError) as error:
                last_error = outcome = error
                try:
                    error.provider_name = name
                    error.provider_model = model
                except Exception:
                    pass
                logger.warning(
                    "[AI] Provider %s/%s unavailable (%s); checking next configured route.",
                    name, model, str(error)[:100] if isinstance(error, AIProviderUnavailable) else type(error).__name__,
                )
                continue
            except asyncio.CancelledError:
                cancelled = True
                raise
            except Exception as error:
                outcome = error
                raise
            finally:
                health.finish(state, token, guild_id=guild_id, name=name, model=model,
                              elapsed=loop.time()-started, error=outcome, tokens=tokens,
                              fallback=index > 0, cancelled=cancelled)
    if last_error is not None:
        raise last_error
    raise AIProviderUnavailable("provider_stack_timeout")


async def request_with_fallback(
    session, payload: dict, *, timeout_seconds: float, retry_count: int,
    complete, logger,
) -> tuple[str, int | None]:
    """Try the primary model and fallback within one caller-visible time budget."""
    total_budget = max(0.01, float(timeout_seconds))
    requested_retries = max(0, min(int(retry_count), 3))
    primary_share = 0.70
    primary_budget = total_budget * primary_share
    fallback_budget = total_budget - primary_budget

    # Allocate the primary window across all configured retries and their
    # exponential backoff. For very short total budgets, reduce the retry
    # count rather than assigning each request an unusably tiny timeout.
    effective_retries = requested_retries

    def backoff_budget(count: int) -> float:
        return sum(min(0.5 * (2 ** attempt), 2.0) for attempt in range(count))

    while effective_retries > 0:
        planned_backoff = backoff_budget(effective_retries)
        attempt_timeout = (
            primary_budget - planned_backoff
        ) / (effective_retries + 1)
        if attempt_timeout >= 0.25:
            break
        effective_retries -= 1

    retry_backoff_budget = backoff_budget(effective_retries)
    per_attempt_timeout = max(
        0.01,
        (primary_budget - retry_backoff_budget) / (effective_retries + 1),
    )

    # Keep one overall deadline, but reserve explicit time for fallback. Each
    # primary attempt gets only a slice of the primary budget, so retries cannot
    # consume the entire timeout and silently prevent the fallback from running.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_budget
    try:
        async with asyncio.timeout(total_budget):
            try:
                async with asyncio.timeout(primary_budget):
                    return await complete(
                        session, payload,
                        timeout_seconds=per_attempt_timeout,
                        retry_count=effective_retries,
                    )
            except AIProviderUnavailable as primary_error:
                if (
                    primary_error.status_code not in FALLBACK_PROVIDER_STATUSES
                    or payload["model"] == FALLBACK_PROVIDER_MODEL
                ):
                    raise
                logger.warning(
                    "[AI] Gemini model %s returned a retryable API status; "
                    "trying fallback model %s.",
                    payload["model"], FALLBACK_PROVIDER_MODEL,
                )
            except asyncio.TimeoutError:
                if payload["model"] == FALLBACK_PROVIDER_MODEL:
                    raise
                logger.warning(
                    "[AI] Gemini primary model %s timed out within its budget; "
                    "trying fallback model %s.",
                    payload["model"], FALLBACK_PROVIDER_MODEL,
                )
            except aiohttp.ClientError as primary_transport_error:
                if payload["model"] == FALLBACK_PROVIDER_MODEL:
                    raise
                logger.warning(
                    "[AI] Gemini primary model %s had a transport error (%s); "
                    "trying fallback model %s.",
                    payload["model"],
                    type(primary_transport_error).__name__,
                    FALLBACK_PROVIDER_MODEL,
                )

            remaining = max(0.01, deadline - loop.time())
            # The reserved share is an upper bound, not extra time past the
            # request deadline. This also keeps short custom test budgets valid.
            fallback_timeout = min(fallback_budget, remaining)
            payload["model"] = FALLBACK_PROVIDER_MODEL
            return await complete(
                session, payload, timeout_seconds=fallback_timeout,
                retry_count=0,
            )
    except asyncio.TimeoutError:
        logger.warning(
            "[AI] Gemini primary and fallback exceeded total budget %.2fs.",
            total_budget,
        )
        raise
