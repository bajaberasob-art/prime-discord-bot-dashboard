import asyncio
import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema,create_session,attach_message,apply_action
from prime_games.rewards import set_reward,get_reward,set_mission_policy,claim_mission,remaining_budget
from prime_games.stats import player_stats


class RewardsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"rewards.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def win(self,guild=1,published=True):
        s=await create_session(guild_id=guild,channel_id=2,game_key="xo",players=[3,4])
        if published:
            await attach_message(s["id"],100+s["id"])
        for user,index in [(3,0),(4,3),(3,1),(4,4),(3,2)]:
            result=await apply_action(s["id"],user,{"index":index})
            self.assertTrue(result["ok"],result)
        return result["reward"]

    async def test_scoped_reward_zero_and_daily_claim(self):
        await set_reward(1,"xo",100)
        self.assertEqual(await get_reward(2,"xo"),25)
        await set_mission_policy(1,1,1,20,30)
        self.assertEqual(await self.win(),100)
        outcomes=await asyncio.gather(claim_mission(1,3,"match"),claim_mission(1,3,"match"),return_exceptions=True)
        self.assertEqual(sum(x==20 for x in outcomes),1)
        self.assertEqual(await claim_mission(1,3,"win"),30)
        self.assertEqual(await self.win(),100)
        self.assertEqual(await self.win(),0)
        async with database.connect() as db:
            self.assertEqual(await remaining_budget(db,1,3),0)
        await set_reward(2,"xo",0)
        self.assertEqual(await self.win(2),0)
        self.assertEqual((await player_stats(1,3))["daily"]["claimed"],["match","win"])

    async def test_only_published_games_qualify_and_default_disabled(self):
        await self.win(published=False)
        with self.assertRaisesRegex(ValueError,"mission_disabled"):
            await claim_mission(1,3,"match")
        await set_mission_policy(1,1,1,10,10)
        with self.assertRaisesRegex(ValueError,"mission_incomplete"):
            await claim_mission(1,3,"match")
        with self.assertRaises(ValueError):
            await set_reward(1,"xo",101)
        with self.assertRaises(ValueError):
            await set_mission_policy(1,0,1,10,10)
