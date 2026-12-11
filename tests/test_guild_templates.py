from __future__ import annotations

import os
import unittest

import database
import guild_templates


class GuildTemplateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_db_name = database.DB_NAME
        database.invalidate_guild_settings(700)
        self.db_path = "/tmp/test_prime_guild_templates.db"
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)
        database.DB_NAME = self.db_path
        await database.init_db()
        await guild_templates.ensure_schema()

    async def asyncTearDown(self):
        database.DB_NAME = self.original_db_name
        database.invalidate_guild_settings(700)
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    async def test_template_contains_only_portable_settings(self):
        template = await guild_templates.create_template(
            700, 900, "قالب ترحيب", "إعدادات عامة قابلة للنقل", True,
        )
        self.assertIn("prefix", template["settings"])
        self.assertNotIn("welcome_channel_id", template["settings"])
        self.assertNotIn("log_channel_id", template["settings"])
        self.assertTrue(template["shared"])

    async def test_portable_text_replaces_source_server_mentions(self):
        portable = guild_templates.portable_settings({
            "welcome_message": "أهلاً <@123456789012345> في <#123456789012346> رتبة <@&123456789012347>",
        })
        self.assertEqual(
            portable["welcome_message"],
            "أهلاً [عضو] في [قناة] رتبة [رتبة]",
        )

    async def test_private_templates_are_owner_only_and_shared_are_visible(self):
        private = await guild_templates.create_template(700, 900, "قالب خاص")
        shared = await guild_templates.create_template(700, 900, "قالب مشترك", shared=True)
        owner_ids = {item["id"] for item in await guild_templates.list_templates(900)}
        other_ids = {item["id"] for item in await guild_templates.list_templates(901)}
        self.assertIn(private["id"], owner_ids)
        self.assertIn(shared["id"], owner_ids)
        self.assertNotIn(private["id"], other_ids)
        self.assertIn(shared["id"], other_ids)

    async def test_only_creator_can_delete_even_shared_templates(self):
        template = await guild_templates.create_template(700, 900, "قالب مشترك", shared=True)
        self.assertFalse(await guild_templates.delete_template(template["id"], 901))
        self.assertTrue(await guild_templates.delete_template(template["id"], 900))


if __name__ == "__main__":
    unittest.main()
