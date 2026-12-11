import asyncio
import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema
from prime_games.game_catalog import catalog,save_entry,game_entry,resolve_guild_shortcut,guild_shortcut_sections
from prime_games.arcade_settings import game_settings

class CatalogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME;self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"catalog.db")
        await database.init_db();await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old;self.tmp.cleanup()

    async def test_renaming_and_alias_replacement_is_guild_scoped(self):
        await save_entry(1,"live","mafia","مدينة الغموض",[".مدينة","city"],False)
        self.assertEqual(await resolve_guild_shortcut(1,".city"),("live","mafia"))
        self.assertIsNone(await resolve_guild_shortcut(1,".مافيا"))
        self.assertEqual(await resolve_guild_shortcut(2,".مافيا"),("live","mafia"))
        self.assertFalse((await game_entry(1,"live","mafia"))["enabled"])
        self.assertEqual(next(r for r in await game_settings(1) if r["key"]=="mafia")["name"],"مدينة الغموض")
        self.assertTrue((await game_entry(2,"live","mafia"))["enabled"])

    async def test_party_and_room_keys_are_independent(self):
        await save_entry(1,"party","math","حساب فوري",[],False)
        self.assertFalse((await game_entry(1,"party","math"))["enabled"])
        self.assertTrue((await game_entry(1,"room","math"))["enabled"])
        self.assertIsNone(await resolve_guild_shortcut(1,".حساب"))
        self.assertEqual(await resolve_guild_shortcut(1,".math_duel"),("room","math"))

    async def test_conflict_reserved_and_concurrent_saves(self):
        for alias in ("ألعاب","مافيا"):
            with self.assertRaises(ValueError):
                await save_entry(1,"party","flag","علم",[alias],True)
        results=await asyncio.gather(save_entry(1,"party","flag","علم",["special"],True),save_entry(1,"party","geo","دول",["special"],True),return_exceptions=True)
        self.assertEqual(sum(isinstance(x,ValueError) for x in results),1)
        with self.assertRaises(ValueError):
            await save_entry(1,"party","flag","علم",["bad alias"],True)
        with self.assertRaises(ValueError):
            await save_entry(1,"party","flag","علم",["admin"],True,reserved=["admin"])
        rows=[row async for row in guild_shortcut_sections(1)]
        self.assertTrue(all(len(value)<=1024 for _,value in rows))
