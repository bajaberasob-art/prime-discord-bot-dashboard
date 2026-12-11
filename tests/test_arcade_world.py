import asyncio
import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema
from prime_games.world import set_world_enabled,find_world_match,world_status,world_move,leave_world,set_rank_visibility,monthly_world_rank

class WorldTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"world.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_opt_in_cross_guild_and_no_rewards(self):
        with self.assertRaisesRegex(ValueError,"world_disabled"):
            await find_world_match(10,1,"xo")
        await set_world_enabled(10,True)
        await set_world_enabled(20,True)
        self.assertEqual((await find_world_match(10,1,"xo"))["status"],"waiting")
        self.assertEqual((await find_world_match(10,2,"xo"))["status"],"waiting")
        match=(await find_world_match(20,3,"xo"))["match"]
        self.assertEqual(match["player_one"],1)
        self.assertEqual((await world_status(10,1))["match"]["id"],match["id"])
        with self.assertRaisesRegex(ValueError,"not_a_player"):
            await world_move(match["id"],20,1,0,{"index":0})
        for version,(guild,user,index) in enumerate([(10,1,0),(20,3,3),(10,1,1),(20,3,4),(10,1,2)]):
            result=await world_move(match["id"],guild,user,version,{"index":index})
        self.assertEqual(result["match"]["winner_id"],1)
        self.assertEqual(await monthly_world_rank(),[])
        await set_rank_visibility(1,True)
        rows=await monthly_world_rank()
        self.assertEqual(rows[0]["wins"],1)
        self.assertNotIn("user_id",rows[0])
        await set_rank_visibility(1,False)
        self.assertEqual(await monthly_world_rank(),[])
        async with database.connect() as db:
            async with db.execute("SELECT COUNT(*) FROM economy_transactions") as cur:
                self.assertEqual((await cur.fetchone())[0],0)

    async def test_queue_removed_when_disabled_and_concurrent_match(self):
        for guild in (10,20,30):
            await set_world_enabled(guild,True)
        await find_world_match(10,1,"connect4")
        results=await asyncio.gather(find_world_match(20,2,"connect4"),find_world_match(30,3,"connect4"))
        self.assertEqual(sum(x["status"]=="matched" for x in results),1)
        waiting=20 if results[0]["status"]=="waiting" else 30
        user=2 if waiting==20 else 3
        await set_world_enabled(waiting,False)
        self.assertEqual((await world_status(waiting,user))["status"],"idle")
        await leave_world(10,1)
        self.assertEqual((await world_status(10,1))["status"],"idle")
