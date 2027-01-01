import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as Obj
from prime_ai import social_identity as identity, public_chat, social, group_context
from prime_ai.agent_routing import strip_p1_wake

class SocialIdentityV2(unittest.TestCase):
    def test_natural_self_declarations(self):
        for text in ("أنا أمير", "انا امير", "اسمي أمير", "نادني أمير"):
            self.assertEqual(identity.normalize_name(identity.declaration(text)), "امير")
        for text in ("أنا تعبان", "هو أمير", "أنا أمير؟", "أنا أمير وانا يوسف", "قال اسمي أمير"):
            self.assertFalse(identity.declaration(text), text)
        self.assertEqual(identity.lookup_name("مين أمير؟"), "أمير")
        self.assertFalse(identity.lookup_name("مين أنت؟"))

    def test_scopes_and_expiry(self):
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        p = {"preferences":{"social_name":"أمير","social_name_channel":"5","social_name_expires":future,
                           "preferred_name":"private","preferred_name_public":False}}
        self.assertEqual(identity.channel_alias(p, 5), "أمير")
        self.assertFalse(identity.channel_alias(p, 6))
        self.assertFalse(identity.channel_alias(p, 5, datetime.now(timezone.utc)+timedelta(days=2)))

    def test_legacy_and_identity(self):
        self.assertEqual(strip_p1_wake("يا إيقوس كيفك"), (True, "كيفك"))
        self.assertEqual(identity.legacy_call("برايم كيفك"), "كيفك")
        self.assertIsNone(identity.legacy_call("كنت أسولف عن برايم"))
        self.assertIsNone(identity.legacy_call("يا إبراهيم"))
        self.assertIsNone(identity.legacy_call("برايم كان اسمك يا إيجوس؟"))
        attention = social.Attention(clock=lambda: 1000.)
        self.assertTrue(attention.may_correct_legacy((1,2), 3))
        attention.corrected_legacy((1,2), 3)
        self.assertFalse(attention.may_correct_legacy((1,2), 3))
        self.assertTrue(attention.may_correct_legacy((1,2), 4))

    def test_prompt_and_controls(self):
        cfg = social.normalize({"public_persona":"استخدم السوالف الطبيعية","group_depth":24})
        prompt = public_chat.system_prompt({"legacy_call":True}, {}, "", config=cfg)
        self.assertIn("استخدم السوالف الطبيعية", prompt)
        self.assertIn("صحح باختصار", prompt)
        self.assertIn("لا تستطيع تنفيذ أي أمر إداري", prompt)
        with self.assertRaises(ValueError): social.normalize({"public_persona":"x"*4001})
        with self.assertRaises(ValueError): social.normalize({"group_depth":25})

    def test_speakers_and_reply_chain(self):
        g = Obj(id=1); c = Obj(id=2, permissions_for=lambda _: Obj(view_channel=True,read_message_history=True))
        a = Obj(id=10, bot=False, display_name="same"); b = Obj(id=20, bot=False, display_name="same")
        bot = Obj(id=99, bot=True, display_name="A1")
        message = Obj(author=a, channel=c, guild=g)
        def msg(i, author, text, ref=None):
            return Obj(id=i, author=author, content=text, channel=c, guild=g, reference=Obj(message_id=ref))
        rows = group_context._entries(message, [msg(1,b,"أنا أمير"),msg(2,bot,"حياك",1),msg(3,a,"مين أمير",1)],lambda s,n:s[:n],bot_id=99)
        self.assertEqual([r["speaker"] for r in rows], ["عضو 1","A1","أنت"])
        self.assertEqual(rows[2]["reply_to"],"عضو 1")

if __name__ == "__main__": unittest.main()
