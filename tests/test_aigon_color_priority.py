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
from aigon.market import Market, color_priority_bounds, prioritize_color, prioritize_color_upper, prioritize_personal, sync_color_positions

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

    async def test_personal_above_custom_color_without_moving_selected_role(self):
        self.role_data[ORDINARY] = 1, discord.Permissions.none()
        self.role_data[COLOR] = 3, discord.Permissions.none()
        self.role_data[ANCHOR] = 2, discord.Permissions(view_channel=True)
        self.roles = self.make_roles()
        self.guild.roles = list(self.roles.values())
        self.guild.me.top_role = self.roles[BOT]
        bindings = {"91": COLOR, "p30": ORDINARY, f"r{ANCHOR}": ANCHOR}
        for _ in range(2):
            await prioritize_personal(self.guild, bindings, ceiling=str(STAFF))
        self.assertLess(self.roles[COLOR], self.roles[ORDINARY])
        self.assertLess(self.roles[ORDINARY], self.roles[STAFF])
        self.assertLess(self.roles[ANCHOR], self.roles[COLOR])
        self.guild.edit_role_positions.assert_awaited_once()
        self.assertEqual(set(self.guild.edit_role_positions.await_args.kwargs["positions"]), {self.roles[ORDINARY]})

    async def test_new_color_goes_directly_below_personal(self):
        self.role_data[ORDINARY] = 3, discord.Permissions.none()
        self.role_data[ANCHOR] = 2, discord.Permissions(view_channel=True)
        self.roles = self.make_roles()
        self.guild.roles = list(self.roles.values())
        self.guild.me.top_role = self.roles[BOT]
        count, failed = await sync_color_positions(self.guild, str(STAFF), {"1": COLOR, "p30": ORDINARY})
        self.assertEqual((count, failed), (1, []))
        self.assertLess(self.roles[ANCHOR], self.roles[COLOR])
        self.assertLess(self.roles[COLOR], self.roles[ORDINARY])
        self.guild.edit_role_positions.assert_awaited_once()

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

    async def test_upper_limit_reorders_existing_colors_and_keeps_ordinary_roles(self):
        second = GID + 6
        self.role_data[second] = (1, discord.Permissions.none())
        self.role_data[COLOR] = (2, discord.Permissions.none())
        self.role_data[ORDINARY] = (3, discord.Permissions(view_channel=True))
        self.role_data[ANCHOR] = (4, discord.Permissions(view_channel=True))
        self.role_data[STAFF] = (5, discord.Permissions(manage_messages=True))
        self.role_data[BOT] = (6, discord.Permissions.all())
        self.roles = self.make_roles()
        self.guild.me.top_role = self.roles[BOT]
        bindings = {"1": COLOR, "2": second, "p30": ORDINARY}
        count, failed = await sync_color_positions(self.guild, str(STAFF), bindings)
        self.assertEqual((count, failed), (2, []))
        self.assertEqual({self.roles[COLOR].position, self.roles[second].position}, {3, 4})
        self.assertLess(self.roles[ANCHOR], self.roles[COLOR])
        self.assertLess(self.roles[COLOR], self.roles[STAFF])
        self.assertEqual(self.roles[ORDINARY].position, 1)
        await sync_color_positions(self.guild, str(STAFF), bindings)
        self.assertEqual(self.guild.edit_role_positions.await_count, 2)

    async def test_upper_limit_moves_down_when_needed(self):
        role = await prioritize_color_upper(self.guild, self.roles[COLOR], str(STAFF), {"1": COLOR})
        self.assertEqual(role.position, self.roles[STAFF].position - 1)
        role = await prioritize_color_upper(self.guild, role, str(ORDINARY), {"1": COLOR})
        self.assertEqual(role.position, self.roles[ORDINARY].position - 1)

    async def test_upper_limit_can_move_above_staff_without_permissions(self):
        staff_permissions = self.roles[STAFF].permissions.value
        role = await prioritize_color_upper(self.guild, self.roles[COLOR], str(BOT), {"1": COLOR})
        self.assertGreater(role, self.roles[STAFF])
        self.assertLess(role, self.roles[BOT])
        self.assertEqual(role.permissions.value, 0)
        self.assertEqual(self.roles[STAFF].permissions.value, staff_permissions)
        self.assertEqual(self.guild.edit_role_positions.await_args.kwargs["positions"], {role: role.position})

    async def test_upper_limit_rejects_above_bot_and_bound_role(self):
        above_bot = GID + 6
        self.role_data[above_bot] = (6, discord.Permissions.none())
        self.roles = self.make_roles()
        self.guild.me.top_role = self.roles[BOT]
        for ceiling in (above_bot, COLOR):
            with self.assertRaises(store.ShopError):
                await color_priority_bounds(self.guild, str(ceiling), {"1": COLOR}, upper=True)

    async def test_upper_limit_saved_and_restored(self):
        await store.save(GID, 20, 1, self.items, color_anchor="", color_ceiling=str(STAFF))
        async with database.connect() as db:
            await db.execute("DELETE FROM aigon_shops WHERE guild=?", (GID,))
            await db.commit()
        self.assertEqual((await store.shop(GID))["color_ceiling"], str(STAFF))
        raw, _ = guild_backup.create_guild_backup(GID)
        guild_backup.restore_guild_backup(GID, raw)
        self.assertEqual((await store.shop(GID))["color_ceiling"], str(STAFF))
        await store.save(GID, 20, 2, self.items, color_ceiling="")
        self.assertEqual((await store.shop(GID))["color_ceiling"], "")

    async def test_owner_api_applies_ceiling_to_existing_roles(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from aigon.api import register
        await store.bind(GID, "1", COLOR)
        self.guild.owner_id = 20
        routes = web.RouteTableDef()
        register(routes, AsyncMock(return_value=({"id": "20"}, self.guild)),
                 lambda request: request.json(), lambda: NS(market=Market()))
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            response = await client.post(f"/api/guild/{GID}/economy/market", json=dict(
                action="save", revision=1, items=self.items, color_anchor="", color_ceiling=str(BOT)))
            self.assertEqual(response.status, 200)
            result = await response.json()
            self.assertEqual(result["color_sync"], {"count": 1, "failed": []})
            self.assertEqual(result["color_ceiling"], str(BOT))
            self.assertGreater(self.roles[COLOR], self.roles[STAFF])
            self.assertEqual(self.roles[COLOR].position, self.roles[BOT].position - 1)

    async def test_checkout_uses_ceiling_before_first_delivery(self):
        await store.save(GID, 20, 1, self.items, color_anchor="", color_ceiling=str(BOT))
        await store.bind(GID, "1", COLOR)
        member = NS(id=30, bot=False, guild=self.guild, roles=[self.roles[ORDINARY]],
                    add_roles=AsyncMock(), remove_roles=AsyncMock())
        self.guild.fetch_member = AsyncMock(return_value=member)
        await database.get_or_create_user(30, GID)

        async def delivered(role, **kwargs):
            self.assertGreater(role, self.roles[STAFF])
            self.assertEqual(role.position, self.roles[BOT].position - 1)
            member.roles.append(role)

        member.add_roles.side_effect = delivered
        await Market().checkout(self.guild, 30, 7, "1", 2, 40)
        member.add_roles.assert_awaited_once()

    async def test_repair_when_single_move_does_not_stick(self):
        async def simulate_discord(*, positions, reason):
            if len(positions) == 1:
                return self.guild.roles
            self.assertEqual({r.id: pos for r, pos in positions.items()},
                             {ORDINARY: 1, ANCHOR: 2, COLOR: 3})
            for role, pos in positions.items():
                self.role_data[role.id] = (pos, role.permissions)
            self.roles = self.make_roles()
            return list(self.roles.values())

        self.guild.edit_role_positions.side_effect = simulate_discord
        count, failed = await sync_color_positions(self.guild, str(STAFF), {"1": COLOR})
        self.assertEqual((count, failed), (1, []))
        self.assertEqual(self.guild.edit_role_positions.await_count, 2)
        self.assertEqual(self.roles[COLOR].position, 3)

    async def test_failed_repair_refunds_without_delivery(self):
        await store.save(GID, 20, 1, self.items, color_anchor="", color_ceiling=str(STAFF))
        await store.bind(GID, "1", COLOR)
        member = NS(id=30, bot=False, guild=self.guild, roles=[], add_roles=AsyncMock())
        self.guild.fetch_member = AsyncMock(return_value=member)
        await database.get_or_create_user(30, GID)
        self.guild.edit_role_positions.side_effect = None
        self.guild.edit_role_positions.return_value = self.guild.roles
        with self.assertRaisesRegex(store.ShopError, "لم يثبت"):
            await Market().checkout(self.guild, 30, 7, "1", 2, 40)
        member.add_roles.assert_not_awaited()
        self.assertEqual((await database.get_or_create_user(30, GID))["balance"], 100)
