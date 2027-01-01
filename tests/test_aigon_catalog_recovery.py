"""Regression coverage for the absent AIGON catalog / orphaned audit outage."""
import asyncio
import json
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import discord
import database
from aigon import store
from aigon.api import register
from aigon.market import Market
from aigon.panel import active, PANEL_TITLE


class CatalogRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", directory.name + "/db"))
        await database.init_db()
        await store.initialize()
        self.items = store.defaults()
        self.items["1"]["price"] = 72
        self.items["2"].update(price=13, level=5)
        await store.save(10, 20, 0, self.items, panel=(50, 60))
        await database.get_or_create_user(30, 10)

    async def remove_catalog(self, *, strip_checkpoint=False):
        async with database.connect() as db:
            await db.execute("DELETE FROM aigon_shops WHERE guild=10")
            if strip_checkpoint:
                await db.execute("UPDATE aigon_audit SET catalog=NULL,channel=NULL,message=NULL WHERE guild=10")
            await db.commit()

    async def test_exact_checkpoint_recovery_on_concurrent_clicks(self):
        await store.reserve(7, 10, 30, "1", 1, 72)
        await store.sending(7, 91, 1)
        await store.settle(7, True)
        await self.remove_catalog()
        views = await asyncio.gather(*(store.shop(10) for _ in range(4)))
        for result in views:
            self.assertEqual((result["revision"], result["channel"], result["message"]), (1, "50", "60"))
            self.assertEqual(result["items"], self.items)
        self.assertEqual(await store.inventory(10, 30), ["1"])
        self.assertEqual((await database.get_or_create_user(30, 10))["balance"], 28)
        await active(NS(guild_id=10, channel_id=50), 60)
        with self.assertRaises(store.ShopError):
            await active(NS(guild_id=10, channel_id=50), 61)

    async def test_startup_backfills_legacy_current_catalog(self):
        async with database.connect() as db:
            await db.execute("UPDATE aigon_audit SET catalog=NULL,channel=NULL,message=NULL WHERE guild=10")
            await db.commit()
        await store.initialize()
        await self.remove_catalog()
        await store.initialize()
        self.assertEqual((await store.shop(10))["items"], self.items)
        self.assertEqual(await store.published_guilds(), [10])

    async def test_backup_keeps_catalog_checkpoint_owner_scoped(self):
        import guild_backup
        raw, _ = await asyncio.to_thread(guild_backup.create_guild_backup, 10)
        public, _ = await asyncio.to_thread(guild_backup.create_guild_backup, 10, include_aigon=False)
        audit = json.loads(raw)["tables"]["aigon_audit"]
        self.assertEqual(json.loads(audit["rows"][0][audit["columns"].index("catalog")]), self.items)
        self.assertNotIn("aigon_audit", json.loads(public)["tables"])
        await self.remove_catalog(strip_checkpoint=True)
        await asyncio.to_thread(guild_backup.restore_guild_backup, 10, raw)
        await self.remove_catalog()
        self.assertEqual((await store.shop(10))["items"], self.items)

    async def test_invalid_checkpoint_never_defaults_to_free(self):
        await self.remove_catalog()
        async with database.connect() as db:
            await db.execute("UPDATE aigon_audit SET catalog='{}' WHERE guild=10")
            await db.commit()
        self.assertEqual((await store.shop(10))["revision"], 0)
        with self.assertRaises(store.ShopError):
            await active(NS(guild_id=10, channel_id=50), 60)

    async def test_stop_checkpoint_never_reactivates_revoked_panel(self):
        await store.save(10, 20, 1, self.items, panel=(None, None))
        await self.remove_catalog()
        await store.initialize()
        result = await store.shop(10)
        self.assertEqual(result["revision"], 2)
        self.assertEqual((result["channel"], result["message"]), ("", ""))
        with self.assertRaises(store.ShopError):
            await active(NS(guild_id=10, channel_id=50), 60)

    async def test_newer_audit_without_catalog_does_not_revive_old_checkpoint(self):
        async with database.connect() as db:
            await db.execute("INSERT INTO aigon_audit(guild,editor,revision,action) VALUES(10,20,8,'stop')")
            await db.commit()
        await self.remove_catalog()
        await store.initialize()
        self.assertEqual((await store.shop(10))["revision"], 0)
        with self.assertRaises(store.ShopError):
            await active(NS(guild_id=10, channel_id=50), 60)
        await store.save(10, 20, 0, self.items, panel=(50, 60))
        self.assertEqual((await store.shop(10))["revision"], 9)
        self.assertEqual([r["revision"] for r in (await store.analytics(10))["audit"]], [9, 8, 1])

    async def test_recover_reuses_original_message_only_after_owner_confirmation(self):
        await store.reserve(7, 10, 30, "1", 1, 72)
        await store.sending(7, 91, 1)
        await store.settle(7, True)
        await self.remove_catalog(strip_checkpoint=True)
        guild = NS(id=10, owner_id=20, me=NS(id=999, guild_permissions=discord.Permissions.all()),
                   features=[], get_role=lambda _: None)
        channel = MagicMock(spec=discord.TextChannel, id=50, guild=guild)
        channel.permissions_for.return_value = discord.Permissions.all()
        message = NS(id=60, author=NS(id=999), embeds=[NS(title=PANEL_TITLE)],
                     attachments=[NS(filename="aigon-colors.png")], components=[])
        message.edit = AsyncMock()
        channel.fetch_message = AsyncMock(return_value=message)
        channel.send = AsyncMock()
        guild.get_channel = lambda cid: channel if cid == 50 else None
        owner_id = "21"
        async def auth(request, write):
            return {"id": owner_id}, guild
        snapshots = []
        async def persist():
            snapshots.append(await store.shop(10))
            message.edit.assert_not_awaited()
        routes = web.RouteTableDef()
        market = Market()
        register(routes, auth, lambda req: req.json(), lambda: NS(market=market, bot=NS(persist_guild_restore=persist)))
        app = web.Application()
        app.add_routes(routes)
        url = "/api/guild/10/economy/market"
        body = dict(action="recover", revision=0, channel="50", message="60", items=self.items)
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.post(url, json=body)).status, 403)
            owner_id = "20"
            self.assertEqual((await client.post(url, json=body)).status, 400)
            body["confirm_catalog"] = True
            message.author.id = 777
            self.assertEqual((await client.post(url, json=body)).status, 400)
            message.author.id = 999
            response = await client.post(url, json=body)
            self.assertEqual(response.status, 200)
            self.assertTrue((await response.json())["panel_ready"])
            self.assertEqual((await store.shop(10))["revision"], 2)
            self.assertEqual(snapshots[0]["items"], self.items)
            message.edit.assert_awaited_once()
            channel.send.assert_not_awaited()
            self.assertEqual((await client.post(url, json=dict(body, revision=2))).status, 400)
        self.assertEqual(await store.inventory(10, 30), ["1"])
        self.assertEqual((await database.get_or_create_user(30, 10))["balance"], 28)


if __name__ == "__main__":
    unittest.main()
