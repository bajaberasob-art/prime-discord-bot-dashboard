import asyncio
import random
import tempfile
import os
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from PIL import Image
import database
from prime_games.engine import ensure_game_schema,create_session,attach_message,apply_action
from prime_games.ai_policy import all_policies,policy,save,max_bots,configure_lobby
from prime_games.ai_academy import TrainingMatch
from prime_games.computer_seats import seat,is_ai,ai_avatar,actor_label
from prime_games.ranked import standings,player_rank,history,changes,tier
from prime_games.party_core import Round,party_ranks,record_round
from prime_games.party_data import GAMES,puzzles_for,Puzzle
from prime_games.party_ai import answer_round
from game_engine import UniversalLobbyView


class CombinedArcadeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"combined.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_all_34_policies_isolated_and_validated(self):
        rows=await all_policies(1)
        self.assertEqual(len(rows),34)
        self.assertEqual(max_bots("live","mafia"),14)
        self.assertEqual(max_bots("live","uno_visual"),7)
        self.assertEqual(max_bots("room","crystal"),5)
        self.assertEqual(max_bots("party","geo"),7)
        await save(1,"live","mafia",{"enabled":True,"max_bots":6,"default_bots":4,"level":"mixed"})
        self.assertEqual((await policy(1,"live","mafia"))["default_bots"],4)
        self.assertEqual((await policy(2,"live","mafia"))["default_bots"],0)
        with self.assertRaises(ValueError):
            await save(1,"room","xo",{"enabled":True,"max_bots":2,"default_bots":1,"level":"hard"})

    async def test_lobby_real_seats_and_ai_avatars(self):
        async def start(*args):pass
        host=SimpleNamespace(id=123,display_name="Human",name="Human",mention="<@123>")
        lobby=UniversalLobbyView(host,game_name="UNO",rules="test",on_start=start,min_players=2,max_players=8)
        configure_lobby(lobby,{"enabled":True,"max_bots":7,"default_bots":7,"level":"mixed"})
        self.assertEqual(len(lobby.players),8)
        self.assertEqual(sum(is_ai(p) for p in lobby.players.values()),7)
        self.assertIs(lobby.players[123],host)
        self.assertFalse(lobby.start_button.disabled)
        self.assertTrue(lobby.join_button.disabled)
        self.assertEqual(ai_avatar(seat(1),96).size,(96,96))
        self.assertIn("PHANTOM",actor_label(-1))
        self.assertEqual(len({seat(i).name for i in range(1,15)}),14)
        lobby.stop()

    async def test_mixed_rooms_only_advance_computer_seats(self):
        match=TrainingMatch("crystal",3,"mixed",humans=["A","B"],rng=random.Random(2))
        self.assertEqual(match.players,[1,2,3,4,5])
        match.step({"index":0});match.run_ai()
        self.assertEqual(match.current,2)
        with self.assertRaises(ValueError):match.ai_action()
        match.step({"index":1});match.run_ai()
        self.assertEqual(match.current,1)
        self.assertEqual(match.image().size,(1200,760))
        self.assertEqual([m.difficulty for m in match.computers.values()],["easy","medium","hard"])

    async def test_ranked_atomic_and_casual_excluded(self):
        s=await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,4],ranked=True)
        self.assertTrue(s["state"]["ranked"])
        self.assertTrue(await attach_message(s["id"],100))
        for actor,index in ((3,0),(4,3),(3,1),(4,4),(3,2)):
            result=await apply_action(s["id"],actor,{"index":index})
            self.assertTrue(result["ok"],result)
        self.assertTrue(result["finished"])
        rows=await standings(1)
        self.assertEqual([r["rating"] for r in rows],[1016,984])
        self.assertEqual(rows[0]["user_id"],3)
        self.assertFalse((await apply_action(s["id"],3,{"index":7}))["ok"])
        self.assertEqual((await player_rank(1,3))["matches"],1)
        self.assertEqual(len(await standings(2)),0)
        casual=await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,5])
        await attach_message(casual["id"],101)
        for actor,index in ((3,0),(5,3),(3,1),(5,4),(3,2)):
            result=await apply_action(casual["id"],actor,{"index":index})
        self.assertEqual((await player_rank(1,3))["matches"],1)
        self.assertEqual(len(await history(1,3)),2)
        self.assertEqual(changes(1000,1000,.5),(1000,1000))
        self.assertEqual(tier(1800),"LEGEND")

    async def test_party_bots_are_not_economy_or_rank_identities(self):
        import time
        round_=Round(Puzzle("test",("answer",)),time.monotonic()+30,message_id=100)
        async def instant(*args):pass
        with patch("prime_games.party_ai.asyncio.sleep",new=instant),patch("prime_games.party_ai.random.random",return_value=0):
            await answer_round(round_,[seat(1,"hard")],10)
        rows=round_.results()
        self.assertEqual(rows[0][0],-1)
        await record_round("test",1,1,"trivia",rows)
        self.assertEqual(await party_ranks(1),[])
        for key in GAMES:
            with self.subTest(game=key):
                self.assertTrue(puzzles_for(key,5,random.Random(1)))

    async def test_new_visual_renderers_at_full_capacity(self):
        for key,n in (("crystal",5),("math",3),("sequence",3),("color",3)):
            match=TrainingMatch(key,n,"hard")
            self.assertEqual(match.image().size,(1200,760))
