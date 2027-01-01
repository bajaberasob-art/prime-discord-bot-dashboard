"""Fast SOCIAL behavior tests do not require a model or Discord."""
import unittest
from prime_ai import public_chat, social


class Social(unittest.TestCase):
    def setUp(self):
        self.now = 1000.
        self.attention = social.Attention(clock=lambda: self.now, maximum_rooms=2)
        self.cfg = social.normalize()
        self.key = (1, 2)

    def begin(self, text, member=1, **kwargs):
        return self.attention.begin(self.key, member, 42, text, self.cfg, **kwargs)

    def test_settings_strict_and_response_limits(self):
        for value in ({"length": True}, {"humor": 101}, {"attention": "wrong"}, {"memory": 1},
                      {"style": []}, {"evil": True}, {"room_cooldown": 0}):
            with self.assertRaises(ValueError):
                social.normalize(value)
        self.assertEqual(social.reply_chars(social.normalize({"length": 0})), 120)
        self.assertEqual(social.reply_tokens(social.normalize({"length": 100})), 180)
        self.assertTrue(social.normalize({"style": "formal"})["memory"])

    def test_smart_silence_and_continuation(self):
        self.cfg["initiative"] = 0
        self.assertIsNone(self.begin("وش صار؟", human_reply=True))
        self.assertIsNone(self.begin("هذا خبر عادي"))
        first = self.begin("وش علومك؟")
        self.assertIsNotNone(first)
        self.assertIsNone(self.begin("هلا", member=2))
        self.attention.finish(first, "reply")
        self.now += 9
        turn = self.begin("نكمل السالفة")
        self.assertIsNotNone(turn)
        self.attention.finish(turn, "reply")
        self.assertEqual(self.attention.snapshot(self.key)["replied"], 2)

    def test_addressed_mode_and_per_room_isolation(self):
        self.cfg["attention"] = "addressed"
        self.assertIsNone(self.begin("وش علومك؟"))
        turn = self.begin("هلا", addressed=True)
        self.assertIsNotNone(turn)
        self.assertEqual(self.attention.snapshot((2, 2))["seen"], 0)
        self.attention.finish(turn, "reply")
        self.assertIsNone(self.begin("هلا", addressed=True))
        self.assertIsNotNone(self.begin("هلا", addressed=True, explicit=True))

    def test_anti_spam_and_measurement(self):
        self.cfg.update(attention="all", room_cooldown=4, member_cooldown=8)
        first = self.begin("same message")
        self.now += .75
        self.attention.record_usage(self.key, 123)
        self.attention.finish(first, "reply")
        self.now += 9
        self.assertIsNone(self.begin("same message"))
        second = self.begin("another")
        self.attention.finish(second, "error")
        m = self.attention.snapshot(self.key)
        self.assertEqual((m["replied"],m["skipped"],m["errors"],m["avg_ms"],m["tokens"]), (1,1,1,750,123))
        self.assertEqual(m["active"], 0)

    def test_mood_and_history_do_not_use_private_names(self):
        cfg = social.normalize({"style":"formal","humor":0,"length":0})
        prompt = public_chat.system_prompt({}, {}, "", config=cfg, prompt="عندي مشكلة")
        self.assertIn("بلا مزاح", prompt)
        self.assertIn("120", prompt)
        history = [{"role":"user","content":"old"}] * 20
        self.assertEqual(public_chat.compact_history(history, 2, lambda s,n:s[:n], summarize=False), (history[-2:], ""))


if __name__ == "__main__":
    unittest.main()
