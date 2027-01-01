"""User-visible identity and compatibility of previously stored settings."""
import io
import unittest
from pathlib import Path
from copy import deepcopy

from PIL import Image

import database
import prime_ai_control as control
import prime_ai_runtime as runtime
import web_server
from prime_level_controls import controls_with_defaults


class AigesIdentity(unittest.TestCase):
    def test_dashboard_brand_and_entry_points(self):
        dashboard = Path(__file__).resolve().parents[1] / "dashboard"
        for page in ("index.html", "profile-store.html", "profile-store-admin.html"):
            self.assertIn("<title>AIGES", (dashboard / page).read_text(encoding="utf-8"))
        voice = (dashboard / "temp-voice.js").read_text(encoding="utf-8")
        self.assertIn("AIGES Voice", voice)
        self.assertNotIn("لونا فويس", voice)
        app = (dashboard / "app.js").read_text(encoding="utf-8")
        self.assertIn('placeholder: "aiges-arena"', app)
        self.assertNotIn("prime-arena", app)

    def test_maskable_icons(self):
        for size in (192, 512):
            with Image.open(io.BytesIO(web_server.pwa_png(size))) as icon:
                self.assertEqual(icon.size, (size, size))
                self.assertEqual(icon.getpixel((size // 2, size // 2))[:3], (237, 190, 105))

    def test_existing_default_and_custom_identity(self):
        for old, expected in (("P1", "A1"), ("مساعد الفريق", "مساعد الفريق")):
            config = deepcopy(control.DEFAULT_CONTROL_SETTINGS)
            config["natural_commands"]["local_name"] = old
            normalized = control.normalize_control_settings(config)
            self.assertEqual(normalized["natural_commands"]["local_name"], expected)
            self.assertEqual(config["natural_commands"]["local_name"], old)

    def test_saved_titles_preserve_guild_content(self):
        old = {"welcome_embed_footer": "PRIME | TEAM • تطوير abood2026"}
        self.assertIn("AIGES", database._row_to_settings(1, old)["settings"]["welcome_embed_footer"])
        old["welcome_embed_footer"] = "Team PRIME tournament"
        self.assertEqual(database._row_to_settings(1, old)["settings"]["welcome_embed_footer"],
                         old["welcome_embed_footer"])
        values = controls_with_defaults({"top":{"embedTitle":"🏆 PRIME TOP"},
                                        "periodic":{"daily":{"embedTitle":"PRIME guild"}}})
        self.assertEqual(values["top"]["embedTitle"], "🏆 AIGES TOP")
        self.assertEqual(values["periodic"]["daily"]["embedTitle"], "PRIME guild")

    def test_direct_calls(self):
        for name in ("إيجوس", "ايجوس", "AiGeS", "A1", "A١", "إي ون"):
            self.assertEqual(runtime.strip_wake_word(f"يا {name}، هلا"), (True, "هلا"))
            self.assertEqual(runtime.strip_wake_word(f"هلا يا {name}"), (True, "هلا"))

        for name in ("برايم", "PRIME", "P1", "بي ون", "إبراهيم"):
            for text in (f"يا {name}، هلا", f"هلا يا {name}"):
                self.assertEqual(runtime.strip_wake_word(text), (False, text))
