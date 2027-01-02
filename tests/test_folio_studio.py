import io
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import database
import folio_studio
import folio_store
import profile_store_db
import profile_store_public as store


class StudioRenderTests(unittest.TestCase):
    def test_variants(self):
        item = profile_store_db.FOLIO_TEMPLATES[0]
        for key, size in folio_studio.SIZES.items():
            config = {"size": key, "hide": ["voice", "joined", "balance"],
                      "evolution": True, "mode": "smart", "rotation": 42}
            out = folio_studio.render({"display_name":"عبد الله", "level": 200},
                                      item, config, None, None, None, [])
            with Image.open(out) as image:
                self.assertEqual(image.size, size)
                self.assertEqual(image.format, "PNG")
                self.assertEqual(getattr(image, "n_frames", 1), 1)

    def test_clamped_drag_and_invalid_controls(self):
        for size in ("mini", "wide"):
            for rotation in (-137, 0, 90):
                config = folio_studio.clean(dict(size=size, rotation=rotation, x=0, y=100))
                im = folio_studio.photo_fit(Image.new("RGB", (100, 80), "white"), (220, 70), config)
                self.assertGreater(im.getextrema()[0][0], 240)
        with self.assertRaises(ValueError):
            folio_studio.clean(dict(size="mini", zoom=0))


class StudioAccountTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, database, "DB_NAME", database.DB_NAME)
        database.DB_NAME = os.path.join(tmp.name, "studio.db")
        await database.init_db()
        await profile_store_db.ensure_profile_store_schema()
        self.session = {"guild_id": 99, "user_id": 1234}
        async with database.connect() as db:
            await db.execute("INSERT INTO users (guild_id,user_id,balance,bank) VALUES(99,1234,100,0)")
            row = await folio_store.one(db, "SELECT item_id FROM profile_store_items WHERE slug=?", ("folio-dunes",))
            self.item = row[0]
            await db.execute("UPDATE profile_store_items SET metadata_json=? WHERE item_id=?",
                             ('{"studio_rules":{"layout":25,"limit":1}}', self.item))
            await db.commit()

    async def test_purchase_and_studio(self):
        req = dict(action="apply", config=dict(size="mini"), slot="2", item_id=self.item, confirm_cost=25)
        with self.assertRaises(store.StoreActionError):
            await folio_store.save(self.session, req, None)
        await store._purchase_item(self.session, self.item)
        with self.assertRaises(store.StoreActionError):
            await folio_store.save(self.session, dict(req, confirm_cost=0), None)
        await folio_store.save(self.session, req, None)
        await folio_store.save(self.session, dict(req, confirm_cost=0), None)
        cfg = await profile_store_db.get_profile_card_configuration(99, 1234)
        self.assertEqual(cfg["template"]["studio"]["size"], "mini")
        self.assertEqual(cfg["template"]["edition"], "#001/1")
        await folio_store.save(self.session, dict(req, action="reset"), None)
        async with database.connect() as db:
            row = await folio_store.one(db, "SELECT balance FROM users WHERE guild_id=? AND user_id=?", (99,1234))
            self.assertEqual(row[0], 75)
            records = (await folio_store.library(db,99,1234))["records"]
            self.assertNotIn("active", records[str(self.item)])
            self.assertIn("2", records[str(self.item)]["slots"])

    async def test_limited_gift(self):
        await store._purchase_item(self.session, self.item, recipient=5678, expected=[0, "moon"])
        with self.assertRaises(store.StoreActionError):
            await store._purchase_item(self.session, self.item)
        async with database.connect() as db:
            row = await folio_store.one(db, "SELECT user_id FROM user_profile_inventory WHERE item_id=?", (self.item,))
            self.assertEqual(row[0], 5678)
