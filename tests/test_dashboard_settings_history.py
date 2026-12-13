"""Database-level checks for the revisioned dashboard settings history."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class DashboardSettingsHistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_history_is_guild_scoped_and_conflicts_do_not_write(self):
        guild = 987654321987654321
        other = guild + 1
        with tempfile.TemporaryDirectory() as tmp, patch.object(database, "DB_NAME", str(Path(tmp) / "test.db")):
            database.invalidate_guild_settings(guild)
            database.invalidate_guild_settings(other)
            try:
                async with database.connect() as db:
                    await db.execute("CREATE TABLE guild_settings (guild_id INTEGER PRIMARY KEY, prefix TEXT, revision INTEGER, updated_at TEXT)")
                    await db.commit()
                result = await database.update_guild_settings(guild, expected_revision=0, audit_actor=123, prefix="?")
                self.assertEqual(result["revision"], 1)
                rows = await database.list_dashboard_settings_history(guild)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["actor_id"], "123")
                self.assertEqual(rows[0]["before"], {"prefix": "!"})
                self.assertEqual(rows[0]["after"], {"prefix": "?"})
                self.assertEqual(await database.list_dashboard_settings_history(other), [])
                with self.assertRaises(database.SettingsConflict):
                    await database.update_guild_settings(guild, expected_revision=0, audit_actor=456, prefix=".")
                self.assertEqual(await database.list_dashboard_settings_history(guild), rows)
                reverted = await database.update_guild_settings(guild, expected_revision=1, audit_actor=456, **rows[0]["before"])
                self.assertEqual(reverted["settings"]["prefix"], "!")
                latest = await database.list_dashboard_settings_history(guild)
                self.assertEqual(len(latest), 2)
                self.assertEqual(latest[0]["revision"], 2)
                self.assertEqual(latest[0]["after"], {"prefix": "!"})
            finally:
                database.invalidate_guild_settings(guild)
                database.invalidate_guild_settings(other)
