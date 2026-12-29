import unittest
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from image_text import FONT_DIR, clean_text, coverage, draw_text, ellipsize, readable_name, text_runs, text_width


class ImageTextTests(unittest.TestCase):
    def setUp(self):
        self.font = ImageFont.truetype(str(FONT_DIR / "DejaVuSans.ttf"), 34)

    def test_decorative_latin_is_readable_and_unknown_only_name_uses_handle(self):
        self.assertEqual(clean_text("𝕬𝕴𝕲𝕰𝕾 مُحَمَّد\u202e"), "AIGES مُحَمَّد")
        self.assertEqual(readable_name("\U0010ffff\ufffd", "member123"), "member123")
        self.assertEqual(readable_name("علي\U0010ffff Lee", "member123"), "علي… Lee")

    @unittest.skipUnless(Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc").is_file(),
                         "Noto CJK is installed by the deployment image")
    def test_cjk_uses_real_glyphs_in_mixed_arabic_and_latin_text(self):
        line = "مُحَمَّد Alex · 日本語 かな 中文 \U0010ffff"
        runs = text_runs(line, self.font)
        japanese = [(text, font) for text, font, _ in runs if "日" in text]
        self.assertTrue(japanese)
        self.assertIn("CJK", japanese[0][1].getname()[0])
        for text, font, _ in runs:
            self.assertTrue(all(ord(char) in coverage(font.path, font.index) for char in text))
        self.assertTrue(any("…" in text for text, _, _ in runs))
        image = Image.new("RGB", (800, 88), "black")
        draw_text(ImageDraw.Draw(image), (790, 10), line, font=self.font, fill="white", anchor="ra")
        self.assertIsNotNone(image.getbbox())
        self.assertLessEqual(image.getbbox()[2], 800)

    def test_ellipsizing_uses_the_rendered_width(self):
        fitted = ellipsize("أحمد 𝕬𝖑𝖊𝖝 · اسم طويل", 155, self.font)
        self.assertTrue(fitted.endswith("…"))
        self.assertLessEqual(text_width(fitted, self.font), 155)
