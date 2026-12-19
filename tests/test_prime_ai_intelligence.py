import unittest

import prime_ai_intelligence
import prime_ai_persistence


class TestPrimeAIIntelligence(unittest.TestCase):
    def test_semantic_probe_skips_ordinary_chat(self):
        self.assertFalse(
            prime_ai_intelligence.should_probe_semantic_action(
                "وش رايك في الاسم الجديد؟",
                [{"role": "user", "content": "تكلم معي عن التصميم"}],
            )
        )

    def test_semantic_probe_catches_direct_and_indirect_commands(self):
        self.assertTrue(
            prime_ai_intelligence.should_probe_semantic_action(
                "غير اسم القناة"
            )
        )
        self.assertTrue(
            prime_ai_intelligence.should_probe_semantic_action(
                "خلها مثل قبل",
                [{"role": "user", "content": "غير اسم القناة إلى الأخبار"}],
            )
        )
        self.assertTrue(
            prime_ai_intelligence.should_probe_semantic_action(
                "دقيقة وحدة؟",
                [{"role": "user", "content": "اعط f7lgoat تايم اوت"}],
            )
        )
        self.assertTrue(
            prime_ai_intelligence.should_probe_semantic_action(
                "خله ساعة",
                [{"role": "user", "content": "ميوت f7lgoat"}],
            )
        )
        self.assertFalse(
            prime_ai_intelligence.should_probe_semantic_action(
                "دقيقة وحدة؟",
                [{"role": "user", "content": "وش رأيك في التصميم؟"}],
            )
        )
        self.assertTrue(prime_ai_persistence.is_follow_up("دقيقة وحدة؟"))
        self.assertTrue(prime_ai_persistence.is_follow_up("خله ساعة"))

    def test_semantic_probe_covers_every_registered_discord_action_family(self):
        # Regression matrix for the 19 registered server-action tools.
        requests = (
            "أرسل رسالة في العام",
            "رد على رسالة العضو",
            "حط تفاعل على الرسالة",
            "عدل رسالة PRIME",
            "احذف رسالة PRIME",
            "أنشئ قناة جديدة",
            "غير اسم القناة",
            "غير لقب خالد",
            "احذف القناة",
            "اقفل القناة للقراءة فقط",
            "أنشئ رتبة جديدة",
            "غير لون رتبة المشرف",
            "احذف رتبة قديمة",
            "عط خالد رتبة مشرف",
            "شيل رتبة مشرف من خالد",
            "اسكت خالد لمدة دقيقة",
            "اطرد خالد من السيرفر",
            "احظر خالد",
            "فك الحظر عن خالد",
        )
        for request in requests:
            with self.subTest(request=request):
                self.assertTrue(
                    prime_ai_intelligence.should_probe_semantic_action(request)
                )

    def test_semantic_probe_ignores_common_arabic_substrings(self):
        self.assertFalse(
            prime_ai_intelligence.should_probe_semantic_action(
                "خلني أفكر شوي قبل أرد عليك"
            )
        )
    def test_semantic_probe_does_not_promote_unrelated_pronoun_chat(self):
        self.assertFalse(
            prime_ai_intelligence.should_probe_semantic_action(
                "هذا ممتاز",
                [{"role": "user", "content": "شرح لي الفكرة"}],
            )
        )

    def test_repetition_guard_detects_same_answer_without_extra_api_call(self):
        conversation = [
            {"role": "assistant", "content": "تم تعديل القناة بنجاح ويمكنك الآن استخدامها."},
        ]
        self.assertTrue(
            prime_ai_intelligence.response_repeats_recent(
                "تم تعديل القناة بنجاح ويمكنك الآن استخدامها.",
                conversation,
            )
        )

    def test_repetition_guard_allows_different_answer(self):
        conversation = [
            {"role": "assistant", "content": "تم تعديل القناة بنجاح ويمكنك الآن استخدامها."},
        ]
        self.assertFalse(
            prime_ai_intelligence.response_repeats_recent(
                "القناة أصبحت جاهزة، وتقدر تستخدمها الآن.",
                conversation,
            )
        )

    def test_preference_signals_are_low_risk_and_explicit(self):
        self.assertEqual(
            prime_ai_intelligence.extract_preference_signals(
                "رد علي باختصار وبدون إيموجي وبالعربي"
            ),
            {
                "response_length": "short",
                "emoji_usage": 0,
                "language": "Arabic",
            },
        )

    def test_topic_storage_uses_allowlisted_categories_not_chat_text(self):
        self.assertEqual(
            prime_ai_intelligence._extract_topic("تصميم هوية PRIME"),
            "design",
        )
        self.assertEqual(
            prime_ai_intelligence._extract_topic("بريدي وكلمة مروري السرية"),
            "",
        )


if __name__ == "__main__":
    unittest.main()
