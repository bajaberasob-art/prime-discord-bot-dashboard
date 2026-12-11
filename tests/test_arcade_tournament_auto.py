import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema,apply_action,cancel_session
from prime_games.tournament_bridge import set_auto_publish,pending_auto_matches,create_bracket_session,scheduled_brackets


class TournamentAutoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"auto.db")
        await database.init_db()
        await ensure_game_schema()
        self.tournament=await database.create_tournament(10,20,"Test",4,99)
        for uid in (1,2,3,4):
            await database.add_tournament_entry(self.tournament,uid)
        await database.start_tournament_with_bracket(self.tournament,[1,2,3,4],[1,2,3,4])

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_new_rounds_auto_publish_only_with_policy(self):
        self.assertEqual(await pending_auto_matches(),[])
        with self.assertRaisesRegex(ValueError,"tournament_unavailable"):
            await set_auto_publish(11,self.tournament,"xo",True)
        await set_auto_publish(10,self.tournament,"xo",True)
        matches=await scheduled_brackets(10)
        self.assertEqual(len(await pending_auto_matches()),2)
        for match in matches:
            session=await create_bracket_session(10,match["id"],"xo",automatic=True)
            with self.assertRaisesRegex(ValueError,"already_attempted"):
                await create_bracket_session(10,match["id"],"xo",automatic=True)
            a,b=match["player_one_id"],match["player_two_id"]
            for uid,index in [(a,0),(b,3),(a,1),(b,4),(a,2)]:
                result=await apply_action(session,uid,{"index":index})
                self.assertTrue(result["ok"],result)
        next_matches=await pending_auto_matches()
        self.assertEqual(len(next_matches),1)
        final=next_matches[0]
        session=await create_bracket_session(10,final["id"],"xo",automatic=True)
        await cancel_session(session,guild_id=10)
        self.assertEqual(await pending_auto_matches(),[])
        await create_bracket_session(10,final["id"],"xo")

    async def test_policy_rechecked_at_launch(self):
        match=(await scheduled_brackets(10))[0]
        await set_auto_publish(10,self.tournament,"xo",True)
        await set_auto_publish(10,self.tournament,"xo",False)
        self.assertEqual(await pending_auto_matches(),[])
        with self.assertRaisesRegex(ValueError,"auto_disabled"):
            await create_bracket_session(10,match["id"],"xo",automatic=True)
