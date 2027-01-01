import asyncio
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord

import database as db
from cogs.community import Community, PersistentDMRatingView, StreamlinedTicketControlsView


class TicketDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db, "DB_NAME", tmp.name + "/test.db"))
        await db.init_db()
        self.ticket = await db.create_ticket(1, 20, 30, "help", "Help", "test", "details", [])
        self.key = self.ticket["id"]
        self.guild = NS(id=1, name="PRIME", icon=None, me=NS(id=42))
        self.owner = NS(id=30, bot=False, send=AsyncMock())
        channel = self.channel = Mock(spec=discord.TextChannel)
        channel.id = 20
        channel.guild = self.guild
        channel.delete = AsyncMock()
        channel.send = AsyncMock()
        channel.permissions_for.return_value = NS(view_channel=True, read_message_history=True)
        self.guild.get_channel = Mock(return_value=channel)

        async def history(**kwargs):
            yield NS(author=NS(display_name="test"), content="ticket body")
        channel.history = history
        self.cog = Community.__new__(Community)
        self.cog.bot = NS(get_user=Mock(return_value=self.owner), get_guild=Mock(return_value=self.guild),
                          get_channel=Mock(return_value=channel), get_cog=Mock(return_value=None),
                          guilds=[self.guild], user=self.guild.me)
        self.cog._ticket_action_allowed = AsyncMock(return_value=True)
        self.itx = NS(guild=self.guild, channel=channel, user=NS(id=40),
                      response=AsyncMock(), followup=AsyncMock())

    async def close(self):
        await self.cog.close_ticket_from_interaction(self.itx, "solved", archived_ok=True)

    async def test_owner_close_setting_applies_to_button_and_final_deletion(self):
        self.cog._ticket_action_allowed = Community._ticket_action_allowed.__get__(self.cog)
        self.itx.user = self.owner
        self.itx.client = NS(get_cog=lambda _: self.cog)
        self.owner.roles = []
        self.owner.guild_permissions = discord.Permissions.none()
        self.itx.response.is_done = Mock(return_value=False)
        button = next(item for item in StreamlinedTicketControlsView().children if item.custom_id == "tkt_ctrl_close")
        await button.callback(self.itx)
        self.assertNotIn("view", self.itx.response.send_message.await_args.kwargs)
        await db.save_ticket_settings(1, allow_user_close=True)
        await db.save_ticket_permissions(1, {"close": ["999"]})
        self.assertTrue(await self.cog._ticket_action_allowed(self.owner, self.ticket, "close"))
        self.assertFalse(await self.cog._ticket_action_allowed(self.owner, self.ticket, "claim"))
        outsider = NS(id=31, roles=[], guild_permissions=discord.Permissions.none())
        self.assertFalse(await self.cog._ticket_action_allowed(outsider, self.ticket, "close"))
        admin = NS(id=99, roles=[], guild_permissions=discord.Permissions(administrator=True))
        self.assertTrue(await self.cog._ticket_action_allowed(admin, self.ticket, "close"))
        await button.callback(self.itx)
        self.assertIn("view", self.itx.response.send_message.await_args.kwargs)
        await self.close()
        self.channel.delete.assert_awaited_once()
        self.assertEqual((await db.get_ticket(1, self.key))["closed_by"], 30)

    async def test_missing_ticket_does_not_delete_unverified_channel(self):
        async with db.connect() as con:
            await con.execute("DELETE FROM tickets WHERE id=?", (self.key,))
            await con.commit()
        await self.close()
        self.assertIn("سجل التذكرة غير موجود", self.itx.response.send_message.await_args.args[0])
        self.channel.delete.assert_not_awaited()

    async def test_durable_archive_failure_leaves_channel_for_retry(self):
        self.cog.bot.persist_guild_restore = AsyncMock(side_effect=RuntimeError("offline"))
        await self.close()
        self.channel.delete.assert_not_awaited()
        self.assertTrue(await db.due_ticket_closures(1))
        self.assertIsNotNone(await db.get_ticket_transcript(1, self.key))
        self.cog.bot.persist_guild_restore.side_effect = None
        await self.cog.ticket_auto_close_task()
        self.channel.delete.assert_awaited_once()
        self.owner.send.assert_awaited_once()

    async def test_owner_dm_and_restart_rating(self):
        await self.close()
        self.channel.delete.assert_awaited_once()
        self.channel.send.assert_not_awaited()
        self.cog.bot.get_user.assert_called_once_with(30)
        self.owner.send.assert_awaited_once()
        data = self.owner.send.await_args.kwargs
        self.assertNotIn("files", data)
        self.assertTrue(data["view"].is_persistent())
        self.assertIn("ticket body", (await db.get_ticket_transcript(1, self.key))["content_text"])
        restored = PersistentDMRatingView()
        click = NS(user=self.owner, message=NS(embeds=[data["embed"]]), response=AsyncMock())
        await restored.children[4].callback(click)
        modal = click.response.send_modal.await_args.args[0]
        self.assertEqual((modal.ticket_id, modal.user_id, modal.stars), (self.key, 30, 5))
        self.assertIsNone(await db.save_ticket_rating(self.key, 1, 99, 5))
        ratings = await asyncio.gather(*(db.save_ticket_rating(self.key, 1, 30, n) for n in (3, 5)))
        self.assertEqual(sum(bool(x) for x in ratings), 1)
        self.assertIsNone(await db.reopen_ticket(1, self.key, 40))
        for row in ((await db.get_ticket_archive(1))[0], await db.get_ticket(1, self.key)):
            self.assertEqual(row["channel_deleted"], 1)
            self.assertEqual(row["rating_delivery"], "sent")

    async def test_closed_dm_still_deletes(self):
        self.owner.send.side_effect = discord.Forbidden(NS(status=403, reason="Forbidden"), "closed")
        await self.close()
        self.channel.delete.assert_awaited_once()
        self.channel.send.assert_not_awaited()
        self.assertIn("تعذر إرسال", self.itx.followup.send.await_args.args[0])

    async def test_archive_required(self):
        self.channel.permissions_for.return_value.read_message_history = False
        await self.close()
        self.channel.delete.assert_not_awaited()
        self.owner.send.assert_not_awaited()
        self.assertFalse(await db.due_ticket_closures(1))
        self.assertNotEqual((await db.get_ticket(1, self.key))["status"], "closed")
        with self.assertRaises(ValueError):
            await db.close_ticket(1, self.key, 40, "bad", transcript=("", ""))
        self.assertNotEqual((await db.get_ticket(1, self.key))["status"], "closed")

    async def test_dashboard_retry_does_not_duplicate_dm(self):
        self.channel.delete.side_effect = discord.Forbidden(NS(status=403, reason="Forbidden"), "no")
        await self.cog.force_close_ticket(1, self.key, 40)
        self.assertFalse(await db.due_ticket_closures(1))
        async with db.connect() as con:
            await con.execute("UPDATE ticket_close_jobs SET retry_at=0")
            await con.commit()
        self.channel.delete.side_effect = None
        self.assertIsNone(await db.claim_ticket_closure(1, self.key, 21))
        await self.cog.ticket_auto_close_task()
        self.assertEqual(self.channel.delete.await_count, 2)
        self.owner.send.assert_awaited_once()
        self.assertFalse(await db.due_ticket_closures(1))

    async def test_old_ticket_only_on_explicit_close(self):
        await db.close_ticket(1, self.key, 40, "old")
        await self.cog.ticket_auto_close_task()
        self.channel.delete.assert_not_awaited()
        await self.close()
        self.channel.delete.assert_awaited_once()
        self.owner.send.assert_awaited_once()

    async def test_concurrent_close(self):
        await asyncio.gather(self.close(), self.close())
        self.owner.send.assert_awaited_once()
        self.channel.delete.assert_awaited_once()

    async def test_idle_close(self):
        async with db.connect() as con:
            await con.execute("UPDATE tickets SET status='waiting_user', waiting_since=datetime('now','-2 hours')")
            await con.commit()
        with patch("cogs.community.get_ticket_config", AsyncMock(return_value={"auto_close_minutes": 15})):
            await self.cog.ticket_auto_close_task()
        self.owner.send.assert_awaited_once()
        self.channel.delete.assert_awaited_once()
        self.assertIsNotNone(await db.get_ticket_transcript(1, self.key))
