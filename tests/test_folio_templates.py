import io
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image, ImageColor

from profile_card_generator import render_profile_card
from profile_store_db import BUILTIN_PROFILE_TEMPLATES, FOLIO_TEMPLATES


class FolioTests(unittest.TestCase):
    def test_gallery_assets_and_slots(self):
        slugs = [row["slug"] for row in BUILTIN_PROFILE_TEMPLATES]
        self.assertEqual(len(FOLIO_TEMPLATES), 12)
        self.assertEqual(Counter(r["metadata"]["layout"] for r in FOLIO_TEMPLATES),
                         {"square": 4, "wide": 4, "portrait": 4})
        for row in FOLIO_TEMPLATES:
            with self.subTest(template=row["slug"]):
                self.assertEqual(slugs.count(row["slug"]), 1)
                path = Path(__file__).resolve().parents[1] / row["asset_path"]
                with Image.open(path) as frame:
                    self.assertEqual(frame.size, (row["metadata"]["width"], row["metadata"]["height"]))
                    frame.verify()
                meta = row["metadata"]
                self.assertTrue(meta["xp_bar"]["enabled"])
                av, xp = meta["avatar"], meta["xp_bar"]
                self.assertTrue(av["y"] + av["size"] < xp["y"] or av["x"] + av["size"] < xp["x"])
                for stat in meta["stats"]:
                    self.assertGreater(stat["y"], xp["y"] + xp["height"])
                    self.assertLessEqual(stat["x"] + stat["w"], meta["width"])
                    self.assertLessEqual(stat["y"] + stat["h"], meta["height"])

    def test_optional_gallery_image(self):
        photo = io.BytesIO()
        Image.new("RGB", (160, 400), "#00FF33").save(photo, "PNG")
        for layout in ("square", "wide", "portrait"):
            row = next(r for r in FOLIO_TEMPLATES if r["metadata"]["layout"] == layout)
            raw = (Path(__file__).resolve().parents[1] / row["asset_path"]).read_bytes()
            def render(background):
                return Image.open(render_profile_card(
                    {"username": "member"}, template=row, template_bytes=raw,
                    background_bytes=background,
                )).convert("RGB")
            original, custom = render(None), render(photo.getvalue())
            self.assertEqual(custom.getpixel((320, 210)), (0, 255, 51))
            self.assertNotEqual(original.getpixel((320, 210)), custom.getpixel((320, 210)))
            av = row["metadata"]["avatar"]
            center = (av["x"] + av["size"] // 2, av["y"] + av["size"] // 2)
            self.assertEqual(original.getpixel(center), custom.getpixel(center))
            xp = row["metadata"]["xp_bar"]
            point = (xp["x"] + 60, xp["y"] + 10)
            self.assertEqual(original.getpixel(point), custom.getpixel(point))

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
