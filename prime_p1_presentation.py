"""Local P1 presentation and explicitly isolated general-knowledge fallback."""
from __future__ import annotations

import asyncio
import io
import logging
import re
import time

import discord
from prime_p1_local import normalize

log = logging.getLogger(__name__)
# Only these server-independent questions may leave the bot. Never pass through
# arbitrary Discord text, user names, messages, files, memory or source excerpts.
_GENERAL = {
    "ما هو الذكاء الاصطناعي": "اشرح مفهوم الذكاء الاصطناعي باختصار.",
    "ما هو ديسكورد": "اشرح ما هو تطبيق Discord باختصار.",
    "ما هو الانترنت": "اشرح مفهوم الإنترنت باختصار.",
    "ما هي البرمجة": "اشرح مفهوم البرمجة باختصار.",
    "ما هو بايثون": "اشرح ما هي لغة Python باختصار.",
    "ما هي الشبكات": "اشرح مفهوم شبكات الحاسوب باختصار.",
}


def general_question(prompt):
    text = normalize(prompt)
    return _GENERAL.get(text.removeprefix("سؤال عام ").strip())


def persona_greeting(config):
    name = config.get("local_name", "P1")
    tone = config.get("local_tone", "friendly")
    return {
        "formal": f"مرحباً، أنا {name}. كيف يمكنني مساعدتك؟",
        "gaming": f"هلا! معك {name}، جاهز للمساعدة.",
        "friendly": f"هلا، معك {name}. وش تحتاج؟",
    }.get(tone, f"معك {name}. كيف أساعدك؟")


def render_card(body, name="P1", color="#6366F1"):
    """Bounded local PNG; fall back to text if Arabic shaping/font is missing."""
    from PIL import Image, ImageDraw, ImageFont, features
    from game_engine import _font, draw_arabic_text, arabic_reshaper, get_display
    if not features.check("raqm") and not (arabic_reshaper and get_display):
        raise RuntimeError("Arabic shaping unavailable")
    font, heading = _font(34), _font(46, bold=True)
    if not isinstance(font, ImageFont.FreeTypeFont):
        raise RuntimeError("Arabic font unavailable")
    if len(body) > 850:
        raise ValueError("Prefer complete text to a truncated card")
    # Render at mobile-readable size. Each line is wrapped before bidi shaping.
    width, margin = 900, 56
    image = Image.new("RGB", (width, 200), "#101521")
    draw = ImageDraw.Draw(image)
    lines = []
    for paragraph in body.splitlines():
        current = ""
        for word in paragraph.split():
            proposed = (current + " " + word).strip()
            if draw.textlength(proposed, font=font) > width - 2 * margin:
                if not current or draw.textlength(word, font=font) > width - 2 * margin:
                    raise ValueError("Unbreakable text")
                lines.append(current)
                current = word
            else:
                current = proposed
        if current:
            lines.append(current)
    if not lines or len(lines) > 18:
        raise ValueError("Prefer text for long content")
    image = Image.new("RGB", (width, 190 + 58 * len(lines)), "#101521")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, image.height - 20), radius=24, fill="#182131")
    draw.rectangle((width - 32, 44, width - 24, image.height - 44), fill=color)
    draw_arabic_text(draw, (width-margin, 50), name, font=heading, anchor="ra", fill="#FFFFFF")
    for i, line in enumerate(lines):
        draw_arabic_text(draw, (width-margin, 145+58*i), line, font=font, anchor="ra", fill="#F0F3FA")
    out = io.BytesIO()
    image.save(out, "PNG")
    out.seek(0)
    return out


async def send_knowledge(actor, answer, config):
    """Send only to the requester; keep clickable links and exact text as caption."""
    kwargs = {"allowed_mentions": discord.AllowedMentions.none()}
    name = config.get("local_name", "P1")
    style = config.get("local_format", "text")
    color = config.get("local_color", "#6366F1")
    if style == "embed":
        return await actor.send(embed=discord.Embed(title=name, description=answer, color=int(color[1:], 16)), **kwargs)
    if style == "image":
        # Do not render links/Discord markup; retain the entire original answer
        # as accessible message text, including links and timestamp markup.
        body = re.sub(r"https?://\S+|<[@#][!&]?\d+>|<t:\d+:[A-Za-z]>", "", answer)
        body = body.replace("**", "").strip()
        try:
            out = await asyncio.to_thread(render_card, body, name, color)
        except Exception:
            log.debug("P1 card unavailable; using text", exc_info=True)
        else:
            return await actor.send(answer, file=discord.File(out, filename="p1-answer.png"), **kwargs)
    return await actor.send(answer, **kwargs)


async def isolated_general_answer(bot, guild_id, prompt, config):
    """Explicit opt-in, fixed public question, free provider, no tools/context."""
    if not config.get("natural_commands", {}).get("local_general_fallback", False):
        return None
    question = general_question(prompt)
    if not question:
        return None
    import prime_ai_control
    import prime_ai_service as service
    import os
    started = time.monotonic()
    if (await prime_ai_control.check_usage_budget(guild_id)).get("exceeded"):
        return None
    session = getattr(bot, "session", None)
    if session is None or getattr(session, "closed", False):
        return None
    payload = {
        "model": prime_ai_control.PRIMARY_PROVIDER_MODEL,
        "messages": [{"role": "system", "content": "أجب بالعربية باختصار عن السؤال العام فقط. لا تنفذ أي إجراءات."},
                     {"role": "user", "content": question}],
        "temperature": 0.3, "max_tokens": 250, "stream": False,
    }
    try:
        async with service._PROVIDER_GATE.slot():
            answer, tokens, provider, model = await service.request_with_gemini_openrouter_fallback(
                session, payload, timeout_seconds=12, retry_count=0, logger=log,
                primary_provider=service.GROQ_PROVIDER,
                allow_fallback=bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
                allow_gemini_fallback=False)
        await prime_ai_control.record_request(guild_id, None, None, skill="p1_general", mode="CHAT",
            result="success", latency_ms=int((time.monotonic()-started)*1000),
            tokens_used=tokens, provider=provider, model=model)
        return "إجابة عامة من المزود الاحتياطي:\n" + str(answer)[:1500]
    except Exception:
        log.warning("P1 general fallback unavailable", exc_info=True)
        return None
