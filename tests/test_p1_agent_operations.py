import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord

import community_applications_store as store
import database
from cogs import community_events as events
from prime_ai import agent_services as services
from prime_ai.errors import AccessDenied


class Operations(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", str(Path(tmp.name) / "bot.db")))
        await store.ensure_community_application_schema()
        await events.ensure_community_events_schema()
        self.cfg = {"agent": {}, "safety": {"enabled": True, "dry_run": False}}
        self.actor = NS(id=33)
        self.guild = NS(id=11, owner_id=33, me=NS(id=22), default_role=NS(id=11))
        self.channel = MagicMock(spec=discord.TextChannel)
        self.channel.id, self.channel.category_id, self.channel.parent_id = 44, None, None
        self.permissions = discord.Permissions.all()
        self.channel.permissions_for.side_effect = lambda member: (
            discord.Permissions.none() if member is self.guild.default_role else self.permissions)
        self.guild.get_channel = lambda cid: self.channel if cid == 44 else None
        self.message = NS(guild=self.guild, author=self.actor, channel=self.channel, reply=AsyncMock())
        self.it = NS(guild=self.guild, channel=self.channel, guild_id=11, channel_id=44, user=self.actor,
                     response=AsyncMock(), followup=AsyncMock(), message=AsyncMock())
        self.cog = NS(bot=NS(get_cog=lambda name: NS(event_cancel=events.CommunityEvents.event_cancel)),
                      _load_runtime_policies=AsyncMock(return_value=({}, {"config": self.cfg})),
                      _take_action_rate_limits=AsyncMock(return_value=0),
                      media=NS(fresh=AsyncMock(return_value=(NS(author=self.actor), self.cfg))))
        self.service = services.Services(self.cog, database)
        self.policies = {}
        self.enterContext(patch("command_policy_service.get_command_policies", AsyncMock(return_value=self.policies)))
        self.audit = self.enterContext(patch("prime_ai_service.record_audit", AsyncMock()))

    async def form(self, service=None, role=None):
        return await store.create_application_form(11, "الدعم", "", 44, role, 0,
                                                   [{"key": "q", "label": "Question"}], 33, service=service)

    async def offer(self, text):
        self.message.reply.reset_mock()
        self.assertTrue(await self.service.handle(self.message, text))
        return self.message.reply.await_args.kwargs.get("view")

    def test_only_clear_requests(self):
        self.assertEqual(services.parse("فعّل نموذج التقديم رقم ٢").args, (2, True))
        self.assertEqual(services.parse("ورني نماذج التقديم").kind, "forms")
        self.assertEqual(services.parse("اعرض لي طلب التقديم #٣").args, (3,))
        for text in ["لا تفعل النموذج 2", "وش وقف النموذج 1", "لا تلغي الفعالية 2",
                     "وقف النموذج 1 ثم احذف القناة", "اعرض طلب التقديم 1 و2"]:
            self.assertIsNone(services.parse(text))

    async def test_toggle_and_stale_review_use_native_store(self):
        old = await self.form()
        self.assertIn("الدعم", await self.service.report(self.guild, self.actor, "forms"))
        first = await self.offer("أوقف النموذج 1")
        second = await self.offer("وقف النموذج 1")
        self.assertTrue((await store.get_application_form(11, 1))["enabled"])
        await asyncio.gather(first.respond(self.it), second.respond(self.it))
        self.assertFalse((await store.get_application_form(11, 1))["enabled"])
        self.assertFalse(await store.set_application_form_enabled(11, 1, True, expected_form=old))
        self.assertFalse(await store.set_application_form_enabled(12, 1, True, expected_form=old))
        view = await self.offer("افتح نموذج التقديم 1")
        await view.respond(self.it)
        self.assertTrue((await store.get_application_form(11, 1))["enabled"])
        history = await store.list_service_settings_audit(11, 1)
        self.assertEqual([r["action"] for r in history], ["enabled", "disabled", "created"])

    async def test_policy_revocation_and_protected_destination(self):
        await self.form()
        view = await self.offer("وقف النموذج 1")
        self.policies["services application_form_toggle"] = {"enabled": False}
        await view.respond(self.it)
        self.assertTrue((await store.get_application_form(11, 1))["enabled"])
        self.audit.assert_not_awaited()
        self.policies.clear()
        self.cfg["safety"]["protected_channel_ids"] = ["44"]
        self.assertIsNone(await self.offer("وقف النموذج 1"))
        self.cfg["agent"]["applications"] = False
        self.assertIsNone(await self.offer("اعرض نماذج التقديم"))

    async def test_permission_lost_before_confirm(self):
        await self.form()
        view = await self.offer("وقف النموذج 1")
        self.permissions.manage_guild = False
        await view.respond(self.it)
        self.audit.assert_not_awaited()
        self.assertTrue((await store.get_application_form(11, 1))["enabled"])

    async def test_review_is_ephemeral_without_decisions_or_provider(self):
        application = dict(id=6, user_id=55, username="user", status="pending", form_name="دعم",
                           questions=[{"key": "q", "label": "سبب الطلب"}], answers={"q": "جواب خاص"})
        with patch.object(store, "get_community_application", AsyncMock(return_value=application)) as read, patch(
                "application_review_permissions.may_review_application", AsyncMock(return_value=True)) as check:
            view = await self.offer("راجع طلب التقديم 6")
            read.assert_not_awaited()
            from interaction_runtime import _callback_manages_response
            self.assertTrue(_callback_manages_response(view.confirm.callback))
            await view.confirm.callback(self.it)
            self.it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
            read.assert_awaited_once_with(11, 6)
            result = self.it.followup.send.await_args.kwargs
            self.assertTrue(result["ephemeral"])
            self.assertNotIn("view", result)
            self.assertEqual(result["embed"].fields[0].value, "جواب خاص")
            check.return_value = False
            with self.assertRaises(AccessDenied):
                await self.service.execute(self.it, services.Request("review_application", (6,)), ())

    async def test_application_audit_without_reading_submissions(self):
        from prime_ai.agent_audit import inspect_forms

        form = await self.form()
        self.assertEqual(list(inspect_forms(self.guild, [form], [self.channel], [])), [])
        form["accepted_role_id"] = 555
        form["service"]["reviewer_roles"] = ["666"]
        self.channel.name = "review"
        self.channel.permissions_for.side_effect = lambda member: discord.Permissions(view_channel=True)
        issues = list(inspect_forms(self.guild, [form], [self.channel], []))
        self.assertEqual([i.level for i in issues], [0, 1, 1, 1])
        self.assertTrue(all(not i.fix and "نموذج #1" in i.detail for i in issues))
        self.assertIn("مفقودة", next(inspect_forms(self.guild, [form], [], [])).title)

    async def test_event_cancel_native_once_and_only_in_source(self):
        await events.create_event(11, "تحدي", "", "2030-07-01T20:00:00+03:00", "", 4, 33)
        self.assertIsNone(await self.offer("ألغ الفعالية 1"))
        await events.attach_event_message(11, 1, 44, 88)
        self.channel.fetch_message = AsyncMock(return_value=AsyncMock())
        view = await self.offer("الغي الفعالية ١")
        await asyncio.gather(view.respond(self.it), view.respond(self.it))
        self.assertEqual((await events.get_event(11, 1))["status"], "cancelled")
        self.channel.fetch_message.assert_awaited_once_with(88)
        self.channel.fetch_message.return_value.edit.assert_awaited_once()
        self.assertTrue(self.it.followup.send.await_args.kwargs["ephemeral"])
        self.assertIsNone(await self.offer("ألغ الفعالية 1"))

    async def submission(self, service=None, role=None):
        await self.form(service, role)
        app = await store.submit_community_application(11, 1, 55, "member", {"q": "جواب خاص"})
        from cogs.applications import Applications
        self.actor = MagicMock(spec=discord.Member, id=33, roles=[], guild_permissions=discord.Permissions.all())
        self.it.user = self.message.author = self.actor
        self.cog.media.fresh.return_value = (NS(author=self.actor), self.cfg)
        self.apps = NS(review_application=Applications.review_application, queue_service_delivery=MagicMock())
        self.apps.review_application = Applications.review_application.__get__(self.apps)
        self.cog.bot.get_cog = lambda _: self.apps
        self.it.edit_original_response = AsyncMock()
        self.it.response.is_done = lambda: True
        return app["id"]

    async def test_requester_bound_native_decision_without_answer_leak(self):
        ident = await self.submission()
        view = await self.offer(f"اقبل التقديم #{ident}")
        self.assertNotIn("جواب خاص", self.message.reply.await_args.args[0])
        await view.respond(self.it)
        modal = self.it.response.send_modal.await_args.args[0]
        modal.entry._value = f"قبول {ident}"
        self.assertEqual((await store.get_community_application(11, ident))["status"], "pending")
        await modal.on_submit(self.it)
        await modal.on_submit(self.it)
        app = await store.get_community_application(11, ident)
        self.assertEqual(app["status"], "approved")
        self.apps.queue_service_delivery.assert_called_once_with(11, ident)
        self.assertIsNone(await self.offer(f"ارفض التقديم {ident}"))

    async def test_votes_need_distinct_reviewers_and_reject_stale_previews(self):
        ident = await self.submission({"approvals_required": 2})
        prompt = f"اقبل التقديم {ident}"
        first = await self.offer(prompt)
        await self.service.execute(self.it, first.req, first.snapshot)
        with self.assertRaises(services.Notice):
            await self.service.execute(self.it, first.req, first.snapshot)
        repeat = await self.offer(prompt)
        await self.service.execute(self.it, repeat.req, repeat.snapshot)
        self.assertEqual((await store.get_community_application(11, ident))["status"], "pending")
        self.apps.queue_service_delivery.assert_not_called()
        self.actor.id = 34
        second = await self.offer(prompt)
        await self.service.execute(self.it, second.req, second.snapshot)
        self.assertEqual((await store.get_community_application(11, ident))["status"], "approved")
        self.apps.queue_service_delivery.assert_called_once_with(11, ident)

    async def test_approval_rechecks_role_policy_in_review_channel(self):
        ident = await self.submission(role=91)
        prompt = f"اقبل التقديم {ident}"
        self.guild.me.guild_permissions = discord.Permissions.all()
        self.guild.me.top_role = 20
        self.guild.fetch_member = AsyncMock(return_value=NS(
            id=55, guild=self.guild, top_role=1, bot=False, roles=[], guild_permissions=discord.Permissions.none()))
        role = MagicMock(spec=discord.Role, id=91, managed=False, permissions=discord.Permissions.none())
        role.is_default.return_value = False
        role.__ge__.return_value = False
        self.guild.get_role = lambda _: role
        policy = {"allowed_channels": ["44"]}
        with patch("prime_ai_runtime.action_access", AsyncMock(return_value=({}, policy, self.cfg["safety"]))):
            view = await self.offer(prompt)
            self.assertIsNotNone(view)
            policy["allowed_channels"] = ["45"]
            with self.assertRaises(AccessDenied):
                await self.service.execute(self.it, view.req, view.snapshot)
            policy["allowed_channels"] = ["44"]
            self.cfg["safety"]["protected_role_ids"] = ["91"]
            self.assertIsNone(await self.offer(prompt))
        self.assertEqual((await store.get_community_application(11, ident))["status"], "pending")
        self.apps.queue_service_delivery.assert_not_called()

    async def test_native_reject_changes_saved_state(self):
        ident = await self.submission()
        with patch("cogs.applications.publish_service_event", AsyncMock()), patch(
                "cogs.applications.send_service_decision_dm", AsyncMock()):
            self.guild.get_member = lambda _: NS(id=55)
            view = await self.offer(f"ارفض طلب التقديم {ident}")
            await self.service.execute(self.it, view.req, view.snapshot)
        self.assertEqual((await store.get_community_application(11, ident))["status"], "rejected")
        self.apps.queue_service_delivery.assert_not_called()

    async def test_app_revision_channel_and_reviewer_guards(self):
        ident = await self.submission()
        view = await self.offer(f"اقبل التقديم {ident}")
        self.channel.permissions_for.side_effect = lambda _: self.permissions
        self.assertIsNone(await self.offer(f"اقبل التقديم {ident}"))
        self.channel.permissions_for.side_effect = lambda m: (
            discord.Permissions.none() if m is self.guild.default_role else self.permissions)
        with patch("application_review_permissions.may_review_application", AsyncMock(return_value=False)):
            with self.assertRaises(AccessDenied):
                await self.service.execute(self.it, view.req, view.snapshot)
        self.assertTrue(await store.add_application_message(11, ident, 33, "request", "استفسار"))
        self.assertIsNone(await self.offer(f"اقبل التقديم {ident}"))
        with self.assertRaises(store.ApplicationStoreError):
            await store.begin_application_review(11, ident, 33, expected=view.snapshot["revision"])
        self.assertEqual((await store.get_community_application(11, ident))["status"], "pending")

    async def test_claim_priority_and_form_patch_preserve_old_answers(self):
        ident = await self.submission()
        for prompt in [f"استلم التقديم {ident}", f"حدد أولوية التقديم {ident} عاجلة",
                       "عدل اسم نموذج التقديم ١ إلى «إدارة A1»", "غير وصف النموذج ١ «مراجعة»",
                       "عدل انتظار النموذج ١ إلى ٣ ساعات"]:
            view = await self.offer(prompt)
            self.assertIsNotNone(view, prompt)
            await self.service.execute(self.it, view.req, view.snapshot)
        app = await store.get_community_application(11, ident)
        self.assertEqual((app["priority"], app["assigned_reviewer_id"]), (2, 33))
        self.assertEqual(app["form_name"], "الدعم")
        self.assertEqual(app["answers"]["q"], "جواب خاص")
        form = await store.get_application_form(11, 1)
        self.assertEqual((form["name"], form["description"], form["cooldown_hours"]), ("إدارة A1", "مراجعة", 3))
        self.assertIsNone(await self.offer(f"استلم التقديم {ident}"))
