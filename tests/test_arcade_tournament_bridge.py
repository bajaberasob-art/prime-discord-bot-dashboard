import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema,apply_action
from prime_games.tournament_bridge import create_bracket_session,scheduled_brackets

class ArcadeTournamentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"tournament.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_bracket_advances_from_actual_game_result(self):
        tournament=await database.create_tournament(10,20,"Test",4,99)
        players=[1,2,3,4]
        for uid in players:
            await database.add_tournament_entry(tournament,uid)
        await database.start_tournament_with_bracket(tournament,players,players)
        matches=await scheduled_brackets(10)
        self.assertEqual(len(matches),2)
        self.assertEqual(await scheduled_brackets(11),[])
        for match in matches:
            session=await create_bracket_session(10,match["id"],"xo")
            with self.assertRaisesRegex(ValueError,"already_active"):
                await create_bracket_session(10,match["id"],"xo")
            a,b=match["player_one_id"],match["player_two_id"]
            for uid,index in [(a,0),(b,3),(a,1),(b,4),(a,2)]:
                result=await apply_action(session,uid,{"index":index})
                self.assertTrue(result["ok"],result)
            self.assertTrue(result["bracket_advanced"])
        final=await scheduled_brackets(10)
        self.assertEqual(len(final),1)
        self.assertEqual(final[0]["round_number"],2)
        self.assertEqual({final[0]["player_one_id"],final[0]["player_two_id"]},{1,3})
