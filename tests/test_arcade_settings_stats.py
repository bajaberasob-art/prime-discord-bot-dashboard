import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema,create_session,apply_action
from prime_games.lobbies import ensure_lobby_schema,create_lobby
from prime_games.arcade_settings import set_game_enabled,game_settings
from prime_games.stats import player_stats,leaderboard


class ArcadeSettingsStatsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"test.db")
        await database.init_db()
        await ensure_game_schema()
        await ensure_lobby_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_disable_scoped_to_guild_and_blocks_new_rooms_and_duels(self):
        await set_game_enabled(1,"xo",False)
        with self.assertRaisesRegex(ValueError,"game_disabled"):
            await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,4])
        with self.assertRaisesRegex(ValueError,"game_disabled"):
            await create_lobby(1,2,3,"xo",2)
        self.assertTrue(await create_session(guild_id=2,channel_id=2,game_key="xo",players=[3,4]))
        self.assertFalse(next(g for g in await game_settings(1) if g["key"]=="xo")["enabled"])

    async def test_stats_count_actual_completed_matches(self):
        session=await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,4])
        for uid,index in [(3,0),(4,3),(3,1),(4,4),(3,2)]:
            result=await apply_action(session["id"],uid,{"index":index})
            self.assertTrue(result["ok"],result)
        self.assertEqual((await player_stats(1,3))["wins"],1)
        self.assertEqual((await player_stats(1,4))["losses"],1)
        self.assertEqual((await leaderboard(1))[0]["user_id"],3)
        self.assertEqual(await leaderboard(2),[])
