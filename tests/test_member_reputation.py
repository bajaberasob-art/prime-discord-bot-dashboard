from __future__ import annotations

import asyncio
import os
import unittest

import database
import member_reputation
import web_server


class MemberReputationStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_db_name = database.DB_NAME
        self.db_path = "/tmp/test_prime_member_reputation.db"
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)
        database.DB_NAME = self.db_path
        await member_reputation.ensure_schema()

    async def asyncTearDown(self):
        database.DB_NAME = self.original_db_name
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    async def test_adjustment_is_audited_and_idempotent(self):
        first = await member_reputation.adjust_reputation(
            700, 123456789012345, 987654321098765, 15,
            "مساعدة الأعضاء في تنظيم الفعالية", "rep-event-00001",
        )
        retry = await member_reputation.adjust_reputation(
            700, 123456789012345, 987654321098765, 15,
            "مساعدة الأعضاء في تنظيم الفعالية", "rep-event-00001",
        )
        self.assertFalse(first["duplicate"])
        self.assertTrue(retry["duplicate"])
        self.assertEqual(first["id"], retry["id"])
        result = await member_reputation.get_reputation(700, 123456789012345)
        self.assertEqual(result["score"], 15)
        self.assertEqual(len(result["history"]), 1)
        self.assertEqual(result["history"][0]["reason"], "مساعدة الأعضاء في تنظيم الفعالية")

    async def test_concurrent_retry_counts_once(self):
        calls = [
            member_reputation.adjust_reputation(
                700, 123456789012345, 987654321098765, 25,
                "مساعدة متزامنة", "rep-event-00009",
            )
            for _ in range(8)
        ]
        results = await asyncio.gather(*calls)
        self.assertEqual(sum(1 for item in results if not item["duplicate"]), 1)
        result = await member_reputation.get_reputation(700, 123456789012345)
        self.assertEqual(result["score"], 25)
        self.assertEqual(len(result["history"]), 1)

    async def test_fractional_delta_is_rejected(self):
        with self.assertRaises(member_reputation.ReputationError):
            await member_reputation.adjust_reputation(
                700, 123456789012345, 987654321098765, 1.5,
                "سبب واضح", "rep-event-00010",
            )

    async def test_same_idempotency_key_cannot_change_target_or_delta(self):
        await member_reputation.adjust_reputation(
            700, 123456789012345, 987654321098765, 10,
            "مساهمة موثقة", "rep-event-00002",
        )
        with self.assertRaises(member_reputation.ReputationError):
            await member_reputation.adjust_reputation(
                700, 123456789012346, 987654321098765, 10,
                "مساهمة موثقة", "rep-event-00002",
            )
        with self.assertRaises(member_reputation.ReputationError):
            await member_reputation.adjust_reputation(
                700, 123456789012345, 987654321098765, 10,
                "سبب مختلف", "rep-event-00002",
            )

    async def test_score_bounds_and_reason_validation(self):
        for i in range(member_reputation.MAX_SCORE // member_reputation.MAX_DELTA):
            await member_reputation.adjust_reputation(
                700, 123456789012345, 987654321098765, member_reputation.MAX_DELTA,
                "مساهمة أولى", f"rep-bound-{i:05d}",
            )
        self.assertEqual((await member_reputation.get_reputation(700, 123456789012345))["score"], member_reputation.MAX_SCORE)
        with self.assertRaises(member_reputation.ReputationError):
            await member_reputation.adjust_reputation(
                700, 123456789012345, 987654321098765, 1000,
                "مساهمة ثانية", "rep-event-00004",
            )
        with self.assertRaises(member_reputation.ReputationError):
            await member_reputation.adjust_reputation(
                700, 123456789012346, 987654321098765, 5,
                "لا", "rep-event-00005",
            )

    async def test_leaderboard_is_guild_scoped_and_ordered(self):
        await member_reputation.adjust_reputation(
            700, 123456789012345, 987654321098765, 20,
            "مساهمة كبيرة", "rep-event-00006",
        )
        await member_reputation.adjust_reputation(
            700, 123456789012346, 987654321098765, 5,
            "مساهمة صغيرة", "rep-event-00007",
        )
        await member_reputation.adjust_reputation(
            701, 123456789012347, 987654321098765, 99,
            "سيرفر آخر", "rep-event-00008",
        )
        rows = await member_reputation.get_leaderboard(700)
        self.assertEqual([row["user_id"] for row in rows], [123456789012345, 123456789012346])

    async def test_dashboard_assets_are_served(self):
        for name in ("admin-center.js", "member-reputation.js", "admin-center.css"):
            response = await web_server.static_asset(
                type("Request", (), {"match_info": {"name": name}})()
            )
            self.assertEqual(response.status, 200)
            self.assertTrue(response.text)


if __name__ == "__main__":
    unittest.main()
