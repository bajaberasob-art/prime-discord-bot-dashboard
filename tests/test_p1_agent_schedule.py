import asyncio
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import aiosqlite
import discord

from prime_ai import agent_brain as brain, agent_schedule as s
from prime_ai.errors import AccessDenied

NOW = int(datetime(2026, 12, 22, 20, 30, tzinfo=s.ZONE).timestamp())
CID = 123456789012345678
POST = {"kind": "post", "text": "الفعالية بدأت", "target": "here", "repeat": "daily", "when": "21:00"}


def job(**changes):
    item = dict(s.parse(json.dumps(POST), "أعلن هنا", CID, NOW), guild=1, owner=2, source=CID, created=NOW)
    item.update(changes)
    return item


class ScheduleTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self):
        async with aiosqlite.connect(self.path) as db:
            yield db

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "schedule.db"
        self.actor = NS(id=2, roles=[], guild_permissions=discord.Permissions.all())
        self.guild = NS(id=1, owner_id=2, me=NS(id=4), fetch_member=AsyncMock(return_value=self.actor),
                        members=[NS(id=5, bot=False), NS(id=6, bot=True)])
        self.channel = Mock(spec=discord.TextChannel, id=CID, guild=self.guild)
        self.channel.send = AsyncMock()
        self.guild.text_channels = [self.channel]
        self.guild.get_channel = lambda cid: self.channel if cid == CID else None
        self.db = NS(connect=self.connect, get_level_periodic_top_leaderboard=AsyncMock(
            return_value=[dict(user_id=5, xp=30)]))
        self.ai = NS(record_audit=AsyncMock(), generate_response=AsyncMock(return_value=json.dumps(POST)))
        self.cfg = {"talk_channel": {"enabled": True, "agent_routing": True, "channel_id": str(CID)},
                    "safety": {"enabled": True, "dry_run": False}}
        self.cog = NS(bot=NS(get_guild=lambda gid: self.guild), _current_http_session=Mock(),
                      _take_action_rate_limits=AsyncMock(return_value=0),
                      _load_runtime_policies=AsyncMock(return_value=(
                          {"enabled": True, "allowed_channel_ids": []}, {"config": self.cfg})))
        self.runtime = NS(access_allowed=Mock(return_value=(True, "")), skill_policy=AsyncMock(),
                          validate_action_policy=AsyncMock(), execute_tool=AsyncMock(return_value="sent_message_id=123"))
        self.service = s.Scheduler(self.cog, self.db, self.ai, self.runtime)
        self.store = self.service.store
        await self.store.init()
        self.clock = self.enterContext(patch.object(s, "time", NS(time=Mock(return_value=NOW)))).time

    def test_local_and_repeat(self):
        self.assertEqual(s.stamp(job()["due"]), "2026-12-22 21:00")
        self.assertEqual(s.stamp(s.occurrence("19:00", s.DAY, NOW)), "2026-12-23 19:00")
        self.assertEqual(s.stamp(s.occurrence("4 21:00", 7*s.DAY, NOW)), "2026-12-25 21:00")
        self.assertEqual(s.occurrence("+120", 0, NOW), NOW+7200)
        self.assertEqual(s.occurrence("2026-12-23 08:00", 0, NOW), NOW+41400)
        for invalid in ("2026-12-21 08:00", "+0", "+999999", "2026-12-23 27:00"):
            with self.assertRaises(ValueError):
                s.occurrence(invalid, 0, NOW)

    def test_reject_unsafe(self):
        for extra in ({"tool":"ban_member"}, {"kind":"delete"}, {"repeat":"hourly"},
                      {"target":"mention"}, {"text":"@everyone"}, {"text":""}, {"when":"25:00"}):
            with self.assertRaises(s.Notice):
                s.parse(json.dumps({**POST, **extra}), "أعلن", CID, NOW)
        lock = dict(POST, kind="lock", text="")
        with self.assertRaises(s.Notice):
            s.parse(json.dumps(lock), "اقفل التسجيل", CID, NOW)
        lock["target"] = "mention"
        self.assertEqual(s.parse(json.dumps(lock), f"اقفل <#{CID}>", 2, NOW)["channel"], CID)
        with self.assertRaises(s.Notice):
            s.parse(json.dumps(lock), f"<#{CID}> <#{CID+1}>", 2, NOW)

    def test_named_channel_requires_unique_literal(self):
        raw = json.dumps(dict(POST, kind="lock", text="", target="name:التسجيل", repeat="once", when="+120"))
        request = "بعد ساعتين اقفل قناة التسجيل"
        target = NS(id=CID, name="التسجيل")
        self.assertEqual(s.parse(raw, request, 5, NOW, [target])["channel"], CID)
        for text, channels in ((request, []), (request, [target, target]), ("اقفل قناة أخرى", [target])):
            with self.assertRaises(s.Clarify):
                s.parse(raw, text, 5, NOW, channels)

    async def test_route_must_not_execute_now(self):
        msg = NS(author=self.actor, guild=self.guild, channel=self.channel)
        for route, expected in [('{"route":"ACTION","tool":"send_message"}', "STOP"),
                                ('{"route":"SCHEDULE"}', 'SCHEDULE')]:
            result = await brain.decide(AsyncMock(return_value=route), None, msg, "أعلن كل يوم الساعة ٩",
                                        pending=None, history=[], tools={"send_message": {}})
            self.assertEqual(result.route, expected)
        self.assertIs(brain.parse_decision('{"route":"SCHEDULE","id":5}', {"send_message"}), brain.INVALID)

    async def test_preview_no_write_until_approval(self):
        message = NS(guild=self.guild, author=self.actor, channel=self.channel)
        await self.service.plan(message, "أرسل كل يوم الساعة 9 مساءً")
        review = self.channel.send.call_args.kwargs["view"]
        self.assertFalse(await self.store.listing(1))
        other = NS(user=NS(id=7), guild_id=1, channel_id=CID, response=AsyncMock())
        self.assertFalse(await review.interaction_check(other))
        await self.service.commit(self.guild, 2, review.job, "add")
        self.assertEqual(len(await self.store.listing(1)), 1)
        self.runtime.execute_tool.assert_not_awaited()

    async def test_restart_racing_workers(self):
        await self.store.add(job(), NOW)
        second = s.Scheduler(self.cog, self.db, self.ai, self.runtime)
        await second.store.init()
        self.clock.return_value = NOW+1800
        due = (await second.store.due(NOW+1800))[0]
        await asyncio.gather(*(worker.run_one(due) for worker in [second, self.service]*3))
        self.runtime.execute_tool.assert_awaited_once()
        saved = (await self.store.listing(1))[0]
        self.assertEqual(saved["due"], NOW+1800+s.DAY)
        self.assertEqual(saved["state"], "active")
        self.assertFalse(await self.store.listing(2))
        self.ai.generate_response.assert_not_awaited()

    async def test_duplicate_and_stale_control(self):
        await self.store.add(job(), NOW)
        with self.assertRaises(s.Notice):
            await self.store.add(job(), NOW)
        row = (await self.store.listing(1))[0]
        await self.service.commit(self.guild, 2, row, "pause")
        self.clock.return_value = NOW+1800
        await self.service.run_one(row)
        self.runtime.execute_tool.assert_not_awaited()
        with self.assertRaises(s.Notice):
            await self.service.commit(self.guild, 2, row, "cancel")
        paused = (await self.store.listing(1))[0]
        self.assertEqual(paused["state"], "paused")
        await self.service.commit(self.guild, 2, paused, "cancel")
        self.assertFalse(await self.store.listing(1))

    async def test_missed_repeat_skips_backlog(self):
        await self.store.add(job(), NOW)
        await self.store.add(job(period=0, text="مرة واحدة"), NOW)
        now = NOW+1800+4*s.DAY+301
        self.clock.return_value = now
        for entry in await self.store.due(now):
            await self.service.run_one(entry)
        self.runtime.execute_tool.assert_not_awaited()
        expired, future = await self.store.listing(1)
        self.assertEqual(expired["state"], "missed")
        self.assertEqual(future["due"], NOW+1800+5*s.DAY)

    async def test_resume_preview(self):
        key = await self.store.add(job(), NOW)
        await self.service.commit(self.guild, 2, (await self.store.listing(1))[0], "pause")
        self.clock.return_value = NOW+1801
        await self.service.manage(self.guild, self.actor, self.channel, "resume", key)
        review = self.channel.send.call_args.kwargs["view"]
        self.assertEqual(review.job["due"], NOW+1800+s.DAY)
        await self.service.commit(self.guild, 2, review.job, "resume")
        self.assertFalse(await self.store.due(NOW+1801))
        self.assertEqual((await self.store.listing(1))[0]["state"], "active")

    async def test_once_reminder(self):
        await self.store.add(job(kind="remind", period=0, text="البطولة"), NOW)
        self.clock.return_value = NOW+1805
        await self.service.run_one((await self.store.due(NOW+1805))[0])
        self.assertIn("تذكير", self.runtime.execute_tool.call_args.args[-1]["arguments"]["content"])
        self.assertFalse(await self.store.due(NOW+s.DAY))
        self.assertEqual((await self.store.listing(1))[0]["state"], "done")

    async def test_crash_not_retried(self):
        await self.store.add(job(), NOW)
        row = (await self.store.listing(1))[0]
        await self.store.change(row, "running", NOW+1800)
        await self.store.maintain(NOW+2500)
        self.assertFalse(await self.store.due(NOW+2500))
        self.assertEqual((await self.store.listing(1))[0]["state"], "uncertain")

    async def test_emergency_pause(self):
        await self.store.add(job(), NOW)
        self.clock.return_value = NOW+1800
        self.cfg["safety"]["p1_paused"] = True
        await self.service.run_one((await self.store.listing(1))[0])
        self.assertEqual((await self.store.listing(1))[0]["state"], "paused")
        self.runtime.execute_tool.assert_not_awaited()

    async def test_live_permissions(self):
        self.actor.guild_permissions = discord.Permissions.none()
        self.guild.owner_id = 99
        with self.assertRaises(AccessDenied):
            await self.service.fire(job())
        self.runtime.execute_tool.assert_not_awaited()

    async def test_top_rechecks_command_before_reading(self):
        with patch("command_policy_service.get_command_policies", AsyncMock(return_value={"top": {"enabled": False}})):
            with self.assertRaisesRegex(AccessDenied, "command_disabled"):
                await self.service.fire(job(id="deadbeef", kind="top", text=""))
        self.db.get_level_periodic_top_leaderboard.assert_not_awaited()
        self.runtime.execute_tool.assert_not_awaited()

    async def test_top_five_and_lock(self):
        with patch("command_policy_service.get_command_policies", AsyncMock(return_value={})) as policies:
            await self.service.fire(job(id="deadbeef", kind="top", text=""))
            policies.assert_awaited_once_with(self.guild.id)
        self.runtime.skill_policy.assert_awaited_once()
        args = self.db.get_level_periodic_top_leaderboard.call_args.args
        self.assertEqual((args[1], args[2], args[-1]), ([5], "both", 5))
        self.assertIn("30 XP", self.runtime.execute_tool.call_args.args[-1]["arguments"]["content"])
        self.runtime.execute_tool.return_value = f"set_channel_mode=read_only_channel_id={CID}"
        with patch.object(s, "ensure_command_policy_binding", AsyncMock()) as policy:
            await self.service.fire(job(id="deadbeef", kind="lock", text=""))
            policy.assert_awaited_once()
        self.assertEqual(self.runtime.execute_tool.call_args.args[-1]["arguments"]["mode"], "read_only")

    async def test_local_join_once_and_restart(self):
        message = NS(guild=self.guild, author=self.actor, channel=self.channel)
        await self.service.plan(message, "عند انضمام عضو أرسل هنا «أهلا وسهلا»")
        review = self.channel.send.call_args.kwargs["view"]
        self.ai.generate_response.assert_not_awaited()
        await self.service.commit(self.guild, 2, review.job, "add")
        self.assertEqual(await self.store.due(NOW+100), [])
        member = NS(id=3, guild=self.guild, bot=False, joined_at=datetime.fromtimestamp(NOW, s.ZONE))
        await asyncio.gather(self.service.member_joined(member), self.service.member_joined(member))
        self.service.store = s.Store(self.connect)
        await self.service.member_joined(member)
        self.runtime.execute_tool.assert_awaited_once()
        self.assertEqual(self.runtime.execute_tool.await_args.args[-1]["arguments"]["content"], "أهلا وسهلا")
        self.cfg["safety"]["dry_run"] = True
        member.id = 4
        await self.service.member_joined(member)
        self.runtime.execute_tool.assert_awaited_once()
        self.assertEqual((await self.store.listing(1))[0]["state"], "paused")

    async def test_local_schedule_literal(self):
        for request, kind, period in [
            ("انشر التوب هنا كل يوم 21:30", "top", s.DAY),
            ("اقفل هنا كل جمعة الساعة ٩ مساءً", "lock", s.DAY*7),
            ("ذكرني بعد ربع ساعة «اجتماع ١»", "remind", 0),
            ("انشر هنا يوميا 19:30 «الفعالية»", "post", s.DAY),
        ]:
            answer = s.local_drafts.schedule(request)
            result = s.parse(answer, request, CID, NOW)
            self.assertEqual((result["kind"], result["period"]), (kind, period))
            if not period:
                self.assertEqual(result["text"], "اجتماع ١")
        for invalid in ("لا تقفل هنا كل يوم 12:30", "اقفل كل يوم 14:30", "اقفل هنا كل جمعة الساعة 9"):
            self.assertIsNone(s.local_drafts.schedule(invalid))
        with self.assertRaises(s.Notice):
            s.parse(s.local_drafts.schedule("عند انضمام عضو ارسل «نص»"), "طلب آخر", CID, NOW)

    async def test_ticket_receipts_and_private_destination(self):
        self.guild.default_role = NS(id=1)
        self.channel.permissions_for.side_effect = lambda member: discord.Permissions(view_channel=member.id != 1)
        m = NS(guild=self.guild, author=self.actor, channel=self.channel)
        await self.service.plan(m, "عند فتح تذكرة أرسل هنا «راجعوا التذاكر»")
        self.ai.generate_response.assert_not_awaited()
        review = self.channel.send.await_args.kwargs["view"]
        await self.service.commit(self.guild, 2, review.job, "add")
        await self.service.service_event(2, "ticket_open", 1)
        await self.service.service_event(1, "application_new", 1)
        self.runtime.execute_tool.assert_not_awaited()
        await asyncio.gather(*(self.service.service_event(1, "ticket_open", 1) for _ in range(2)))
        self.service.store = s.Store(self.connect)
        await self.service.service_event(1, "ticket_open", 1)
        self.runtime.execute_tool.assert_awaited_once()
        self.assertEqual(self.runtime.execute_tool.await_args.args[-1]["arguments"]["content"], "راجعوا التذاكر")
        self.channel.permissions_for.side_effect = lambda member: discord.Permissions.all()
        await self.service.service_event(1, "ticket_open", 2)
        self.runtime.execute_tool.assert_awaited_once()
        self.assertEqual((await self.store.listing(1))[0]["state"], "paused")

    async def test_form_filter_and_integration_switch(self):
        from prime_ai.agent_dashboard import job_from_form
        self.guild.default_role = NS(id=1)
        self.channel.permissions_for.side_effect = lambda member: discord.Permissions(view_channel=member.id != 1)
        request = "عند وصول تقديم لنموذج ٧ أرسل هنا «راجعوا التقديم»"
        raw = s.local_drafts.schedule(request)
        with self.assertRaises(s.Notice):
            s.parse(raw, request, CID, NOW)
        parsed = s.parse(raw, request, CID, NOW, allow_events=True)
        spec = job_from_form(self.guild, 2, self.channel, json.loads(raw), NOW)
        self.assertEqual(parsed.items() <= spec.items(), True)
        with patch("community_applications_store.get_application_form", AsyncMock(return_value={"id":7})):
            await self.service.commit(self.guild, 2, spec, "add")
            await self.service.service_event(1, "application_new", 55, 8)
            self.runtime.execute_tool.assert_not_awaited()
            await self.service.service_event(1, "application_new", 56, 7)
            self.cfg["agent"] = {"applications":False}
            await self.service.service_event(1, "application_new", 57, 7)
            self.runtime.execute_tool.assert_awaited_once()
            row, = await self.store.listing(1)
            self.assertEqual(row["state"], "paused")
            await self.store.change(row, "cancel", NOW)
            async with self.connect() as db:
                self.assertEqual(await db.execute_fetchall("SELECT * FROM p1_service_receipts"), [])
