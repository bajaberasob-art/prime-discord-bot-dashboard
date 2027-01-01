import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock
from prime_ai import group_context as group

class GroupConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild=Obj(id=1)
        self.channel=Obj(id=2, permissions_for=lambda _:Obj(view_channel=True,read_message_history=True),fetch_message=AsyncMock())
        self.actor=Obj(id=10,bot=False,display_name="Leon")
        self.a=Obj(id=11,bot=False,display_name="Same")
        self.b=Obj(id=12,bot=False,display_name="Same")
        self.bot=Obj(id=99,bot=True,display_name="A1")
        self.now=datetime.now(timezone.utc)
    def msg(self,n,who,text,parent=None,age=0,channel=None,webhook=None):
        return Obj(id=n,author=who,content=text,guild=self.guild,channel=channel or self.channel,
                   webhook_id=webhook,created_at=self.now-timedelta(minutes=age),
                   reference=Obj(message_id=parent.id,channel_id=parent.channel.id,guild_id=self.guild.id,resolved=parent) if parent else None)
    def clean(self,value,limit):
        return str(value)[:limit]
    def test_recap_explicit_only(self):
        for phrase in ("وش السالفة هنا؟","لخص آخر رسائل القناة","summarize recent messages"):
            self.assertTrue(group.recap_request(phrase))
        for phrase in ("وش السالفة","لخص الرسائل واحذفها","غير أسماء الرومات","هلا"):
            self.assertFalse(group.recap_request(phrase))
    async def test_chain_chronological_distinct_speakers(self):
        first=self.msg(1,self.a,"أ",age=2)
        second=self.msg(2,self.b,"ب",first,age=1)
        third=self.msg(3,self.a,"ج",second)
        current=self.msg(4,self.actor,"اشرح",third)
        entries=await group.reply_chain(current,third,99,self.clean)
        self.assertEqual([x["speaker"] for x in entries],["عضو 1","عضو 2","عضو 1"])
        self.assertEqual([x["content"] for x in entries],["أ","ب","ج"])
        self.assertEqual([x.get("reply_to") for x in entries], [None, "عضو 1", "عضو 2"])
        self.assertTrue(all(set(x) <= {"speaker","display_name","content","reply_to"} for x in entries))
        self.channel.fetch_message.assert_not_awaited()
    async def test_chain_stops_at_cross_channel_or_bot(self):
        other=self.msg(1,self.a,"secret",channel=Obj(id=4))
        origin=self.msg(2,self.b,"visible",other)
        current=self.msg(3,self.actor,"اشرح",origin)
        entries=await group.reply_chain(current,origin,99,self.clean)
        self.assertEqual([x["content"] for x in entries],["visible"])
        bot=self.msg(4,self.bot,"bot response")
        self.assertEqual(await group.reply_chain(current,bot,99,self.clean),[])
        self.channel.fetch_message.assert_not_awaited()
    async def test_recent_group_filters_and_bounds(self):
        current=self.msg(20,self.actor,"وش السالفة هنا")
        items=[self.msg(19,self.a,"first",age=1),self.msg(18,self.bot,"bot",age=2),
               self.msg(17,self.b,"webhook",age=3,webhook=9),self.msg(16,self.b,"second",age=4),
               self.msg(15,self.a,"old",age=21)]
        calls=[]
        async def history(**kw):
            calls.append(kw)
            for item in items: yield item
        self.channel.history=history
        out=await group.recent_group(current,self.clean,limit=30)
        self.assertEqual([x["content"] for x in out],["second","first"])
        self.assertEqual(calls,[{"limit":8,"before":current}])
    async def test_no_history_if_denied(self):
        current=self.msg(2,self.actor,"وش السالفة هنا")
        self.channel.permissions_for=lambda _:Obj(view_channel=True,read_message_history=False)
        self.channel.history=lambda **kw: self.fail("must not read history")
        self.assertEqual(await group.recent_group(current,self.clean),[])
        self.assertEqual(await group.reply_chain(current,self.msg(1,self.a,"secret"),99,self.clean),[])
        self.channel.fetch_message.assert_not_awaited()
    async def test_empty_or_zero_limit(self):
        current=self.msg(2,self.actor,"وش السالفة هنا")
        self.assertEqual(await group.recent_group(current,self.clean,limit=0),[])
        self.assertEqual(await group.reply_chain(current,None,99,self.clean),[])
