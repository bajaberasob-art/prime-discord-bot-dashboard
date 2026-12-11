import base64
import io
import os
import tempfile
import unittest
from PIL import Image
import database
from prime_games.engine import ensure_game_schema
from prime_games.studio import KEYS,profile,save_profile
from prime_games.studio_assets import normalize,put,get,remove
from prime_games.studio_preview import preview_image,preview_bytes


def data(animated=False):
    out=io.BytesIO()
    a=Image.new("RGB",(160,100),"#9E2534")
    if animated:
        b=Image.new("RGB",a.size,"#2266BB")
        a.save(out,"GIF",save_all=True,append_images=[b],duration=200,loop=0)
    else:a.save(out,"PNG")
    return out.getvalue()


class AssetStudioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"assets.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    def test_normalization_and_invalid_data(self):
        raw,mime,frames=normalize(data(True),"background")
        self.assertEqual(mime,"image/gif")
        self.assertEqual(frames,2)
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.size,(900,570))
            self.assertGreater(image.n_frames,1)
        raw,mime,frames=normalize(data(True),"cover")
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.size,(1280,720))
            self.assertEqual(image.format,"PNG")
        self.assertEqual(frames,1)
        with self.assertRaises(ValueError):normalize(b"not an image","background")

    async def test_private_asset_storage_and_reset(self):
        await put(1,"xo","background",base64.b64encode(data(True)).decode())
        p=await profile(1,"xo")
        self.assertTrue(p["has_background"])
        self.assertEqual(p["assets"]["background"]["frames"],2)
        self.assertIsNone(await get(2,"xo","background"))
        self.assertNotIn("background",await profile(1,"xo",include_background=False))
        await save_profile(1,"xo",{"round_motion":True})
        raw,mime=preview_bytes("xo",await profile(1,"xo"))
        self.assertEqual(mime,"image/gif")
        with Image.open(io.BytesIO(raw)) as gif:
            self.assertGreater(gif.n_frames,1)
        await remove(1,"xo","background")
        self.assertFalse((await profile(1,"xo"))["has_background"])

    async def test_preview_all_fifteen_actual_renderers(self):
        for key in KEYS:
            with self.subTest(game=key):
                settings=await profile(1,key)
                image=preview_image(key,settings)
                self.assertGreaterEqual(image.width,900)
                raw,mime=preview_bytes(key,settings)
                self.assertEqual(mime,"image/jpeg")
                with Image.open(io.BytesIO(raw)) as result:
                    self.assertEqual(result.format,"JPEG")
