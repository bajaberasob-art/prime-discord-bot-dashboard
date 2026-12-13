import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from prime_p1_presentation import general_question, persona_greeting, send_knowledge
from prime_p1_digest import old_waiting_count, send_daily_digest


class PresentationTests(unittest.IsolatedAsyncioTestCase):
    def test_fixed_general_questions(self):
        self.assertEqual(general_question("ما هو الإنترنت؟"), "اشرح مفهوم الإنترنت باختصار.")
        self.assertIsNone(general_question("ما هو الإنترنت؟ @member"))
        self.assertIsNone(general_question("اقرأ قنوات الإدارة"))
        self.assertIsNone(general_question("ما هو الإنترنت؟ 123456789012345678"))

    def test_persona(self):
        self.assertIn("PRIME", persona_greeting({"local_name": "PRIME", "local_tone": "formal"}))
        self.assertNotEqual(persona_greeting({"local_tone": "formal"}), persona_greeting({"local_tone": "gaming"}))

    async def test_image_failure_preserves_exact_text(self):
        actor = NS(send=AsyncMock())
        answer = "القوانين\nhttps://discord.com/channels/1/2/3"
        with patch("prime_p1_presentation.render_card", side_effect=RuntimeError):
            await send_knowledge(actor, answer, {"local_format": "image"})
        self.assertEqual(actor.send.await_args.args[0], answer)
        self.assertNotIn("file", actor.send.await_args.kwargs)

    async def test_embed_preserves_links(self):
        actor = NS(send=AsyncMock())
        await send_knowledge(actor, "https://discord.com/channels/1/2/3", {"local_format": "embed"})
        self.assertIn("https://discord.com/", actor.send.await_args.kwargs["embed"].description)


class DigestTests(unittest.IsolatedAsyncioTestCase):
    def test_waiting_threshold(self):
        now = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
        self.assertEqual(old_waiting_count([
            {"status": "waiting_staff", "opened_at": "2026-12-12T11:00:00+00:00"},
            {"status": "waiting_staff", "opened_at": "2026-12-13T11:00:00+00:00"},
            {"status": "closed", "opened_at": "2026-12-01T00:00:00+00:00"},
            {"status": "waiting_staff", "opened_at": "bad"},
        ], now), 1)

    async def test_digest_disabled_and_duplicate(self):
        with patch("prime_p1_digest.claim_daily_digest", new_callable=AsyncMock, return_value=False) as claim:
            guild = NS(id=1)
            self.assertFalse(await send_daily_digest(guild, {}))
            claim.assert_not_awaited()
            self.assertFalse(await send_daily_digest(guild, {"natural_commands": {"local_digest": True}}))
            claim.assert_awaited_once()
