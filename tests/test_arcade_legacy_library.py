import importlib
import unittest
from prime_games.legacy_library import LEGACY_GAMES,catalog_rows

class LegacyLibraryTests(unittest.TestCase):
    def test_catalog_uses_actual_cogs_not_placeholder_commands(self):
        self.assertEqual(len(catalog_rows()),8)
        for key,item in LEGACY_GAMES.items():
            module=importlib.import_module(f"cogs.{key}")
            cls=getattr(module,item[1])
            self.assertTrue(callable(cls.launch_arcade))
            self.assertEqual(getattr(cls,key).name,key)
