import asyncio
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from prime_ai import agent_services as services, agent_tickets as tickets
from prime_ai.errors import AccessDenied


class TicketActions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.support = NS(_ticket_action_allowed=AsyncMock(return_value=True),
                          claim_ticket_from_interaction=AsyncMock(), unclaim_ticket_from_interaction=AsyncMock(),
                          escalate_ticket_from_interaction=AsyncMock(), transfer_ticket_category_from_interaction=AsyncMock())
        self.cfg = dict(safety=dict(enabled=True, dry_run=False))
        self.bot = NS(get_cog=lambda name: self.support)
        self.row = dict(id=7, guild_id=1, channel_id=2, priority="normal", status="open", support_role_ids=[10])
        self.actor = NS(id=3, guild_permissions=discord.Permissions(administrator=True))
        self.channel = NS(id=2, category_id=9, permissions_for=lambda m: discord.Permissions.all())
        self.role = MagicMock(id=10, managed=False, permissions=discord.Permissions.none())
        self.role.is_default.return_value = False
        self.role.__ge__.return_value = False
        self.guild = NS(id=1, me=NS(id=4, top_role=object()), get_role=lambda rid: self.role)
        self.it = NS(guild=self.guild, user=self.actor, channel=self.channel, guild_id=1, channel_id=2,
                     response=AsyncMock(), followup=AsyncMock(), message=AsyncMock())
        self.cog = NS(bot=self.bot, _take_action_rate_limits=AsyncMock(return_value=0),
                      _load_runtime_policies=AsyncMock(return_value=({}, {"config": self.cfg})),
                      media=NS(fresh=AsyncMock(return_value=(NS(author=self.actor), self.cfg))))
        db = NS(get_ticket_by_channel=AsyncMock(return_value=self.row), get_ticket_options=AsyncMock())
        self.svc = services.Services(self.cog, db)
        self.message = NS(guild=self.guild, author=self.actor, channel=self.channel, reply=AsyncMock())
        self.audit = self.enterContext(patch("prime_ai_service.record_audit", AsyncMock()))

    async def offer(self, prompt):
        self.assertTrue(await self.svc.handle(self.message, prompt))
        return self.message.reply.await_args.kwargs["view"]

    def test_natural_reports_and_actions(self):
        for prompt, kind in [
                ("ممكن استلم هذي التذكرة", "claim"), ("اترك التكت", "unclaim"),
                ("صعّد التذكرة", "escalate"), ("انقل التذكرة إلى قسم الدعم", "transfer"),
                ("وريني التذاكر اللي ما انمسكت", "tickets"), ("التقديمات اللي ما راجعناها", "applications"),
                ("وش الفعاليات القادمة؟", "upcoming"), ("كم رصيدي؟", "wallet")]:
            self.assertEqual(services.parse(prompt).kind, kind)
        for prompt in ("وش استلم التذكرة؟", "وريني استلم التذكرة", "لا تستلم التذكرة", "قال استلم التذكرة", "استلم التذكرة ١٢",
                       "صعد التذكرة واحظر صاحبها", "كم رصيد أحمد", "استلم تذكرة <#1234>"):
            self.assertIsNone(services.parse(prompt))

    async def test_requester_confirmation_runs_native_claim_once(self):
        view = await self.offer("استلم التذكرة")
        self.support.claim_ticket_from_interaction.assert_not_awaited()
        await asyncio.gather(view.respond(self.it), view.respond(self.it))
        self.support.claim_ticket_from_interaction.assert_awaited_once()
        self.assertIs(self.support.claim_ticket_from_interaction.await_args.args[0].user, self.actor)
        self.audit.assert_awaited_once()
        self.assertEqual(self.support._ticket_action_allowed.await_count, 2)

    async def test_other_staff_and_revoked_crm_role(self):
        view = await self.offer("ارفع أولوية التذكرة")
        self.it.user = NS(id=5)
        await view.respond(self.it)
        self.it.user = self.actor
        self.support._ticket_action_allowed.return_value = False
        await view.respond(self.it)
        self.support.escalate_ticket_from_interaction.assert_not_awaited()
        self.assertTrue(self.it.followup.send.await_args.kwargs["ephemeral"])

    async def test_ticket_changed_or_other_guild(self):
        view = await self.offer("صعد التذكرة")
        self.row["priority"] = "high"
        await view.respond(self.it)
        self.support.escalate_ticket_from_interaction.assert_not_awaited()
        self.row["guild_id"] = 8
        with self.assertRaises(services.Notice):
            await tickets.context(self.svc, self.guild, self.actor, self.channel, services.Request("claim"))

    async def test_pause_protection_and_role_scope(self):
        view = await self.offer("استلم التذكرة")
        self.cfg["safety"]["p1_paused"] = True
        await view.respond(self.it)
        self.support.claim_ticket_from_interaction.assert_not_awaited()
        self.cfg["safety"].update(p1_paused=False, protected_role_ids=["10"])
        with self.assertRaises(AccessDenied):
            await tickets.context(self.svc, self.guild, self.actor, self.channel, services.Request("claim"))
        self.cfg["agent"] = {"tickets": False}
        with self.assertRaises(services.Notice):
            await self.svc.authorize(self.guild, self.channel, 3, "claim")

    async def test_no_duplicate_escalation_at_highest_priority(self):
        self.row["priority"] = "management"
        with self.assertRaises(services.Notice):
            await tickets.context(self.svc, self.guild, self.actor, self.channel, services.Request("escalate"))

    async def test_recheck_role_before_writing_overwrites(self):
        for field in ("everyone", "higher", "privileged", "managed"):
            with self.subTest(field=field):
                self.role.is_default.return_value = False
                self.role.__ge__.return_value = False
                self.role.permissions.administrator = False
                self.role.managed = False
                view = await self.offer("استلم التذكرة")
                self.role.is_default.return_value = field == "everyone"
                self.role.__ge__.return_value = field == "higher"
                self.role.permissions.administrator = field == "privileged"
                self.role.managed = field == "managed"
                await view.respond(self.it)
                self.support.claim_ticket_from_interaction.assert_not_awaited()

    async def test_unclaim_is_owner_only(self):
        self.row["claimed_by"] = 8
        with self.assertRaises(services.Notice):
            await tickets.context(self.svc, self.guild, self.actor, self.channel, services.Request("unclaim"))
        self.row["claimed_by"] = 3
        view = await self.offer("اترك التذكرة")
        await view.respond(self.it)
        self.support.unclaim_ticket_from_interaction.assert_awaited_once()

    async def test_transfer_checks_destination_again(self):
        parent = MagicMock(spec=discord.CategoryChannel)
        parent.id, parent.category_id, parent.parent_id = 42, None, None
        self.guild.get_channel = lambda cid: parent
        self.svc.db.get_ticket_options.return_value = [dict(label="الدعم", category_id=42)]
        view = await self.offer("انقل التذكرة إلى قسم الدعم")
        self.cfg["safety"]["protected_channel_ids"] = ["42"]
        await view.respond(self.it)
        self.support.transfer_ticket_category_from_interaction.assert_not_awaited()
        self.cfg["safety"]["protected_channel_ids"] = []
        view = await self.offer("حول التذكرة لقسم الدعم")
        await view.respond(self.it)
        self.support.transfer_ticket_category_from_interaction.assert_awaited_once()

    async def test_disabled_grouped_application_report(self):
        with patch("command_policy_service.get_command_policies", AsyncMock(return_value={
                "services applications_pending": {"enabled": False}})):
            with self.assertRaisesRegex(AccessDenied, "command_disabled"):
                await self.svc.authorize(self.guild, self.channel, self.actor.id, "applications")

    async def test_wallet_is_guild_scoped_and_self_only(self):
        self.svc.db.get_or_create_user = AsyncMock(return_value={"bank": 500, "balance": 200})
        text = await self.svc.report(self.guild, self.actor, "wallet")
        self.assertIn("700", text)
        self.svc.db.get_or_create_user.assert_awaited_once_with(self.actor.id, self.guild.id)
        with patch("command_policy_service.ensure_command_policy", AsyncMock(side_effect=PermissionError)):
            with self.assertRaises(PermissionError):
                await self.svc.authorize(self.guild, self.channel, self.actor.id, "wallet")

    async def test_close_rechecks_and_requires_typed_confirmation(self):
        self.support.close_ticket_from_interaction = AsyncMock()
        review = await self.offer("اغلق التذكرة")
        await review.respond(self.it)
        modal = self.it.response.send_modal.await_args.args[0]
        self.support.close_ticket_from_interaction.assert_not_awaited()
        modal.entry._value = "إغلاق"
        self.it.response.is_done = lambda: True
        await modal.on_submit(self.it)
        self.support.close_ticket_from_interaction.assert_awaited_once()
        self.assertEqual(self.support._ticket_action_allowed.await_args.args[-1], "close")

    async def test_digest_private_history(self):
        from datetime import datetime, timezone
        self.row["user_id"] = 3
        async def history(*, limit):
            self.assertEqual(limit, 50)
            yield NS(author=NS(id=3, bot=False), content="طلب خاص", created_at=datetime.now(timezone.utc))
        self.channel.history = history
        view = await self.offer("لخص التذكرة")
        self.assertNotIn("طلب خاص", self.message.reply.await_args.args[0])
        await view.respond(self.it)
        self.assertTrue(self.it.followup.send.await_args.kwargs["ephemeral"])
        self.assertIn("طلب خاص", self.it.followup.send.await_args.args[0])

    async def test_multi_review(self):
        self.svc.authorize = AsyncMock(return_value=(self.actor, self.cfg))
        await self.svc.handle(self.message, "اعرض القنوات والرتب وعدد الأعضاء")
        self.assertEqual(self.message.reply.await_count, 3)
        self.assertEqual(self.svc.authorize.await_count, 3)
        self.message.reply.reset_mock()
        self.svc.authorize.side_effect = [(self.actor, self.cfg), AccessDenied("revoked")]
        await self.svc.handle(self.message, "اعرض القنوات والرتب")
        self.message.reply.assert_awaited_once()
        self.assertNotIn("view", self.message.reply.await_args.kwargs)

    async def test_priority_status_and_internal_note(self):
        self.support.set_ticket_priority_from_interaction = AsyncMock()
        self.support.set_ticket_status_from_interaction = AsyncMock()
        self.support.add_internal_note_from_interaction = AsyncMock()
        view = await self.offer("اضبط أولوية التذكرة إلى عاجلة")
        await view.respond(self.it)
        self.assertEqual(self.support.set_ticket_priority_from_interaction.await_args.args[1], "management")
        view = await self.offer("خلي حالة التذكرة بانتظار العميل")
        await view.respond(self.it)
        self.assertEqual(self.support.set_ticket_status_from_interaction.await_args.args[1], "waiting_user")
        self.assertTrue(self.support.set_ticket_status_from_interaction.await_args.kwargs["preserve_claim"])
        self.assertTrue(await self.svc.handle(self.message, "أضف ملاحظة داخلية للتذكرة نص خاص"))
        self.assertNotIn("نص خاص", str(self.message.reply.await_args))
        self.assertNotIn("view", self.message.reply.await_args.kwargs)
        view = await self.offer("أضف ملاحظة داخلية للتذكرة")
        await view.respond(self.it)
        modal = self.it.response.send_modal.await_args.args[0]
        self.it.response.is_done = lambda: True
        modal.entry._value = "محتوى خاص"
        await modal.on_submit(self.it)
        await modal.on_submit(self.it)
        self.support.add_internal_note_from_interaction.assert_awaited_once()
        self.assertEqual(self.support.add_internal_note_from_interaction.await_args.args[1], "محتوى خاص")
        self.assertNotIn("محتوى خاص", str(self.message.reply.await_args))
        self.assertNotIn("محتوى خاص", str(self.audit.await_args))

    def member_context(self):
        self.guild.owner_id = self.actor.id
        self.guild.me.top_role = 10
        self.target = NS(id=123456789012345678, guild=self.guild, bot=False, roles=[], top_role=1,
                         guild_permissions=discord.Permissions.none())
        self.guild.fetch_member = AsyncMock(return_value=self.target)
        self.channel.overwrites_for = lambda _: discord.PermissionOverwrite()
        self.channel.permissions_for = lambda m: discord.Permissions.none() if m is self.target else discord.Permissions.all()
        self.support._is_ticket_staff = lambda member, row: True
        self.support.handle_ticket_member_action = AsyncMock()
        self.it.response.is_done = lambda: True

    async def test_member_commands_dispatch_real_action_and_check_scope(self):
        self.member_context()
        for text, action, keyword in (("أضف <@123456789012345678> للتذكرة", "add", "إضافة"),
                                      ("حول التذكرة إلى <@123456789012345678>", "transfer", "تحويل"),
                                      ("شيل <@123456789012345678> من التذكرة", "remove", "إزالة")):
            if action == "remove":
                self.channel.overwrites_for = lambda _: discord.PermissionOverwrite(view_channel=True)
            view = await self.offer(text)
            await view.respond(self.it)
            modal = self.it.response.send_modal.await_args.args[0]
            modal.entry._value = keyword
            await modal.on_submit(self.it)
            self.assertEqual(self.support.handle_ticket_member_action.await_args.args[1:], (action, str(self.target.id)))
            self.support.handle_ticket_member_action.reset_mock()
        self.assertIsNone(services.parse("حول التذكرة إلى <@123456789012345678>؟"))

    async def test_transfer_rechecks_staff_and_protected_target(self):
        self.member_context()
        req = services.parse("حوّل التذكرة إلى <@123456789012345678>")
        view = await self.offer("حوّل التذكرة إلى <@123456789012345678>")
        self.support._is_ticket_staff = lambda member, row: False
        with self.assertRaises(AccessDenied):
            await self.svc.execute(self.it, req, view.snapshot)
        self.support._is_ticket_staff = lambda member, row: True
        self.row["user_id"] = self.target.id
        with self.assertRaises(AccessDenied):
            await self.svc.execute(self.it, req, view.snapshot)
        self.support.handle_ticket_member_action.assert_not_awaited()
