import asyncio
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, patch
from prime_ai import dialogue

class MemberPreferenceStorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_preferences_and_public_name_stay_scoped(self):
        data = {}
        async def load(g, u):
            return {"preferences": dict(data.get((g,u), {}))}
        async def update(g, u, **kwargs):
            data.setdefault((g,u), {}).update(kwargs["preferences"])
        store = Obj(user_epoch=lambda g,u:0, mutation_lock_for=lambda g,u:asyncio.Lock())
        async def ask(g,u,text,config=None):
            return await dialogue.handle_preferred_name(Obj(id=g),Obj(id=u),Obj(id=9),text,store=store,config=config or {})
        with patch.object(dialogue.intelligence, "load_user_profile", AsyncMock(side_effect=load)), \
             patch.object(dialogue.intelligence, "update_user_profile", AsyncMock(side_effect=update)):
            await ask(1,10,"نادوني ماريسال")
            await ask(1,10,"تذكر أني أحب البرمجة")
            await ask(1,10,"دايم لا تطقطق علي")
            self.assertIn("البرمجة", await ask(1,10,"وش تفضيلاتي"))
            self.assertIn("بدون طقطقة", await ask(1,10,"وش تفضيلاتي"))
            self.assertNotIn("البرمجة", await ask(1,11,"وش تفضيلاتي"))
            self.assertNotIn("البرمجة", await ask(2,10,"وش تفضيلاتي"))
            self.assertTrue(data[(1,10)]["preferred_name_public"])
            await ask(1,10,"ناديني مريم")
            self.assertFalse(data[(1,10)]["preferred_name_public"])
            await ask(1,10,"امسح تفضيلاتي")
            self.assertEqual(data[(1,10)]["interests"], [])
            self.assertEqual(data[(1,10)]["preferred_name"],"مريم")
            self.assertIn("متوقف", await ask(1,10,"تذكر أني أحب البرمجة",{"memory":{"creation_enabled":False}}))
            self.assertEqual(data[(1,10)]["interests"], [])
