import unittest
from types import SimpleNamespace as NS

from prime_ai.agent_routing import agent_enabled, should_listen, strip_p1_wake, is_public_chat, action_channel_allowed, retired_wake


class TestAgentRouting(unittest.TestCase):
    def setUp(self):
        self.config = {"talk_channel": {
            "enabled": True, "channel_id": "123", "agent_routing": True,
        }}
        self.permissions = NS()
        self.msg = NS(guild=NS(owner_id=1), author=NS(id=2, bot=False),
                      channel=NS(id=123, permissions_for=lambda _: self.permissions))

    def listen(self, addressed=False):
        return should_listen(self.config, self.msg, addressed=addressed)

    def test_only_current_identity_calls_require_word_boundaries(self):
        for name in ("AIGES", "aiges", "إيجوس", "ايجوس", "أيجوس", "A1", "a1", "A١", "A one", "اي ون", "إي ١"):
            with self.subTest(name=name):
                self.assertEqual(strip_p1_wake(f"يا {name}، هلا"), (True, "هلا"))
                self.assertFalse(strip_p1_wake(f"{name}123")[0])

    def test_retired_names_are_not_wake_words_in_either_language(self):
        for name in ("P1", "p١", "P one", "Prime", "PR1ME", "برايم", "بي 1", "بي ون",
                     "بي واحد", "إبراهيم", "ابراهيم", "Ibrahim"):
            with self.subTest(name=name):
                for message in (f"يا {name}، هلا", f"{name} وش علومك؟", f"هلا يا {name}",
                                f"وش رايك يا {name} في الموضوع", f"Hey {name}"):
                    self.assertFalse(strip_p1_wake(message)[0])
                    self.assertTrue(retired_wake(message))
        for message in ("كنت أسولف عن برايم", "P10", "primer", "إبراهيمات", "يا إيجوس هلا",
                        "A1", "إي ون", "حدثني عن إبراهيم", "يا إيجوس قل يا إبراهيم",
                        "برايم كان اسمك يا إيجوس؟"):
            self.assertFalse(retired_wake(message), message)

    def test_staff_and_owner_hands_free(self):
        self.permissions.ban_members = True
        self.assertTrue(self.listen())
        self.permissions.ban_members = False
        self.msg.author.id = 1
        self.assertTrue(self.listen())

    def test_channel_does_not_make_members_staff(self):
        self.assertFalse(self.listen())
        self.assertFalse(self.listen(True))

    def test_public_requires_direct_call_for_every_turn(self):
        self.msg.channel.id = 456
        for staff in (True, False):
            self.permissions.manage_guild = staff
            self.assertTrue(self.listen(True))
            self.assertFalse(self.listen())

    def test_no_webhook_bot_or_dm(self):
        self.msg.channel.id = 456
        self.msg.webhook_id = 80
        self.assertFalse(self.listen(True))
        self.msg.webhook_id = None
        self.msg.author.bot = True
        self.assertFalse(self.listen(True))
        self.msg.author.bot = False
        self.msg.guild = None
        self.assertFalse(self.listen(True))

    def test_old_settings_do_not_opt_in(self):
        talk = self.config["talk_channel"]
        talk.pop("agent_routing")
        self.assertFalse(agent_enabled(self.config))
        talk.update(agent_routing=True, enabled=False)
        self.assertFalse(agent_enabled(self.config))

    def test_thread_or_other_channel_does_not_inherit(self):
        self.msg.channel = NS(id=888, parent_id=123)
        self.assertFalse(self.listen())

    def test_selected_public_room_is_hands_free_but_never_an_action_room(self):
        self.config["talk_channel"].update(public_chat_enabled=True, public_channel_id="456")
        self.msg.channel.id = 456
        self.assertTrue(is_public_chat(self.config, 456))
        self.assertTrue(self.listen())
        self.assertFalse(action_channel_allowed(self.config, 456))
        self.permissions.administrator = True
        self.assertFalse(action_channel_allowed(self.config, 456))
        self.msg.channel.id = 123
        self.assertTrue(self.listen())
        self.assertTrue(action_channel_allowed(self.config, 123))
        self.msg.channel.id = 789
        self.assertFalse(self.listen(True))
        self.assertFalse(action_channel_allowed(self.config, 789))

    def test_switch_off_restores_explicit_calls_without_granting_hands_free(self):
        self.config["talk_channel"].update(public_chat_enabled=False, public_channel_id="456")
        self.msg.channel.id = 456
        self.assertFalse(self.listen())
        self.assertTrue(self.listen(True))
