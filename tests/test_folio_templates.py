import unittest
from pathlib import Path

from PIL import Image, ImageColor

from profile_card_generator import render_profile_card
from profile_store_db import BUILTIN_PROFILE_TEMPLATES, FOLIO_TEMPLATES


class FolioTests(unittest.TestCase):
    def test_gallery_assets_and_slots(self):
        slugs = [row["slug"] for row in BUILTIN_PROFILE_TEMPLATES]
        self.assertEqual(len(FOLIO_TEMPLATES), 12)
        for row in FOLIO_TEMPLATES:
            with self.subTest(template=row["slug"]):
                self.assertEqual(slugs.count(row["slug"]), 1)
                path = Path(__file__).resolve().parents[1] / row["asset_path"]
                with Image.open(path) as frame:
                    self.assertEqual(frame.size, (1024, 1536))
                    frame.verify()
                meta = row["metadata"]
                self.assertTrue(meta["xp_bar"]["enabled"])
                self.assertLess(meta["avatar"]["y"] + meta["avatar"]["size"], meta["xp_bar"]["y"])

    def test_live_progress(self):
        row = FOLIO_TEMPLATES[0]
        raw = (Path(__file__).resolve().parents[1] / row["asset_path"]).read_bytes()
        accent = ImageColor.getrgb(row["style"]["accent"])
        for xp, filled in ((0, False), (75, True)):
            out = render_profile_card(
                dict(display_name="عبودي", username="leon", xp=xp, required_xp=100),
                template=row, template_bytes=raw,
            )
            with Image.open(out) as image:
                self.assertEqual(image.size, (1024, 1536))
                self.assertEqual(image.getpixel((512, 1067))[:3] == accent, filled)
