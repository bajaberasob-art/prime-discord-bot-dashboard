import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from tempfile import TemporaryDirectory

import discord

import database
import web_server
from cogs.analytics import Analytics, EVENT_OPTIONS, default_event_types
from log_hub import DESTINATIONS, SECTIONS, LogHub


def missing():
    return discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), {"code": 10003, "message": "gone"})


class LogHubTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        for cache in (database.LOG_ROUTING_CACHE, database.LOG_CATEGORY_SETTINGS_CACHE):
            cache.pop(745202123456789012, None)
            self.addCleanup(cache.pop, 745202123456789012, None)
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(database, "DB_NAME", folder + "/test.db"))
        await database.init_db()
        self.guild = guild = SimpleNamespace(
            id=745202123456789012, name="Test", default_role=object(), me=SimpleNamespace(id=42),
            get_member=lambda _: None, fetch_channel=AsyncMock(side_effect=missing()),
        )
        self.threads = {}
        guild.get_thread = self.threads.get
        self.parent = parent = Mock(spec=discord.TextChannel)
        parent.guild, parent.id = guild, 745202123456789000
        parent.is_news.return_value = False
        guild.get_channel = lambda key: parent if key == parent.id else None
        parent.permissions_for.side_effect = lambda target: (
            discord.Permissions.none() if target is guild.default_role else discord.Permissions.all()
        )
        self.index = SimpleNamespace(id=12345, author=guild.me, pinned=False,
                                     pin=AsyncMock(), edit=AsyncMock())
        self.index.pin.side_effect = lambda **kwargs: setattr(self.index, "pinned", True)
        parent.send.return_value = self.index
        parent.fetch_message.return_value = self.index
        parent.create_thread.side_effect = self.create
        self.cog = Analytics(SimpleNamespace())
        self.settings = {key: {"enabled": True, "events": default_event_types(key)} for key in EVENT_OPTIONS}

    async def create(self, *, name, type, reason):
        thread = Mock(spec=discord.Thread)
        thread.id = 1000 + self.parent.create_thread.await_count
        thread.parent_id, thread.owner_id = self.parent.id, self.guild.me.id
        thread.type, thread.name = type, name
        thread.archived = thread.locked = False
        thread.edit.return_value = thread
        self.threads[thread.id] = thread
        return thread

    async def configure(self):
        return await self.cog.configure_hub(self.guild, self.parent, self.settings)

    async def test_repeat_concurrent_save_and_restart(self):
        await asyncio.gather(self.configure(), self.configure())
        self.assertEqual(self.parent.create_thread.await_count, len(SECTIONS))
        self.parent.send.assert_awaited_once()
        links = self.parent.send.await_args.kwargs["embed"].description
        for tid in self.threads:
            self.assertIn(f"/{self.guild.id}/{tid})", links)
        self.index.pin.assert_awaited_once()
        self.index.edit.assert_awaited_once()
        database.LOG_ROUTING_CACHE.clear()
        database.LOG_CATEGORY_SETTINGS_CACHE.clear()
        self.cog = Analytics(SimpleNamespace())
        self.assertEqual(set(EVENT_OPTIONS), set(DESTINATIONS))
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        thread = self.threads[ids["messages"]]
        thread.archived = True
        await self.cog.send_test(self.guild, "log_messages")
        thread.edit.assert_awaited_once()
        thread.send.assert_awaited_once()
        self.assertFalse(thread.send.await_args.kwargs["allowed_mentions"].everyone)
        self.assertIn("فهرس السجلات", thread.send.await_args.kwargs["embed"].description)
        self.parent.send.assert_awaited_once()

    async def test_interrupted_setup_resumes_and_replaces_only_missing_thread(self):
        async def interrupted(**kwargs):
            if len(self.threads) == 3:
                raise TimeoutError()
            return await self.create(**kwargs)
        self.parent.create_thread.side_effect = interrupted
        await database.set_logging_channels(self.guild.id, {"log_member": 12})
        with self.assertRaises(TimeoutError):
            await self.configure()
        self.assertEqual((await database.get_logging_channels(self.guild.id))["log_member"], 12)
        self.parent.create_thread.side_effect = self.create
        self.cog.hub = LogHub()
        await self.configure()
        self.assertEqual(len(self.threads), len(SECTIONS))
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        removed = ids["safety"]
        del self.threads[removed]
        await self.cog.send_test(self.guild, "log_violations")
        self.assertNotEqual(ids["safety"], removed)
        self.assertEqual(len(self.threads), len(SECTIONS))
        self.index.edit.assert_awaited_once()
        self.threads[ids["safety"]].send.assert_awaited_once()

    async def test_public_or_locked_destination_never_falls_back_to_parent(self):
        await self.configure()
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        thread = self.threads[ids["messages"]]
        thread.locked = True
        with self.assertRaisesRegex(PermissionError, "مقفل"):
            await self.cog.send_test(self.guild, "log_message")
        thread.locked = False
        thread.parent_id += 1
        with self.assertRaisesRegex(PermissionError, "ملكية"):
            await self.cog.send_test(self.guild, "log_message")
        thread.parent_id = self.parent.id
        self.parent.permissions_for.side_effect = None
        self.parent.permissions_for.return_value = discord.Permissions.all()
        with self.assertRaises(PermissionError):
            await self.configure()
        self.assertFalse(await self.cog._log(self.guild, "log_message", "test", "secret"))
        self.parent.send.assert_awaited_once()
        self.assertTrue(all(not t.send.called for t in self.threads.values()))

    async def test_missing_pin_permission_blocks_creation(self):
        perms = discord.Permissions.all()
        perms.pin_messages = False
        self.parent.permissions_for.side_effect = lambda target: (
            discord.Permissions.none() if target is self.guild.default_role else perms
        )
        with self.assertRaisesRegex(PermissionError, "Pin Messages"):
            await self.configure()
        self.parent.create_thread.assert_not_called()

    async def test_streaming_integrations_and_bot_actions(self):
        await self.configure()
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        member = SimpleNamespace(guild=self.guild, mention="<@12>")
        before = SimpleNamespace(channel=self.parent, self_stream=False, mute=False, deaf=False)
        after = SimpleNamespace(channel=self.parent, self_stream=True, mute=False, deaf=False)
        await self.cog.on_voice_state_update(member, before, after)
        await self.cog.on_voice_state_update(member, after, before)
        self.assertEqual(self.threads[ids["voice"]].send.await_count, 2)
        await self.cog.on_guild_integrations_update(self.guild)
        entry = SimpleNamespace(guild=self.guild, action=discord.AuditLogAction.bot_add,
                                user=None, reason=None, id=98, target=member)
        await self.cog.on_audit_log_entry_create(entry)
        await self.cog.on_audit_log_entry_create(entry)
        self.assertEqual(self.threads[ids["integrations"]].send.await_count, 2)
        self.threads[ids["audit"]].send.assert_not_called()
        self.threads[ids["server"]].send.assert_not_called()

    async def test_uncached_deletion_avoids_duplicates_and_directory_events(self):
        await self.configure()
        self.cog.bot.get_guild = lambda _: self.guild
        self.guild.get_channel_or_thread = self.threads.get
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        thread = self.threads[ids["messages"]]
        raw = SimpleNamespace(guild_id=self.guild.id, message_id=17, channel_id=88, cached_message=object())
        await self.cog.on_raw_message_delete(raw)
        thread.send.assert_not_called()
        raw.cached_message = None
        await self.cog.on_raw_message_delete(raw)
        await self.cog.on_raw_message_delete(raw)
        raw.message_id += 1
        raw.channel_id = thread.id
        await self.cog.on_raw_message_delete(raw)
        thread.send.assert_awaited_once()
        self.assertIn("غير متاحين", thread.send.await_args.kwargs["embed"].description)

    async def test_ghost_card_no_content_by_default_and_no_duplicate(self):
        await self.configure()
        author = SimpleNamespace(id=999, bot=False, mention="<@999>")
        event = SimpleNamespace(guild=self.guild, channel=self.parent, author=author, id=75,
                                content="secret", attachments=[], created_at=discord.utils.utcnow()-timedelta(seconds=4))
        await self.cog.on_message_delete(event)
        await self.cog.on_message_delete(event)
        ids = await self.cog.hub.items(self.guild.id, self.parent.id)
        thread = self.threads[ids["messages"]]
        thread.send.assert_awaited_once()
        card = thread.send.await_args.kwargs["embed"]
        self.assertIn("👻", card.title)
        self.assertNotIn("secret", str(card.to_dict()))
        self.settings["log_message"]["events"].append("message_delete_content")
        await self.configure()
        event.id += 1
        await self.cog.on_message_delete(event)
        self.assertIn("secret", str(thread.send.await_args.kwargs["embed"].to_dict()))

    async def test_dashboard_single_destination_filters_and_thread_links(self):
        import json
        body = {"hub_channel_id": str(self.parent.id), "settings": self.settings}
        self.settings["log_member"]["enabled"] = False
        with (patch.object(web_server, "authorize", AsyncMock(return_value=({"id": "42"}, self.guild))),
              patch.object(web_server, "_analytics_cog", return_value=self.cog),
              patch.object(web_server, "resolve_dashboard_member", AsyncMock(return_value=self.guild.me)),
              patch.object(web_server, "read_json_body", AsyncMock(return_value=body))):
            response = await web_server.api_set_log_channels(None)
            self.assertEqual(response.status, 200, response.text)
            read = await web_server.api_get_log_channels(None)
            hub = json.loads(read.text)["hub"]
            self.assertEqual(hub["channel_id"], str(self.parent.id))
            self.assertEqual(hub["index_id"], str(self.index.id))
            self.assertEqual(len(hub["sections"]), len(SECTIONS))
            self.assertFalse(await self.cog._log(self.guild, "log_member", "test", "ignored"))
            self.assertTrue(all(not t.send.called for t in self.threads.values()))
