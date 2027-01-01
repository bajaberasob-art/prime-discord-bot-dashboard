import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

from prime_ai import group_context, member_preferences as prefs
from prime_ai.agent_routing import retired_wake, strip_p1_wake

class MemberPreferenceTests(unittest.TestCase):
    def test_explicit_settings(self):
        self.assertEqual(prefs.preference_request("دايم رد علي باختصار"), ("set", {"response_length": "short"}))
        self.assertEqual(prefs.preference_request("من اليوم كلمني باللهجة السعودية"), ("set", {"arabic_dialect": "سعودية"}))
        self.assertEqual(prefs.preference_request("دايم لا تطقطق علي"), ("set", {"tone_preference": "serious"}))
        self.assertEqual(prefs.preference_request("تذكر أني أحب البرمجة"), ("add_interest", {"interest": "البرمجة"}))
        self.assertEqual(prefs.preference_request("تذكر أني أحب بلود سترايك"), ("add_interest", {"interest": "Blood Strike"}))
        self.assertEqual(prefs.preference_request("احذف اهتمامي بالبرمجة"), ("remove_interest", {"interest": "البرمجة"}))
    def test_no_implicit_or_sensitive_storage(self):
        self.assertIsNone(prefs.preference_request("اختصر"))
        self.assertIsNone(prefs.preference_request("تذكر أني أحب كلمة مرور 123"))
        self.assertIsNone(prefs.preference_request("تذكر أني أحب البرمجة واحذف القناة"))
        self.assertIsNone(prefs.preference_request("هي تحب البرمجة"))
        self.assertEqual(prefs.valid_interests(["البرمجة", "secret", "البرمجة"]), ["البرمجة"])
    def test_public_consent(self):
        self.assertEqual(prefs.preferred_name_request("نادوني ماريسال"), ("set_public", "ماريسال"))
        self.assertEqual(prefs.preferred_name_request("ناديني ماريسال"), ("set", "ماريسال"))
        self.assertEqual(prefs.preference_request("خل اسمي خاص"), ("set", {"preferred_name_public": False}))
        self.assertEqual(group_context.public_name({"preferences":{"preferred_name":"ماريسال"}}), "")
        self.assertEqual(group_context.public_name({"preferences":{"preferred_name":"ماريسال","preferred_name_public":True}}), "ماريسال")
        self.assertEqual(group_context.public_name({"preferences":{"preferred_name":"ماريسال","preferred_name_public":"true"}}), "")
    def test_name_query(self):
        self.assertEqual(group_context.name_query_target("وش اسمها؟"), "reply")
        self.assertEqual(group_context.name_query_target("وش اسم <@1520140745590182020>؟"), "1520140745590182020")
        self.assertIsNone(group_context.name_query_target("وش اسمي؟"))

class GroupReplyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = Obj(id=1)
        self.channel = Obj(id=2, permissions_for=lambda user: Obj(view_channel=True, read_message_history=True),
                           fetch_message=AsyncMock())
        self.member = Obj(id=10, bot=False, display_name="Mary")
        self.bot = Obj(id=99, bot=True)
        self.actor = Obj(id=11, bot=False)
        self.original = self.msg(100, self.member, "برايم ناديني ماريسال")
        self.reply = self.msg(101, self.bot, "private bot response", self.original)
        self.current = self.msg(102, self.actor, "وش اسمها", self.reply)
    def msg(self, id, author, content, parent=None, channel=None):
        return Obj(id=id, guild=self.guild, channel=channel or self.channel, author=author, content=content,
                   reference=Obj(message_id=parent.id, channel_id=self.channel.id, guild_id=self.guild.id, resolved=parent) if parent else None)
    async def test_bot_reply_anchors_to_original_human_not_bot(self):
        origin = await group_context.reply_origin(self.current, self.reply, 99)
        self.assertIs(origin, self.original)
        self.assertEqual(group_context.declared_name(origin, 99), "ماريسال")
    async def test_quoted_legacy_names_do_not_restore_live_activation(self):
        for name in ("برايم", "P1", "إبراهيم", "Prime"):
            with self.subTest(name=name):
                self.original.content = f"يا {name}، ناديني ماريسال"
                origin = await group_context.reply_origin(self.current, self.reply, 99)
                self.assertEqual(group_context.declared_name(origin, 99), "ماريسال")
                self.assertFalse(strip_p1_wake(self.original.content)[0])
                self.assertTrue(retired_wake(self.original.content))
        self.original.content = "يا إيجوس ناديني ماريسال"
        self.assertTrue(strip_p1_wake(self.original.content)[0])
        self.assertEqual(group_context.declared_name(self.original, 99), "ماريسال")
        self.original.content = "برايم كان اسمك؟"
        self.assertEqual(group_context.declared_name(self.original, 99), "")
        self.reply.content = "برايم ناديني ماريسال"
        self.assertEqual(group_context.declared_name(self.reply, 99), "")

    async def test_fetch_and_scope(self):
        self.reply.reference.resolved = None
        self.channel.fetch_message.return_value = self.original
        self.assertIs(await group_context.reply_origin(self.current, self.reply, 99), self.original)
        self.original.channel = Obj(id=999)
        self.assertIsNone(await group_context.reply_origin(self.current, self.reply, 99))
    async def test_no_foreign_bot_or_inaccessible_channel(self):
        self.reply.author = Obj(id=98, bot=True)
        self.assertIsNone(await group_context.reply_origin(self.current, self.reply, 99))
        self.reply.author = self.bot
        self.channel.permissions_for = lambda user: Obj(view_channel=True, read_message_history=False)
        self.assertIsNone(await group_context.reply_origin(self.current, self.reply, 99))
