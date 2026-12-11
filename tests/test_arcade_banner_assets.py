import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from prime_games.banner_assets import banner_file, banner_path
from prime_games.arcade_art import render_game_cover
from prime_games.portal import render_arcade_banner
from prime_games.legacy_ui import legacy_art


class ArcadeBannerTests(unittest.TestCase):
    def test_original_artwork_and_attachment_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for key in ("hero","crystal","mafia"):
                Image.new("RGB",(1280,720),"#26354a").save(root/f"{key}.png")
            with patch("prime_games.banner_assets.BANNER_ROOT",root):
                for file,filename in (
                    (render_arcade_banner(),"prime-arcade-portal.png"),
                    (render_game_cover("crystal"),"prime-arcade-portal.png"),
                    (legacy_art("mafia"),"prime-live-game.png"),
                ):
                    try:
                        self.assertEqual(file.filename,filename)
                        with Image.open(file.fp) as image:
                            self.assertEqual(image.size,(1280,720))
                            image.verify()
                    finally:
                        file.close()
                self.assertIsNone(banner_path("../hero"))
                self.assertIsNone(banner_file("unknown","test.png"))

    def test_missing_and_invalid_file_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"crystal.png").write_bytes(b"bad file")
            with patch("prime_games.banner_assets.BANNER_ROOT",root):
                self.assertIsNone(banner_file("crystal","test.png"))
                for key in ("crystal","xo"):
                    file=render_game_cover(key)
                    try:
                        with Image.open(file.fp) as image:
                            self.assertEqual(image.size,(1200,520))
                    finally:
                        file.close()
