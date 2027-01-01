"""Read-only public A1 chat: context is bounded, private preferences stay private."""

import unittest

from prime_ai import public_chat


class PublicChatPromptTests(unittest.TestCase):
    def test_private_profile_fields_never_enter_public_prompt(self):
        profile = {"last_topic": "private administration topic", "preferences": {
            "preferred_name": "Private Name", "preferred_name_public": False,
            "interests": ["private interest"], "tone_preference": "playful", "response_length": "long",
        }}
        prefs = public_chat.visible_preferences(profile)
        self.assertEqual(prefs, {"tone_preference": "playful"})
        prompt = public_chat.system_prompt({}, prefs, "")
        for secret in ("private administration topic", "Private Name", "private interest"):
            self.assertNotIn(secret, prompt)
        self.assertIn("لا تستطيع تنفيذ أي أمر إداري", prompt)
        profile["preferences"]["preferred_name_public"] = True
        profile["preferences"]["preferred_name"] = "عبودي"
        self.assertEqual(public_chat.visible_preferences(profile)["preferred_name"], "عبودي")

    def test_short_excerpt_summary_and_history_limit(self):
        history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn-{i} " + "x" * 200} for i in range(40)]
        recent, summary = public_chat.compact_history(history, 8, lambda s, n: s[:n])
        self.assertEqual(recent, history[-8:])
        self.assertLessEqual(len(summary), 750)
        self.assertIn("turn-31", summary)
        self.assertNotIn("turn-39", summary)
        self.assertEqual(public_chat.compact_history(history, 0, lambda s, n: s[:n]), ([], ""))
