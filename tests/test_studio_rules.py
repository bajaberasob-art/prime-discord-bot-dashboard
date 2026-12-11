import os
import tempfile
import unittest
from types import SimpleNamespace
import database
from prime_games.engine import ensure_game_schema,create_session
from prime_games.studio import save_profile,profile
from prime_games.studio_rules import validate,setting
from prime_games.registry import registry


class StudioRulesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"rules.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_rules_snapshot_and_guild_isolation(self):
        await save_profile(1,"xo",{"rules":{"freeze":False,"move_cap":20}})
        session=await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,4],xo_mode="server",modern_classics=True)
        self.assertEqual(session["state"]["studio_rules"]["move_cap"],20)
        with self.assertRaisesRegex(ValueError,"ability_disabled"):
            registry.get("xo").reduce_action(session["state"],[3,4],3,{"kind":"freeze","index":0})
        await save_profile(1,"xo",{"rules":{"freeze":True}})
        self.assertFalse(session["state"]["studio_rules"]["freeze"])
        self.assertTrue((await profile(2,"xo"))["rules"]["freeze"])

    async def test_dice_health_and_disabled_power(self):
        await save_profile(1,"dice",{"rules":{"health":6,"heal":False,"reroll":False}})
        session=await create_session(guild_id=1,channel_id=2,game_key="dice",players=[3,4],modern_classics=True)
        state=session["state"]
        self.assertEqual(state["hp"],{"3":6,"4":6})
        for action in ({"arena_power":"heal"},{"reroll":True}):
            with self.assertRaisesRegex(ValueError,"ability_disabled"):
                registry.get("dice").reduce_action(state,[3,4],3,action)

    async def test_quiz_rounds_and_tournament_default_unchanged(self):
        await save_profile(1,"quiz",{"rules":{"rounds":4}})
        s=await create_session(guild_id=1,channel_id=2,game_key="quiz",players=[3,4],modern_classics=True)
        self.assertEqual(len(s["state"]["questions"]),4)
        old=await create_session(guild_id=1,channel_id=3,game_key="quiz",players=[3,4])
        self.assertNotIn("studio_rules",old["state"])
        self.assertEqual(len(old["state"]["questions"]),6)

    async def test_live_setting_snapshot_and_visual_save_preserves_rules(self):
        await save_profile(1,"mafia",{"rules":{"night_seconds":120}})
        instance=SimpleNamespace(studio_profile=await profile(1,"mafia"))
        await save_profile(1,"mafia",{"accent":"#FF99BB"})
        self.assertEqual((await profile(1,"mafia"))["rules"]["night_seconds"],120)
        await save_profile(1,"mafia",{"rules":{"night_seconds":30}})
        self.assertEqual(setting(instance,"night_seconds",90),120)

    def test_invalid_rules(self):
        for key,rule in [("xo",{"freeze":1}),("dice",{"health":99}),("quiz",{"rounds":3}),("musical_chairs",{"music_min_seconds":15,"music_max_seconds":3}),("uno_visual",{"unknown":True})]:
            with self.assertRaises(ValueError):validate(key,rule)
