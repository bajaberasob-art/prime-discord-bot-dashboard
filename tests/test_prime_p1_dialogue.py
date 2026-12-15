"""End-to-end routing with synthetic messages, no Discord credentials."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from prime_p1_dialogue import conversation_reply, checked_chat
from prime_p1_local import parse_local_intent, strip_p1_wake
from prime_p1_router import local_preview
from prime_p1_semantic import decode
from scripts.p1_preflight import simulate, proposal, MENTION, active


class DialogueTests(unittest.IsolatedAsyncioTestCase):
    async def test_screenshot_without_model_or_with_wrong_action(self):
        for text in ("اقلك عندي سؤال مهم جدا\nواحد زائد واحد يساوي كم؟",
                     "١+١=؟", "۱ + ۱ ؟", "1+1=?", "واحد زايد واحد كم",
                     "1+1=?\nما تحس انك قليل الادب"):
            for raw in (None, proposal("clear", 20), proposal("ban")):
                with self.subTest(text=text, raw=raw):
                    self.assertIn("1 + 1 = 2", await simulate(text, raw=raw))
        for _ in range(4):
            self.assertIn("تفضّل", await simulate("اقلك عندي سؤال مهم جدا", raw=proposal("lock")))
        self.assertEqual("ignored", await simulate("1+1", addressed=False))
        self.assertIn("حقك علي", await simulate("ما تحس انك قليل الادب"))

    def test_bounded_math(self):
        for question, answer in (("كم ناتج ٢٫٥ ضرب ٤؟", "= 10"), ("ثمانية ناقص تسعة", "= -1"),
                                 ("١٠ ÷ ٠", "صفر"), ("كم 1/3", "≈ 0.333333333333"),
                                 ("اثنين في ثلاثة", "= 6"), ("12/4", "= 3")):
            self.assertIn(answer, conversation_reply(question))
        for invalid in ("2**5", "1+1\nنظف 20", "احسب 10+2 ثم قفل الشات",
                        "9"*301, "1234567890123+2", "__import__('os')", "1/0 + 1", ".5+1"):
            self.assertIsNone(conversation_reply(invalid))

    async def test_question_and_real_untimeout(self):
        for text in (f"عيش {MENTION}؟!", f"فك الكتم {MENTION}？！", f"عيش {MENTION}؟."):
            self.assertNotIn(await simulate(text), ("dispatch", "confirm"))
        self.assertEqual("confirm", await simulate("عيش " + MENTION))
        self.assertEqual("confirm", await simulate(MENTION, pending=True, addressed=False))
        _, prompt = strip_p1_wake("برايم؟ قفل الشات")
        self.assertNotEqual(parse_local_intent(prompt, addressed=True).status, "ready")

    async def test_preview_matches_chat(self):
        with patch("prime_ai_control.get_control_settings", AsyncMock(return_value={"config":{}})):
            for text in ("برايم ١+١", "برايم عيش " + MENTION + "؟!"):
                preview = await local_preview(None, NS(id=1), None, NS(name="test"), text)
                self.assertEqual(preview["steps"], [])
                if "١" in text:
                    self.assertIn("= 2", preview["clarification"])

    def test_direction_and_amount_must_match(self):
        for prompt, action, value in (("افتح الشات", "lock", None), ("قفل الشات", "unlock", None),
                                     ("شيل عشرين رسالة", "clear", 10),
                                     ("ريحنا من " + MENTION + " 10 دقائق ونص", "timeout", 10)):
            self.assertFalse(active(decode(proposal(action,value), prompt)))
        self.assertEqual("profile", decode('{"kind":"entry","name":"profile"}',
                                            "ودي افتح بروفايلي").entry)
        self.assertFalse(active(decode('{"kind":"game","name":"مافيا"}', "أحب مافيا")))

    def test_generated_claims(self):
        for text in ("تَمَّ **حظر** العضو", "أنت غـبي", "هذي المرة الرابعة", "حذفت الرسائل", "يا غ\u200bبي"):
            self.assertNotEqual(checked_chat(text), text)
        self.assertEqual("هلا والله", checked_chat("هلا والله"))

