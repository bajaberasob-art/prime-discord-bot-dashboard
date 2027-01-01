"""Regression tests for owner-configured cosmetic role ordering."""
import json
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord
import database
import guild_backup
from aigon import store
from aigon.market import Market, color_priority_bounds, prioritize_color

GID = 123456789012345678
ANCHOR = GID + 1
COLOR = GID + 2
STAFF = GID + 3
BOT = GID + 4
ORDINARY = GID + 5


class ColorPriorityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", directory.name + "/db"))
        database.invalidate_guild_settings(GID)
        await database.init_db()
        await store.initialize()
        self.items = store.defaults()
        self.items["1"]["price"] = 40
        await store.save(GID, 20, 0, self.items, panel=(50, 60), color_anchor=str(ANCHOR))
        self.guild = NS(id=GID, channels=[], features=[])
        self.role_data = {
            GID: (0, discord.Permissions.none()),
            COLOR: (1, discord.Permissions.none()),
            ORDINARY: (2, discord.Permissions(view_channel=True)),
            ANCHOR: (3, discord.Permissions(view_channel=True)),
            STAFF: (4, discord.Permissions(manage_messages=True)),
            BOT: (5, discord.Permissions.all()),
        }
        self.roles = self.make_roles()
        self.guild.roles = list(self.roles.values())
        self.guild.me = NS(top_role=self.roles[BOT], guild_permissions=discord.Permissions.all())
        self.guild.get_role = lambda rid: self.roles.get(rid)
        self.guild.fetch_roles = AsyncMock(side_effect=lambda: list(self.roles.values()))
        self.guild.edit_role_positions = AsyncMock(side_effect=self.move)

    def make_roles(self):
        return {rid: discord.Role(guild=self.guild, state=None, data={
            "id": str(rid), "name": "Yellow" if rid == COLOR else str(rid), "position": pos, "permissions": str(perm.value),
            "colors": {"primary_color": 0xFFDF00 if rid == COLOR else 0}, "hoist": False, "managed": False,
            "mentionable": False,
        }) for rid, (pos, perm) in self.role_data.items()}

    async def move(self, *, positions, reason):
        role, target = next(iter(positions.items()))
        old = self.role_data[role.id][0]
        for rid, (pos, perm) in list(self.role_data.items()):
            if rid == role.id:
                self.role_data[rid] = target, perm
            elif old < pos <= target:
                self.role_data[rid] = pos - 1, perm
            elif target <= pos < old:
                self.role_data[rid] = pos + 1, perm
        self.roles = self.make_roles()
        self.guild.roles = list(self.roles.values())
        self.guild.me.top_role = self.roles[BOT]
        return self.guild.roles

    async def test_moves_above_anchor_below_staff_only_once(self):
        role = await prioritize_color(self.guild, self.roles[COLOR], str(ANCHOR), {"1": COLOR})
        self.assertLess(self.roles[ANCHOR], role)
        self.assertLess(role, self.roles[STAFF])
        self.assertEqual(set(self.guild.edit_role_positions.await_args.kwargs["positions"]), {self.roles[COLOR]})
        await prioritize_color(self.guild, role, str(ANCHOR), {"1": COLOR})
        self.guild.edit_role_positions.assert_awaited_once()

    async def test_rejects_staff_bot_and_bound_anchor(self):
        for anchor in (STAFF, BOT, COLOR, GID + 99):
            with self.assertRaises(store.ShopError):
                await color_priority_bounds(self.guild, str(anchor), {"1": COLOR})
        self.guild.edit_role_positions.assert_not_awaited()

    async def test_none_never_moves(self):
        self.assertIs(await prioritize_color(self.guild, self.roles[COLOR], "", {}), self.roles[COLOR])
        self.guild.fetch_roles.assert_not_awaited()

    async def test_purchase_positions_before_delivery_and_reselect_is_free(self):
        await store.bind(GID, "1", COLOR)
        member = NS(id=30, bot=False, guild=self.guild, roles=[self.roles[ORDINARY]],
                    add_roles=AsyncMock(), remove_roles=AsyncMock())
        self.guild.fetch_member = AsyncMock(return_value=member)
        await database.get_or_create_user(30, GID)
        market = Market()
        async def delivered(role, **kwargs):
            self.assertGreater(role, self.roles[ANCHOR])
            member.roles.append(role)
        member.add_roles.side_effect = delivered
        await market.checkout(self.guild, 30, 7, "1", 1, 40)
        self.assertEqual((await database.get_or_create_user(30, GID))["balance"], 60)
        result = await market.checkout(self.guild, 30, 8, "1", 1, 0)
        self.assertIn("دون خصم", result)
        self.assertEqual((await database.get_or_create_user(30, GID))["balance"], 60)

    async def test_failed_priority_refunds(self):
        await store.bind(GID, "1", COLOR)
        member = NS(id=30, bot=False, guild=self.guild, roles=[], add_roles=AsyncMock())
        self.guild.fetch_member = AsyncMock(return_value=member)
        await database.get_or_create_user(30, GID)
        self.guild.edit_role_positions.side_effect = discord.Forbidden(NS(status=403, reason="denied"), "denied")
        with self.assertRaisesRegex(store.ShopError, "تعذّر رفع"):
            await Market().checkout(self.guild, 30, 7, "1", 1, 40)
        member.add_roles.assert_not_awaited()
        self.assertEqual((await database.get_or_create_user(30, GID))["balance"], 100)

    async def test_priority_persists_across_save_recovery_and_legacy_backup(self):
        await store.save(GID, 20, 1, self.items)
        async with database.connect() as db:
            await db.execute("DELETE FROM aigon_shops WHERE guild=?", (GID,))
            await db.commit()
        self.assertEqual((await store.shop(GID))["color_anchor"], str(ANCHOR))
        raw, _ = guild_backup.create_guild_backup(GID)
        backup = json.loads(raw)
        for name in ("aigon_shops", "aigon_audit"):
            table = backup["tables"][name]
            index = table["columns"].index("color_anchor")
            table["columns"].pop(index)
            for row in table["rows"]:
                row.pop(index)
        guild_backup.restore_guild_backup(GID, json.dumps(backup))
        self.assertEqual((await store.shop(GID))["color_anchor"], "")

    async def test_invalid_anchor_rejected_and_clear_persists(self):
        with self.assertRaises(store.ShopError):
            await store.save(GID, 20, 1, self.items, color_anchor="bad")
        await store.save(GID, 20, 1, self.items, color_anchor="")
        self.assertEqual((await store.shop(GID))["color_anchor"], "")

    async def test_owner_api_saves_anchor_and_rejects_protected_role(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from aigon.api import register
        self.guild.owner_id = 20
        authorize = AsyncMock(return_value=({"id": "21"}, self.guild))
        routes = web.RouteTableDef()
        register(routes, authorize, lambda request: request.json(), lambda: NS(market=Market()))
        app = web.Application()
        app.add_routes(routes)
        url = f"/api/guild/{GID}/economy/market"
        body = dict(action="save", revision=1, items=self.items, color_anchor=str(ORDINARY))
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.post(url, json=body)).status, 403)
            authorize.return_value = ({"id": "20"}, self.guild)
            denied = await client.post(url, json=dict(body, color_anchor=str(STAFF)))
            self.assertEqual(denied.status, 400)
            self.assertEqual((await store.shop(GID))["revision"], 1)
            saved = await client.post(url, json=body)
            self.assertEqual(saved.status, 200)
            self.assertEqual((await saved.json())["color_anchor"], str(ORDINARY))
            self.assertEqual((await (await client.get(url)).json())["color_anchor"], str(ORDINARY))
