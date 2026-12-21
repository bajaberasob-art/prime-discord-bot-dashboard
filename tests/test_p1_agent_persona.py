import unittest

from prime_ai.agent_persona import guidance


class TestAgentPersona(unittest.TestCase):
    def setUp(self):
        self.config = {"talk_channel": {"enabled": True, "channel_id": "12", "agent_routing": True}}
        self.context = {"channel": {"id": "34"}}
        self.personality = {}
        self.prefs = {}

    def render(self, text, mode="CHAT", internal=False):
        return guidance(text, self.config, self.context, self.personality, self.prefs,
                        mode=mode, internal=internal)

    def test_disabled_or_internal(self):
        self.assertEqual(self.render("😂", internal=True), "")
        self.assertEqual(self.render("😂", mode="ACTION"), "")
        self.config["talk_channel"]["agent_routing"] = False
        self.assertEqual(self.render("😂"), "")

    def test_staff_stays_serious(self):
        self.context["channel"]["id"] = 12
        self.assertIn("قناة الإدارة", self.render("طقطق علي 😂"))
        self.assertNotIn("جارِ المزحة", self.render("هههههه"))

    def test_sensitive_beats_laughter(self):
        for text in ("متضايق هههه", "يتنمرون علي 😂", "مكتئب من فترة", "I feel sad lol"):
            with self.subTest(text=text):
                self.assertIn("بتفهّم", self.render(text))
                self.assertNotIn("جارِ المزحة", self.render(text))

    def test_tone_changes_per_turn(self):
        self.assertIn("جارِ المزحة", self.render("هههههه"))
        self.assertIn("بجدية", self.render("بدون مزاح 😂"))
        self.assertIn("تحية قصيرة", self.render("هلا والله"))
        self.assertIn("مفردات اللعب", self.render("فزنا في الرانكد"))
        self.assertIn("سولف", self.render("وش عندك من معلومات عن التقييم؟"))

    def test_humor_and_emoji_controls(self):
        self.personality.update(humor=0)
        self.prefs["emoji_usage"] = 0
        result = self.render("طقطق علي 😂")
        self.assertIn("خالٍ من المزاح", result)
        self.assertIn("بدون إيموجي", result)
        self.assertNotIn("جارِ المزحة", result)
        self.config["response"] = {"emoji": False}
        self.prefs.clear()
        self.assertIn("بدون إيموجي", self.render("هلا"))

    def test_dialects(self):
        for text, expected in (("كلمني بالحضرمي", "حضرمية"), ("باللهجة اليمنية", "يمنية"),
                               ("بلهجة سعودية", "سعودية"), ("رد بالخليجي", "خليجية"),
                               ("جاوب بالفصحى", "فصحى")):
            with self.subTest(text=text):
                self.assertIn(expected, self.render(text))

    def test_turn_preference_overrides_default_once(self):
        self.personality["arabic_dialect"] = "خليجية"
        self.prefs.update(arabic_dialect="الحضرمية", response_length="short")
        self.assertIn("فصحى", self.render("جاوب بالفصحى بالتفصيل"))
        self.assertIn("اشرح بالتفصيل", self.render("جاوب بالفصحى بالتفصيل"))
        self.assertIn("حضرمية", self.render("والحين؟"))
        self.assertIn("الخلاصة", self.render("والحين؟"))

    def test_no_raw_message_in_guidance(self):
        self.assertNotIn("SECRET", self.render("تكلم يمني SECRET"))
        self.assertNotIn("SECRET", self.render("SECRET", mode="ASSISTANT"))
