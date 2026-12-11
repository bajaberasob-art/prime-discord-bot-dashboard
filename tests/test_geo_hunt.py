import asyncio
import os
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
import database
from prime_games.engine import ensure_game_schema
from prime_games.party_core import Round
from prime_games.party_data import Puzzle
from prime_games.geo_settings import geo_settings,save_geo_settings
from prime_games.geo_visual import frame_for,map_art,score_art
from prime_games.geo_source import GeoSource

class GeoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME;self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"geo.db")
        await database.init_db();await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old;self.tmp.cleanup()

    async def test_settings_are_scoped(self):
        p=await geo_settings(1)
        self.assertEqual(p["rounds"],6)
        await save_geo_settings(1,{**p,"rounds":8,"hints":False})
        self.assertEqual((await geo_settings(1))["rounds"],8)
        self.assertEqual((await geo_settings(2))["rounds"],6)
        with self.assertRaises(ValueError):await save_geo_settings(1,{**p,"points":1001})

    async def test_registered_guesses_and_hint_penalty(self):
        r=Round(Puzzle("?",(),location=("fr","Paris",48.86,2.35,"x")),100,10,eligible=frozenset({1,2}),geo_max=800,geo_cutoff=5000)
        self.assertFalse(r.accept(3,"فرنسا",11,now=1))
        r.hints_used.add(1)
        self.assertTrue(r.accept(1,"فرنسا",12,now=1))
        self.assertFalse(r.accept(1,"اليابان",13,now=1))
        self.assertFalse(r.event.is_set())
        self.assertTrue(r.accept(2,"48.86,2.35",14,now=1))
        self.assertTrue(r.event.is_set())
        self.assertEqual({row[0]:row[1] for row in r.results()},{1:600,2:800})

    async def test_visuals_and_dateline(self):
        location=("jp","site",10,179,"x")
        rows=[(1,100,100,"guess",11,-179),(2,50,200,"guess",11,-179)]
        self.assertLess(frame_for(location,rows)[2],30)
        avatars={1:Image.new("RGB",(96,96),"blue")}
        for f in (map_art(location,rows,None,avatars),score_art([1,2],{1:100,2:50},{1:100,2:50},{1:"عبودي"},avatars,1,6)):
            try:
                with Image.open(f.fp) as im:self.assertEqual(im.size,(1200,760));im.verify()
            finally:f.close()

    async def test_commons_fallback(self):
        with patch.dict(os.environ,{"MAPILLARY_ACCESS_TOKEN":""}),patch("prime_games.geo_source.load_puzzle_image",return_value=(Image.new("RGB",(20,20)),"credit")):
            s=GeoSource("auto")
            a=await s.next();b=await s.next()
            self.assertNotEqual(a[0].location,b[0].location)


    async def test_lobby_and_hint_controls(self):
        from types import SimpleNamespace
        from prime_games.geo_runtime import GeoLobby,GeoHint
        event=SimpleNamespace(host=42,current=None)
        lobby=GeoLobby(event,await geo_settings(1))
        self.assertEqual(lobby.players,[42])
        self.assertEqual(len(lobby.children),4)
        r=Round(Puzzle("?",(),location=("fr","Paris",48.86,2.35,"x")),100,10,eligible=frozenset({42,43}))
        hint=GeoHint(event,r,"fr",30)
        self.assertEqual(len(hint.children),1)
        lobby.stop();hint.stop()

    async def test_mapillary_uses_provider_coordinates_and_attribution(self):
        import io
        import json
        from unittest.mock import AsyncMock
        from prime_games.geo_source import street_photo
        buf=io.BytesIO();Image.new("RGB",(30,20),"blue").save(buf,format="PNG")
        data={"data":[{"id":"1234","creator":{"username":"example"},"computed_geometry":{"coordinates":[2.351,48.861]},"thumb_1024_url":"https://images.example.fbcdn.net/photo.jpg"}]}
        fetch=AsyncMock(side_effect=[json.dumps(data).encode(),buf.getvalue()])
        seen=set()
        with patch("prime_games.geo_source.fetch",fetch):
            puzzle,photo,credit=await street_photo(("fr",48.86,2.35),"test-token",seen)
        self.assertEqual(puzzle.location[2:4],(48.861,2.351))
        self.assertIn("CC BY-SA 4.0",credit)
        self.assertIn("example",credit)
        self.assertNotIn("test-token",credit)
        self.assertEqual(seen,{"1234"})
