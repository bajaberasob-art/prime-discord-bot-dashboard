"""English cosmetic role names without changing catalog numbers or ownership."""
import re
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord
import database
from aigon import COLORS, store
from aigon.color_names import PALETTE_NAMES, catalog_color_names, color_role_name
from aigon.market import Market


class ColorNameTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", folder.name + "/db"))
        database.invalidate_guild_settings(10)
        await database.init_db()
        await store.initialize()
        self.items = store.defaults()
        self.items["1"]["price"] = 40
        await store.save(10, 20, 0, self.items, panel=(50, 60))
        self.member = NS(id=30, bot=False, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock())
        self.guild = NS(id=10, roles=[], channels=[], features=[], get_role=lambda _: None,
                        me=NS(guild_permissions=discord.Permissions.all()),
                        fetch_member=AsyncMock(return_value=self.member),
                        create_role=AsyncMock(return_value=NS(id=91)))
        self.member.guild = self.guild
        await database.get_or_create_user(30, 10)

    def test_all_90_names_are_unique_english_and_keep_ids(self):
        self.assertEqual(len(COLORS), len(PALETTE_NAMES))
        self.assertEqual(len(set(PALETTE_NAMES)), 90)
        self.assertEqual(color_role_name("1"), "Yellow")
        self.assertEqual(color_role_name("81"), "White")
        self.assertTrue(all(re.fullmatch(r"[A-Za-z ]+", name) for name in PALETTE_NAMES))
        self.assertEqual(set(catalog_color_names(self.items)), set(self.items))

    def test_custom_and_gradient_names_follow_hex_not_display_name(self):
        self.assertEqual(color_role_name("91", {"hex":"#ff0000", "name":"Special 91"}), "Red")
        self.assertEqual(color_role_name("91", {"hex":"#0000FF", "secondary_hex":"#FF0000"}),
                         "Blue to Red Gradient")
        self.assertEqual(color_role_name("91", {"hex":"#FF0000", "secondary_hex":"#FF0001"}),
                         "Red Gradient")
        self.assertEqual(color_role_name("1", {"name":"Different display name"}), "Yellow")

    async def test_purchase_creates_yellow_with_original_slot_and_permissions(self):
        result = await Market().checkout(self.guild, 30, 7, "1", 1, 40)
        self.assertIn("Yellow", result)
        payload = self.guild.create_role.await_args.kwargs
        self.assertEqual(payload["name"], "Yellow")
        self.assertEqual(payload["colour"].value, 0xFFDF00)
        self.assertEqual(payload["permissions"].value, 0)
        self.assertEqual(await store.roles(10), {"1": 91})
        self.assertEqual(await store.inventory(10, 30), ["1"])

    async def test_existing_role_renamed_in_place_and_current_holder_reselects_free(self):
        await Market().checkout(self.guild, 30, 7, "1", 1, 40)
        existing = NS(id=91, name="AIGES · 01", colour=discord.Colour(0xFFDF00),
                      secondary_colour=None, edit=AsyncMock())
        renamed = NS(id=91, name="Yellow", colour=existing.colour, secondary_colour=None)
        existing.edit.return_value = renamed
        self.guild.get_role = lambda rid: existing if rid == 91 else None
        self.member.roles = [existing]
        self.guild.create_role.reset_mock()
        with patch("aigon.market.check_role", AsyncMock()):
            result = await Market().checkout(self.guild, 30, 8, "1", 1, 0)
        self.assertIn("Yellow", result)
        self.assertIn("دون خصم", result)
        existing.edit.assert_awaited_once_with(name="Yellow", reason="AIGON English color name")
        self.guild.create_role.assert_not_awaited()
        self.assertEqual(await store.roles(10), {"1": 91})
        self.assertEqual((await database.get_or_create_user(30, 10))["balance"], 60)

    async def test_custom_gradient_and_personal_role_have_different_naming_rules(self):
        self.guild.features = ["ENHANCED_ROLE_COLORS"]
        self.items["91"] = dict(self.items["1"], hex="#0000FF", secondary_hex="#FF0000")
        self.items["personal"] = dict(self.items["1"])
        await store.save(10, 20, 1, self.items)
        market = Market()
        await market.checkout(self.guild, 30, 7, "91", 2, 40)
        self.assertEqual(self.guild.create_role.await_args.kwargs["name"], "Blue to Red Gradient")
        roles = [discord.Role(guild=self.guild, state=None, data={
            "id": str(rid), "name": name, "position": rid - 90, "permissions": "0",
            "colors": {"primary_color": 0x0000FF}, "hoist": False, "managed": False, "mentionable": False,
        }) for rid, name in [(91, "Blue to Red Gradient"), (92, "My Role")]]
        self.guild.create_role.return_value = roles[1]
        self.guild.fetch_roles = AsyncMock(return_value=roles)
        await market.checkout(self.guild, 30, 8, "personal", 2, 40, ("My Role", "91"))
        self.guild.fetch_roles.assert_awaited_once()
        self.assertEqual(self.guild.create_role.await_args.kwargs["name"], "My Role")

    async def test_modified_role_is_not_renamed_and_paid_purchase_refunds(self):
        await store.bind(10, "1", 91)
        existing = NS(id=91, name="AIGES · 01", colour=discord.Colour(0xFF0000),
                      secondary_colour=None, edit=AsyncMock())
        self.guild.get_role = lambda rid: existing if rid == 91 else None
        with patch("aigon.market.check_role", AsyncMock()):
            with self.assertRaises(store.ShopError):
                await Market().checkout(self.guild, 30, 7, "1", 1, 40)
        existing.edit.assert_not_awaited()
        self.assertEqual((await database.get_or_create_user(30, 10))["balance"], 100)
