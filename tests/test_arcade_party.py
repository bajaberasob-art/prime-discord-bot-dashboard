import asyncio
import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema
from prime_games.party_data import Puzzle,normalize,puzzles_for,GAMES,parse_guess
from prime_games.party_core import Round,distance_km,geo_points,record_round,party_ranks,save_settings,settings

class PartyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"party.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_first_answer_and_no_old_messages(self):
        round_=Round(Puzzle("?",("أستراليا","Australia")),100,10)
        self.assertFalse(round_.accept(1,"استراليا",9,now=10))
        self.assertFalse(round_.accept(1,"كندا",11,now=10))
        self.assertTrue(round_.accept(2,"استراليا",12,now=10))
        self.assertFalse(round_.accept(3,"Australia",13,now=10))
        self.assertEqual(round_.results()[0][:2],(2,100))

    async def test_signed_arithmetic_and_visual_puzzles(self):
        from prime_games.party_media import visual_art
        round_=Round(Puzzle("?",("-7",)),100,10)
        self.assertFalse(round_.accept(1,"7",11,now=10))
        self.assertTrue(round_.accept(2,"−٧",12,now=10))
        for key in ("spot","count","hidden"):
            for puzzle in puzzles_for(key,3):
                self.assertTrue(puzzle.visual)
                self.assertEqual(visual_art(puzzle.visual).size,(1100,600))

    async def test_geo_single_guess_distance_and_cutoff(self):
        round_=Round(Puzzle("?",(),location=("fr","Paris",48.86,2.35,"x")),100,10)
        self.assertTrue(round_.accept(1,"فرنسا",11,now=10))
        self.assertFalse(round_.accept(1,"اليابان",12,now=10))
        self.assertTrue(round_.accept(2,"اليابان",13,now=10))
        self.assertTrue(round_.accept(3,"ألمانيا",14,now=10))
        self.assertFalse(round_.accept(4,"فرنسا",15,now=100))
        rows=round_.results()
        self.assertEqual([r[0] for r in rows],[1,3,2])
        self.assertEqual(rows[0][1],1000)
        self.assertEqual(rows[-1][1],0)
        self.assertIsNone(parse_guess("999,0"))
        self.assertEqual(geo_points(5000),0)

    async def test_all_modes_and_ledger_idempotency(self):
        for game in GAMES:
            self.assertTrue(puzzles_for(game,5))
        rows=[(1,100,0,"",0,0)]
        await asyncio.gather(record_round("a",1,10,"flag",rows),record_round("a",1,10,"flag",rows))
        self.assertEqual(await party_ranks(10),[(1,100)])
        self.assertEqual(await party_ranks(11),[])
        await save_settings(10,False,45,4)
        self.assertEqual(await settings(10),{"enabled":False,"seconds":45,"rounds":4})
        self.assertTrue((await settings(11))["enabled"])
