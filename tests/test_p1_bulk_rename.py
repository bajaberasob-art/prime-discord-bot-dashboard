import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from prime_ai import bulk_rename, category_preview

STYLE = ("BOLD ITALIC", "◇ ")

class BulkRenameTests(unittest.TestCase):
    def test_scope_and_sample(self):
        self.assertEqual(bulk_rename.parse("اعيد تسمية كل القنوات بهذا الخط ◇ 𝑬𝑵𝑻𝑹𝒀"), ("channels", STYLE))
        self.assertEqual(bulk_rename.parse("غير كل الكاتيقوريات لهذا الخط"), ("categories", None))
        self.assertEqual(bulk_rename.parse("غير كل اسماء الكاتورجي لهذا الخط ◇ 𝑬𝑵𝑻𝑹𝒀"), ("categories", STYLE))
        self.assertEqual(bulk_rename.parse("لا غير كل الكاتورجي لهذا الخط"), ("categories", None))
        self.assertIsNone(bulk_rename.parse("لا تغير كل القنوات بهذا الخط ◇ 𝑬𝑵𝑻𝑹𝒀"))
        self.assertIsNone(bulk_rename.parse("احذف كل القنوات بهذا الخط ◇ 𝑬𝑵𝑻𝑹𝒀"))
    def test_rename_only_and_preserve_arabic(self):
        step = bulk_rename.make_step(1581429698984939692, "عهد الأصدقاء ENTRY", STYLE)
        self.assertEqual(step["tool"], "rename_channel")
        self.assertEqual(step["restore_expected"], "عهد الأصدقاء ENTRY")
        self.assertEqual(step["arguments"]["name"], "◇ عهد الأصدقاء 𝑬𝑵𝑻𝑹𝒀")
        self.assertEqual(bulk_rename.exact_name(step, step["restore_expected"]), step["arguments"]["name"])
        self.assertIsNone(bulk_rename.make_step(1581429698984939692, step["arguments"]["name"], STYLE))
        step["arguments"]["name"] = "wrong"
        with self.assertRaises(ValueError):
            bulk_rename.exact_name(step, step["restore_expected"])
    def test_text_separator_and_batches(self):
        steps = [bulk_rename.make_step(1581429698984939692+i, "ENTRY", STYLE, True) for i in range(7)]
        self.assertEqual(steps[0]["arguments"]["name"], "◇-𝑬𝑵𝑻𝑹𝒀")
        page = bulk_rename.page(steps, 0, 2, {"safety": {"max_action_count": 3}, "rate_limits":{"action":{"limit":2}}})
        self.assertEqual(len(page), 2)
        self.assertEqual(len(page[0]["rename_state"]["remaining"]), 5)
        self.assertIn("لا حذف", bulk_rename.preview(page))
        self.assertTrue(all(s["confirmation_required"] for s in page))
    def test_category_preview_does_not_transliterate(self):
        self.assertEqual(category_preview.styled("عهد الأصدقاء", STYLE), "◇ عهد الأصدقاء")


class BulkRenameTargetTests(unittest.IsolatedAsyncioTestCase):
    def channel(self, cls, identifier, guild, name="ENTRY"):
        target = MagicMock(spec=cls)
        target.id, target.guild, target.name = identifier, guild, name
        return target

    async def test_unknown_type_recovers_only_live_known_categories(self):
        guild = SimpleNamespace(id=123)
        old = self.channel(discord.CategoryChannel, 1, guild, "OLD")
        fresh = self.channel(discord.CategoryChannel, 1, guild, "FRESH")
        text = self.channel(discord.TextChannel, 2, guild)
        stale = self.channel(discord.CategoryChannel, 3, guild)
        guild.channels = [old, text, stale, old, object()]
        guild.fetch_channels = AsyncMock(side_effect=discord.InvalidData("Unknown channel type 20 for channel ID 99."))
        guild.fetch_channel = AsyncMock(side_effect=[fresh, discord.InvalidData("Unknown channel type 20")])
        targets, skipped, partial = await bulk_rename.fetch_targets(guild, "categories")
        self.assertEqual(targets, [fresh])
        self.assertEqual(skipped, 1)
        self.assertTrue(partial)
        self.assertEqual([c.args[0] for c in guild.fetch_channel.await_args_list], [1, 3])

    async def test_successful_live_list_filters_scope_without_individual_requests(self):
        guild = SimpleNamespace(id=123)
        category = self.channel(discord.CategoryChannel, 1, guild)
        text = self.channel(discord.TextChannel, 2, guild)
        guild.fetch_channels = AsyncMock(return_value=[category, text])
        guild.fetch_channel = AsyncMock()
        targets, skipped, partial = await bulk_rename.fetch_targets(guild, "categories")
        self.assertEqual(targets, [category])
        self.assertEqual(skipped, 0)
        self.assertFalse(partial)
        guild.fetch_channel.assert_not_awaited()

    async def test_unrelated_list_failure_is_not_bypassed(self):
        guild = SimpleNamespace(channels=[], fetch_channels=AsyncMock(side_effect=discord.InvalidData("bad payload")),
                                fetch_channel=AsyncMock())
        with self.assertRaises(discord.InvalidData):
            await bulk_rename.fetch_targets(guild, "all")
        guild.fetch_channel.assert_not_awaited()

    async def test_cross_guild_target_is_never_used(self):
        guild = SimpleNamespace(id=123)
        cached = self.channel(discord.CategoryChannel, 1, guild)
        foreign = self.channel(discord.CategoryChannel, 1, SimpleNamespace(id=456))
        guild.channels = [cached]
        guild.fetch_channels = AsyncMock(side_effect=discord.InvalidData("Unknown channel type 20"))
        guild.fetch_channel = AsyncMock(return_value=foreign)
        self.assertEqual(await bulk_rename.fetch_targets(guild, "categories"), ([], 1, True))

    def test_partial_warning_present_in_approval(self):
        steps = [bulk_rename.make_step(1581429698984939692, "ENTRY", STYLE)]
        page = bulk_rename.page(steps, 0, 0, {}, partial_snapshot=True)
        self.assertTrue(page[0]["rename_state"]["partial_snapshot"])
        self.assertIn(bulk_rename.PARTIAL_NOTICE, bulk_rename.preview(page))
