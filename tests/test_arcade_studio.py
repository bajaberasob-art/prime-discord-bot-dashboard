import base64
import io
import os
import tempfile
import unittest
from PIL import Image, ImageChops
import database
from prime_games.engine import ensure_game_schema,create_session
from prime_games.studio import profile,save_profile,profiles,profile_call,ACTIVE_PROFILE
from prime_games.visual_kit import scene,victory_gif


class StudioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"studio.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_guild_and_game_isolation(self):
        await save_profile(1,"xo",{"accent":"#55AAFF","motion":False,"mode":"grand"})
        self.assertEqual((await profile(1,"xo"))["mode"],"grand")
        self.assertEqual((await profile(2,"xo"))["mode"],"tactical")
        self.assertTrue((await profile(1,"memory"))["motion"])
        self.assertEqual(len(await profiles(1)),15)

    async def test_actual_local_session_policy_and_explicit_mode(self):
        await save_profile(1,"xo",{"mode":"grand"})
        session=await create_session(guild_id=1,channel_id=2,game_key="xo",players=[3,4],xo_mode="server",modern_classics=True)
        self.assertEqual(len(session["state"]["board"]),25)
        old=await create_session(guild_id=1,channel_id=3,game_key="xo",players=[3,4],xo_mode=None,modern_classics=True)
        self.assertNotIn("xo_mode",old["state"])
        await save_profile(1,"dice",{"mode":"classic"})
        local=await create_session(guild_id=1,channel_id=4,game_key="dice",players=[3,4],modern_classics=True)
        self.assertNotIn("arena_v2",local["state"])

    async def test_upload_persistence_render_and_reset(self):
        b=io.BytesIO();Image.new("RGB",(200,100),"#AABBCC").save(b,"PNG")
        await save_profile(1,"xo",{"background":base64.b64encode(b.getvalue()).decode(),"accent":"#FF99BB","motion":False})
        settings=await profile(1,"xo")
        self.assertTrue(settings["has_background"])
        self.assertNotIn("background",next(p for p in await profiles(1) if p["game_key"]=="xo"))
        a,_=scene("xo",{"id":1})
        custom,t=profile_call(settings,scene,"xo",{"id":1})
        self.assertEqual(t.accent,"#FF99BB")
        self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),custom.convert("RGB")).getbbox())
        self.assertIsNone(profile_call(settings,victory_gif,custom))
        self.assertIsNone(ACTIVE_PROFILE.get())
        await save_profile(1,"xo",{"remove_background":True})
        self.assertFalse((await profile(1,"xo"))["has_background"])

    async def test_invalid_inputs(self):
        for body in ({"accent":"javascript:x"},{"motion":1},{"mode":"bad"},{"background":"bad!"}):
            with self.assertRaises(ValueError):
                await save_profile(1,"xo",body)
