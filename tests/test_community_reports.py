from __future__ import annotations

import os
import unittest

import database
from cogs.community_reports import (
    create_report,
    ensure_community_reports_schema,
    get_report,
    resolve_report,
)


class CommunityReportsStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.original_db_name = database.DB_NAME
        self.db_path = "/tmp/test_prime_community_reports.db"
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)
        database.DB_NAME = self.db_path
        await database.init_db()
        await ensure_community_reports_schema()

    async def asyncTearDown(self) -> None:
        database.DB_NAME = self.original_db_name
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    async def test_report_is_private_persisted_and_guild_scoped(self) -> None:
        report = await create_report(700, 10, 20, "رسائل مسيئة ومتكررة", "https://example.com/evidence")
        self.assertEqual(report["status"], "open")
        self.assertEqual(report["target_id"], 20)
        self.assertIsNone(await get_report(701, report["id"]))

    async def test_report_validation_and_daily_open_limit(self) -> None:
        with self.assertRaises(ValueError):
            await create_report(700, 10, 10, "بلاغ عن نفسي")
        with self.assertRaises(ValueError):
            await create_report(700, 10, 20, "سبب واضح", "javascript:alert(1)")
        for target in (20, 21, 22):
            await create_report(700, 10, target, "بلاغ موثق ومفصل")
        with self.assertRaises(ValueError):
            await create_report(700, 10, 23, "بلاغ رابع في اليوم")

    async def test_report_can_only_be_resolved_once(self) -> None:
        report = await create_report(700, 10, 20, "بلاغ يحتاج مراجعة")
        self.assertTrue(await resolve_report(700, report["id"], 99, "resolved"))
        self.assertFalse(await resolve_report(700, report["id"], 100, "dismissed"))
        saved = await get_report(700, report["id"])
        self.assertEqual(saved["status"], "resolved")
        self.assertEqual(saved["reviewed_by"], 99)


if __name__ == "__main__":
    unittest.main()
