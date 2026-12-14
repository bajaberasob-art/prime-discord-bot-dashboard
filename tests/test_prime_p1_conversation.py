"""V2 privacy, approved correction, aggregate measurement and context tests."""
import unittest
from prime_p1_conversation import ChatContext, feedback, feedback_rows, observe, snapshot
from prime_p1_registry import approved_query, validate_read_aliases, catalog


class ConversationTests(unittest.TestCase):
    def test_scope_and_expiration(self):
        clock = [0]
        memory = ChatContext(clock=lambda: clock[0])
        key = (1, 2, 3)
        memory.put(key, "اشرح البرمجة", "البرمجة كتابة تعليمات")
        self.assertEqual(len(memory.get(key)), 1)
        for other in ((2, 2, 3), (1, 4, 3), (1, 2, 4)):
            self.assertEqual(memory.get(other), ())
        clock[0] = 181
        self.assertEqual(memory.get(key), ())
        memory.put(key, "hello", "hi")
        memory.clear(key)
        self.assertEqual(memory.get(key), ())

    def test_private_identifiers_not_retained(self):
        memory = ChatContext()
        memory.put((1, 2, 3), "رسالة <@123456789012345678>", "هلا")
        self.assertEqual(memory.get((1, 2, 3)), ())
        self.assertFalse(feedback(101, "token abc", "clarify"))
        self.assertTrue(feedback(101, "وين قائمة الخدمات", "clarify"))
        self.assertEqual(feedback_rows(101)[0]["phrase"], "وين قائمة الخدمات")
        self.assertEqual(feedback_rows(102), [])

    def test_approved_read_aliases_not_actions(self):
        raw = "وين خدماتكم الحلوة=applications"
        self.assertEqual(approved_query("وين خدماتكم الحلوة", raw), "التقديم")
        self.assertIsNone(approved_query("شي ثاني", raw))
        for invalid in ("شي=ban", "قفل الشات=rules", "abc=rules\nabc=events"):
            with self.subTest(raw=invalid), self.assertRaises(ValueError):
                validate_read_aliases(invalid)
        self.assertIn("timeout", catalog()["actions"])

    def test_metrics_are_guild_scoped_and_not_accuracy(self):
        observe(301, "chat", 100)
        observe(301, "clarify", 300)
        result = snapshot(301)
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["average_ms"], 200)
        self.assertEqual(result["recognized_pct"], 50)
        self.assertEqual(snapshot(302)["total"], 0)
