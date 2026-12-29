import unittest
from prime_ai import bulk_rename, category_preview

STYLE = ("BOLD ITALIC", "◇ ")

class BulkRenameTests(unittest.TestCase):
    def test_scope_and_sample(self):
        self.assertEqual(bulk_rename.parse("اعيد تسمية كل القنوات بهذا الخط ◇ 𝑬𝑵𝑻𝑹𝒀"), ("channels", STYLE))
        self.assertEqual(bulk_rename.parse("غير كل الكاتيقوريات لهذا الخط"), ("categories", None))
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
