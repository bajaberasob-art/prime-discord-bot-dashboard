import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web
import discord

import database
import dm_broadcast as store
import dm_broadcast_dashboard as dashboard
from cogs.dm_broadcast import DMBroadcast, BroadcastSubscription, subscription_view


class DMBroadcastTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(database, "DB_NAME", str(Path(directory) / "broadcast.sqlite")))
        await store.ensure_schema()

    async def test_campaign_targets_only_selected_subscribers_and_deduplicates(self):
        await store.set_subscription(10, 100, True)
        await store.set_subscription(10, 200, True)
        await store.set_subscription(11, 300, True)
        first = await store.enqueue(10, "request", 900, "Announcement", "Hello", recipient_ids=[100, 300])
        self.assertEqual(first, await store.enqueue(10, "request", 900, "Announcement", "Hello"))

        delivery = await store.claim_delivery()
        self.assertEqual((delivery["id"], delivery["member_id"]), (first, 100))
        await store.finish_delivery(first, 100, "sent")
        self.assertIsNone(await store.claim_delivery())
        snapshot = await store.dashboard(10)
        self.assertEqual(snapshot["subscribers"], 2)
        self.assertEqual(snapshot["campaigns"][0]["sent"], 1)

    async def test_source_is_scoped_and_unsubscribe_discards_already_queued_messages(self):
        await store.set_source(10, 800)
        await store.set_subscription(10, 300, False)
        roster = [100, 200, 300]
        self.assertIsNone(await store.enqueue(10, "channel:1", 900, "Title", "Message",
                                              channel_id=801, recipient_ids=roster))
        campaign = await store.enqueue(10, "channel:1", 900, "Title", "Message",
                                       channel_id=800, recipient_ids=roster)
        await store.set_subscription(10, 100, False)
        await store.set_subscription(10, 100, True)
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], 200)
        self.assertFalse(delivery["requires_subscription"])
        await store.recover_interrupted()
        self.assertIsNone(await store.claim_delivery())
        report = (await store.dashboard(10))["campaigns"][0]
        self.assertEqual((report["id"], report["skipped"], report["uncertain"]), (campaign, 1, 1))

    async def test_old_channel_settings_keep_their_audience_until_admin_saves_again(self):
        async with database.connect() as db:
            await db.execute("ALTER TABLE dm_broadcast_sources DROP COLUMN all_members")
            await db.execute("ALTER TABLE dm_broadcast_subscribers DROP COLUMN subscribed")
            await db.execute("ALTER TABLE dm_broadcast_campaigns DROP COLUMN requires_subscription")
            await db.execute(
                "INSERT INTO dm_broadcast_sources (guild_id, channel_id, recipient_ids) VALUES (10, 800, '[100]')"
            )
            await db.executemany("INSERT INTO dm_broadcast_subscribers VALUES (10, ?)", [(100,), (200,)])
            await db.commit()
        await store.ensure_schema()
        self.assertFalse(await store.source_targets_all(10, 800))
        await store.enqueue(10, "legacy", 900, "Title", "Message", channel_id=800)
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], 100)
        self.assertTrue(delivery["requires_subscription"])
        self.assertIsNone(await store.claim_delivery())

        await store.set_source(10, 800)
        self.assertTrue(await store.source_targets_all(10, 800))
        await store.enqueue(10, "updated", 900, "Title", "Message", channel_id=800, recipient_ids=[300])
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], 300)
        self.assertFalse(delivery["requires_subscription"])

    async def test_cancel_is_guild_scoped_and_leaves_inflight_delivery_alone(self):
        for member_id in (100, 200):
            await store.set_subscription(10, member_id, True)
        campaign = await store.enqueue(10, "request", 900, "Title", "Message")
        first = await store.claim_delivery()
        self.assertEqual(await store.cancel_pending(11, campaign), 0)
        self.assertEqual(await store.cancel_pending(10, campaign), 1)
        await store.finish_delivery(campaign, first["member_id"], "blocked")
        report = (await store.dashboard(10))["campaigns"][0]
        self.assertEqual((report["cancelled"], report["blocked"]), (1, 1))

    async def test_source_listener_enqueues_only_an_admin_post_and_formats_the_dm(self):
        guild_id, recipient_id = 111111111111111111, 222222222222222222
        channel = Mock(spec=discord.TextChannel, id=333333333333333333)
        member = SimpleNamespace(id=recipient_id, bot=False, send=AsyncMock())
        async def fetch_members(*, limit):
            self.assertIsNone(limit)
            yield member
            yield SimpleNamespace(id=777777777777777777, bot=True)

        guild = SimpleNamespace(id=guild_id, name="Server", icon=None, owner_id=444444444444444444,
                                get_member=lambda _: member, chunked=False, fetch_members=fetch_members)
        bot = SimpleNamespace(get_guild=lambda _: guild)
        cog = DMBroadcast(bot)
        await store.set_source(guild_id, channel.id)
        poster = SimpleNamespace(id=555555555555555555, bot=False, guild_permissions=discord.Permissions.none())
        message = SimpleNamespace(guild=guild, channel=channel, author=poster, id=666666666666666666,
                                  webhook_id=None, type=discord.MessageType.default,
                                  clean_content="Public update", attachments=[])
        await cog.on_message(message)
        self.assertIsNone(await store.claim_delivery())
        poster.guild_permissions = discord.Permissions(administrator=True)
        await cog.on_message(message)
        await cog.on_message(message)
        delivery = await store.claim_delivery()
        self.assertEqual(await cog.deliver(delivery), "sent")
        payload = member.send.await_args.kwargs
        self.assertEqual(payload["embed"].description, "Public update")
        self.assertEqual(payload["embed"].footer.text, "AIGES | إعلان رسمي من إدارة السيرفر")
        self.assertEqual(payload["allowed_mentions"].to_dict(), {"parse": []})
        self.assertEqual(payload["nonce"], f"aigdm:{delivery['delivery_id']:x}")
        self.assertNotIn("view", payload)
        self.assertIsNone(await store.claim_delivery())
        member.send.side_effect = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "closed")
        self.assertEqual(await cog.deliver(delivery), "blocked")

    async def test_subscription_buttons_accept_member_consent_and_work_in_dms_to_leave(self):
        guild_id, member_id = 111111111111111111, 222222222222222222
        interaction = SimpleNamespace(
            guild_id=guild_id, user=SimpleNamespace(id=member_id, bot=False),
            response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        panel = subscription_view(guild_id, invitation=True)
        self.assertEqual([item.action for item in panel.children], ["join", "leave"])
        panel.stop()
        await BroadcastSubscription(guild_id, "join").callback(interaction)
        self.assertTrue(await store.can_receive(guild_id, member_id, requires_subscription=True))
        interaction.guild_id = None
        await BroadcastSubscription(guild_id, "leave").callback(interaction)
        self.assertFalse(await store.can_receive(guild_id, member_id, requires_subscription=True))
        self.assertFalse(await store.can_receive(guild_id, member_id, requires_subscription=False))

    async def test_dashboard_checks_live_administrator_and_queues_without_sending(self):
        import web_server

        user_id, guild_id = 111111111111111111, 222222222222222222
        guild = SimpleNamespace(id=guild_id, owner_id=333333333333333333)
        actor = SimpleNamespace(id=user_id, guild_permissions=discord.Permissions.none())
        request = object()
        session = {"id": str(user_id)}
        payload = {"request_id": "72345678-1234-4234-9234-123456789abc", "title": "Title", "body": "Text"}
        with (patch.object(web_server, "authorize", AsyncMock(return_value=(session, guild))) as auth,
              patch.object(web_server, "resolve_dashboard_member", AsyncMock(return_value=actor)),
              patch.object(web_server, "bot_ref", SimpleNamespace(get_cog=lambda _: object())),
              patch.object(web_server, "read_json_body", AsyncMock(return_value=payload))):
            with self.assertRaises(web.HTTPForbidden):
                await dashboard.api_send(request)
            auth.assert_awaited_with(request, write=True, management_tier="admin")
            actor.guild_permissions.administrator = True
            empty = await dashboard.api_send(request)
            self.assertEqual(empty.status, 400)
            self.assertEqual((await store.dashboard(guild_id))["campaigns"], [])
            await store.set_subscription(guild_id, user_id, True)
            response = await dashboard.api_send(request)
            self.assertEqual(response.status, 202)
            campaign = (await store.dashboard(guild_id))["campaigns"][0]
            self.assertEqual((campaign["pending"], campaign["sent"]), (1, 0))

    async def test_dashboard_test_delivery_is_self_only_and_preserves_preferences(self):
        import json
        import web_server

        user_id, guild_id = 111111111111111111, 222222222222222222
        other = 333333333333333333
        member = SimpleNamespace(id=user_id, bot=False, send=AsyncMock(),
                                 guild_permissions=discord.Permissions(administrator=True))
        guild = SimpleNamespace(id=guild_id, owner_id=other, name="PRIME", icon=None,
                                get_member=lambda _: member)
        payload = {"request_id": "72345678-1234-4234-9234-123456789abc", "title": "Announcement",
                   "body": "**Bold**", "test_only": True,
                   "appearance": {"color": "blue", "image_url": "https://example.com/banner.png"}}
        await store.set_subscription(guild_id, other, True)
        with (patch.object(web_server, "authorize", AsyncMock(return_value=({"id": str(user_id)}, guild))),
              patch.object(web_server, "resolve_dashboard_member", AsyncMock(return_value=member)),
              patch.object(web_server, "bot_ref", SimpleNamespace(get_cog=lambda _: object())),
              patch.object(web_server, "read_json_body", AsyncMock(return_value=payload))):
            payload["recipient_ids"] = [str(other)]
            self.assertEqual((await dashboard.api_send(object())).status, 400)
            payload.pop("recipient_ids")
            response = await dashboard.api_send(object())
        self.assertEqual(response.status, 202)
        self.assertEqual(json.loads(response.text)["total"], 1)
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], user_id)
        self.assertFalse(delivery["requires_subscription"])
        self.assertIsNone(await store.claim_delivery())
        cog = DMBroadcast(SimpleNamespace(get_guild=lambda _: guild))
        self.assertEqual(await cog.deliver(delivery), "sent")
        embed = member.send.await_args.kwargs["embed"]
        self.assertEqual(embed.color.value, store.ANNOUNCEMENT_COLORS["blue"])
        self.assertEqual(embed.image.url, "https://example.com/banner.png")
        self.assertEqual(embed.footer.text, "AIGES | إعلان تجريبي")
        self.assertFalse(await store.can_receive(guild_id, user_id, requires_subscription=True))

    async def test_test_delivery_does_not_override_existing_opt_out(self):
        await store.set_subscription(10, 100, False)
        with self.assertRaises(ValueError):
            await store.enqueue(10, "test", 100, "Title", "Body", dashboard_test=True, require_delivery=True)
        self.assertEqual((await store.dashboard(10))["campaigns"], [])
        self.assertFalse(await store.can_receive(10, 100, requires_subscription=False))
