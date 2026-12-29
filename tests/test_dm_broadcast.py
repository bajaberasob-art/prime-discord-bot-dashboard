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
from cogs.dm_broadcast import DMBroadcast, BroadcastSubscription, RelayConfirmView


class DMBroadcastTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(database, "DB_NAME", str(Path(directory) / "broadcast.sqlite")))
        await store.ensure_schema()

    async def seed_legacy_preference(self, guild_id, member_id, subscribed):
        async with database.connect() as db:
            await db.execute(
                "INSERT INTO dm_broadcast_subscribers (guild_id, member_id, subscribed) VALUES (?, ?, ?)",
                (guild_id, member_id, subscribed),
            )
            await db.commit()

    async def test_campaign_targets_roster_including_former_opt_out_and_deduplicates(self):
        await self.seed_legacy_preference(10, 300, False)
        first = await store.enqueue(10, "request", 900, "Announcement", "Hello", recipient_ids=[100, 300])
        self.assertEqual(first, await store.enqueue(10, "request", 900, "Announcement", "Hello", recipient_ids=[100, 300]))
        delivery = await store.claim_delivery()
        self.assertEqual((delivery["id"], delivery["member_id"]), (first, 100))
        self.assertFalse(delivery["requires_subscription"])
        await store.finish_delivery(first, 100, "sent")
        old_opt_out = await store.claim_delivery()
        self.assertEqual(old_opt_out["member_id"], 300)
        await store.finish_delivery(first, 300, "sent")
        self.assertIsNone(await store.claim_delivery())
        snapshot = await store.dashboard(10)
        self.assertNotIn("subscribers", snapshot)
        self.assertEqual(snapshot["campaigns"][0]["sent"], 2)

    async def test_source_is_scoped_and_departed_member_is_skipped(self):
        await store.set_source(10, 800)
        await self.seed_legacy_preference(10, 300, False)
        roster = [100, 200, 300]
        self.assertIsNone(await store.enqueue(10, "channel:1", 900, "Title", "Message",
                                              channel_id=801, recipient_ids=roster))
        await store.register_relay_request(10, 800, 1, 900)
        self.assertIsNone(await store.enqueue(10, "channel:1", 900, "Title", "Message",
                                              channel_id=800, recipient_ids=roster))
        self.assertTrue(await store.resolve_relay_request(10, 800, 1, 900, "approved"))
        campaign = await store.enqueue(10, "channel:1", 900, "Title", "Message",
                                       channel_id=800, recipient_ids=roster)
        await store.member_left(10, 100)
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], 200)
        self.assertFalse(delivery["requires_subscription"])
        await store.recover_interrupted()
        remaining = await store.claim_delivery()
        self.assertEqual(remaining["member_id"], 300)
        await store.finish_delivery(campaign, 300, "sent")
        self.assertIsNone(await store.claim_delivery())
        report = (await store.dashboard(10))["campaigns"][0]
        self.assertEqual((report["id"], report["skipped"], report["uncertain"]), (campaign, 1, 1))

    async def test_legacy_source_migrates_to_confirmed_member_roster(self):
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
        self.assertTrue(await store.source_targets_all(10, 800))
        await store.register_relay_request(10, 800, 2, 900)
        self.assertTrue(await store.resolve_relay_request(10, 800, 2, 900, "approved"))
        await store.enqueue(10, "channel:2", 900, "Title", "Message", channel_id=800, recipient_ids=[300])
        delivery = await store.claim_delivery()
        self.assertEqual(delivery["member_id"], 300)
        self.assertFalse(delivery["requires_subscription"])

    async def test_cancel_is_guild_scoped_and_leaves_inflight_delivery_alone(self):
        campaign = await store.enqueue(10, "request", 900, "Title", "Message", recipient_ids=[100, 200])
        first = await store.claim_delivery()
        self.assertEqual(await store.cancel_pending(11, campaign), 0)
        self.assertEqual(await store.cancel_pending(10, campaign), 1)
        await store.finish_delivery(campaign, first["member_id"], "blocked")
        report = (await store.dashboard(10))["campaigns"][0]
        self.assertEqual((report["cancelled"], report["blocked"]), (1, 1))

    async def test_source_listener_requires_author_confirmation_and_formats_the_dm(self):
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
                                  clean_content="Public update", attachments=[], reply=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock())))
        await cog.on_message(message)
        self.assertIsNone(await store.claim_delivery())
        poster.guild_permissions = discord.Permissions(administrator=True)
        await cog.on_message(message)
        await cog.on_message(message)
        self.assertEqual(message.reply.await_count, 1)
        self.assertIsNone(await store.claim_delivery())
        view = message.reply.await_args.kwargs["view"]
        self.assertIsInstance(view, RelayConfirmView)
        wrong = SimpleNamespace(guild_id=guild_id, channel_id=channel.id, guild=guild,
                                user=SimpleNamespace(id=123, guild_permissions=discord.Permissions(administrator=True)),
                                response=SimpleNamespace(send_message=AsyncMock()))
        await view.decide(wrong, True)
        self.assertEqual(wrong.response.send_message.await_count, 1)
        self.assertIsNone(await store.claim_delivery())
        interaction = SimpleNamespace(guild_id=guild_id, channel_id=channel.id, guild=guild, user=poster,
                                      response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()), edit_original_response=AsyncMock())
        await view.decide(interaction, True)
        await view.decide(interaction, True)
        self.assertEqual(interaction.followup.send.await_count, 1)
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

    async def test_both_legacy_buttons_are_retired_and_removed_on_click(self):
        guild_id, member_id = 111111111111111111, 222222222222222222
        await self.seed_legacy_preference(guild_id, member_id, False)
        for action in ("join", "leave"):
            interaction = SimpleNamespace(
                guild_id=None, user=SimpleNamespace(id=member_id, bot=False),
                response=SimpleNamespace(edit_message=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await BroadcastSubscription(guild_id, action).callback(interaction)
            interaction.response.edit_message.assert_awaited_once_with(view=None)
            interaction.followup.send.assert_awaited_once()
        campaign = await store.enqueue(guild_id, "new", 900, "Title", "Body", recipient_ids=[member_id])
        self.assertEqual((await store.campaign_counts(guild_id, campaign))["total"], 1)

    async def test_dashboard_checks_live_administrator_and_queues_without_sending(self):
        import web_server

        user_id, guild_id = 111111111111111111, 222222222222222222
        guild = SimpleNamespace(id=guild_id, owner_id=333333333333333333, chunked=True, members=[])
        actor = SimpleNamespace(id=user_id, bot=False, guild_permissions=discord.Permissions.none())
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
            guild.members = [actor, SimpleNamespace(id=999, bot=True)]
            response = await dashboard.api_send(request)
            self.assertEqual(response.status, 202)
            campaign = (await store.dashboard(guild_id))["campaigns"][0]
            self.assertEqual((campaign["pending"], campaign["sent"]), (1, 0))

    async def test_dashboard_test_delivery_is_self_only_even_with_legacy_opt_out(self):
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
        await self.seed_legacy_preference(guild_id, user_id, False)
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

    async def test_previously_skipped_campaigns_remain_skipped(self):
        campaign = await store.enqueue(10, "old", 900, "Title", "Body", recipient_ids=[100])
        await store.member_left(10, 100)
        await self.seed_legacy_preference(10, 100, False)
        await store.ensure_schema()
        self.assertIsNone(await store.claim_delivery())
        self.assertEqual((await store.dashboard(10))["campaigns"][0]["skipped"], 1)
        fresh = await store.enqueue(10, "new", 900, "Title", "Body", recipient_ids=[100])
        self.assertNotEqual(campaign, fresh)
        self.assertEqual((await store.claim_delivery())["member_id"], 100)

    async def test_rejected_and_expired_relay_never_queue(self):
        guild = SimpleNamespace(id=10, owner_id=900)
        author = SimpleNamespace(id=900, bot=False, guild_permissions=discord.Permissions(administrator=True))
        channel = SimpleNamespace(id=800)
        await store.set_source(10, 800)
        for message_id, reject in ((1, True), (2, False)):
            message = SimpleNamespace(guild=guild, author=author, channel=channel, id=message_id,
                                      clean_content="Announcement", attachments=[])
            await store.register_relay_request(10, 800, message_id, author.id)
            view = RelayConfirmView(message)
            interaction = SimpleNamespace(guild_id=10, channel_id=800, guild=guild, user=author,
                                          response=SimpleNamespace(defer=AsyncMock()),
                                          followup=SimpleNamespace(send=AsyncMock()), edit_original_response=AsyncMock())
            if reject:
                await view.decide(interaction, False)
            else:
                await view.on_timeout()
            await view.decide(interaction, True)
            self.assertIsNone(await store.enqueue(10, f"channel:{message_id}", 900, "Title", "Text",
                                                  channel_id=800, recipient_ids=[100]))
            view.stop()
        self.assertIsNone(await store.claim_delivery())
        self.assertEqual((await store.dashboard(10))["campaigns"], [])
