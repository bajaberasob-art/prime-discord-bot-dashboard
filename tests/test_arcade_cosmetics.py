import asyncio
import os
import tempfile
import unittest
import database
from prime_games.engine import ensure_game_schema
from prime_games.cosmetics import buy_cosmetic,equip_cosmetic,equipped_cosmetic,owned_cosmetics,set_cosmetic

class CosmeticTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old=database.DB_NAME
        self.tmp=tempfile.TemporaryDirectory()
        database.DB_NAME=os.path.join(self.tmp.name,"cosmetics.db")
        await database.init_db()
        await ensure_game_schema()

    async def asyncTearDown(self):
        database.DB_NAME=self.old
        self.tmp.cleanup()

    async def test_atomic_purchase_and_equipping(self):
        results=await asyncio.gather(buy_cosmetic(1,2,"neon",80),buy_cosmetic(1,2,"neon",80),return_exceptions=True)
        self.assertEqual(sum(x==80 for x in results),1)
        async with database.connect() as db:
            async with db.execute("SELECT balance FROM users WHERE guild_id=1 AND user_id=2") as cur:
                self.assertEqual((await cur.fetchone())[0],20)
            async with db.execute("SELECT COUNT(*) FROM economy_transactions WHERE kind='arcade_cosmetic'") as cur:
                self.assertEqual((await cur.fetchone())[0],1)
        await equip_cosmetic(1,2,"neon")
        self.assertEqual((await equipped_cosmetic(1,2))["name"],"NEON LEGEND")
        self.assertEqual(await owned_cosmetics(3,2),set())
        with self.assertRaisesRegex(ValueError,"not_owned"):
            await equip_cosmetic(3,2,"neon")

    async def test_price_is_revalidated(self):
        await set_cosmetic(1,"royal",0,True)
        with self.assertRaisesRegex(ValueError,"price_changed"):
            await buy_cosmetic(1,2,"royal",150)
        self.assertEqual(await buy_cosmetic(1,2,"royal",0),0)
