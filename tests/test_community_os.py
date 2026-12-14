import asyncio
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import database
from prime_games.engine import ensure_game_schema, create_session, apply_action
from community_os.store import transaction, install
from community_os.member import member, profile, standings
from community_os.insights import experiment, shift, metrics, world
from community_os.automation import DEFAULT, validate, match, publish, reserve, ADEN
from community_os.api import register


class CommunityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = database.DB_NAME
        database.DB_NAME = self.tmp.name + "/community.db"
        await database.init_db()
        await ensure_game_schema()
        await install()
        self.cfg = validate(
            dict(
                enabled=True,
                channel="123",
                edition="شتاء",
                price=20,
                stock=1,
                project="هدية",
                goal=30,
                reward=2,
                rules=[
                    dict(event="text", action="points", threshold=5, amount=15),
                    dict(event="weekly", day=3, hour=21, action="digest"),
                ],
            )
        )
        async with transaction(1, True) as s:
            await s.put("config", 0, self.cfg)

    async def asyncTearDown(self):
        database.DB_NAME = self.old
        self.tmp.cleanup()

    async def act(self, uid, op, arg="", gid=1):
        async with transaction(gid, True) as s:
            return await member(s, uid, op, arg, self.cfg)

    async def test_stock_market_double_purchase_and_rollback(self):
        item = (await self.act(2, "إصدار")).split()[-1]
        with self.assertRaises(ValueError):
            await self.act(3, "إصدار")
        await self.act(2, "بيع", item + " 50")
        with self.assertRaises(ValueError):
            await self.act(3, "شراء", item + " 49")
        with self.assertRaises(ValueError):
            await self.act(3, "شراء", item + " 50", 2)
        results = await asyncio.gather(
            *(self.act(uid, "شراء", item + " 50") for uid in (3, 4)),
            return_exceptions=True,
        )
        self.assertEqual(sum(isinstance(x, ValueError) for x in results), 1)
        async with transaction(1) as s:
            itemrow = await s.get("item", item)
            self.assertEqual((await metrics(s))["total"], 180)
            self.assertEqual(itemrow["price"], 0)
        await self.act(int(itemrow["owner"]), "هدية", item + " 2")
        self.assertIn(item, await self.act(2, "مقتنياتي"))

    async def test_fund_and_awards(self):
        await self.act(8, "مشروع", "30")
        with self.assertRaises(ValueError):
            await self.act(8, "مشروع", "1")
        self.assertTrue(await reserve(1, self.cfg, 0, "text", "8:5", 8))
        self.assertIsNone(await reserve(1, self.cfg, 0, "text", "8:5", 8))
        async with transaction(1, True) as s:
            self.assertEqual((await metrics(s))["total"], 85)
            await s.db.execute(
                "INSERT INTO level_xp_daily(guild_id,user_id,day_utc,text_xp) VALUES(1,8,date('now'),40)"
            )
        await self.act(8, "استلام", "1")
        with self.assertRaises(ValueError):
            await self.act(8, "استلام", "1")
        self.assertIn("وسام", await self.act(8, "مقتنياتي"))

    async def test_simulator(self):
        now = datetime(2026, 12, 17, 21, tzinfo=ADEN)
        self.assertEqual(len(list(match(self.cfg, "weekly", now=now))), 1)
        self.assertFalse(list(match(self.cfg, "weekly", now=now.replace(hour=20))))
        self.assertFalse(list(match(self.cfg, "text", 4)))
        self.assertTrue(list(match(self.cfg, "text", 5)))
        for rule in [
            dict(event="join", action="points"),
            dict(event="raid", action="post"),
            dict(event="join", action="arbitrary"),
        ]:
            with self.assertRaises(ValueError):
                validate(dict(rules=[rule]))

    async def test_approvals_conflicts(self):
        async with transaction(1, True) as s:
            await publish(s, {**self.cfg, "dual": True}, 10, owner=True)
            change = {**await s.get("config"), "goal": 500}
            self.assertEqual(await publish(s, change, 11), "pending")
            with self.assertRaises(ValueError):
                await publish(s, change, 11, approve=True)
            with self.assertRaises(ValueError):
                await publish(s, {**change, "goal": 600}, 12, approve=True)
            self.assertEqual(await publish(s, change, 12, approve=True), "saved")
            with self.assertRaises(ValueError):
                await publish(s, change, 13)
            self.assertEqual((await s.get("history", 2))["before"]["goal"], 30)

    async def test_social_and_staff(self):
        await self.act(2, "كلان", "الفريق")
        await self.act(3, "انضم", "الفريق")
        await self.act(2, "غادر")
        await self.act(2, "رفيق", "xo")
        self.assertIn("<@2>", await self.act(3, "رفيق", "xo"))
        self.assertIn("<@3>", await self.act(2, "نتيجة"))
        async with transaction(1, True) as s:
            self.assertEqual(await s.get("leader", "الفريق"), "3")
            self.assertEqual((await profile(s, 3))["clan"], "الفريق")
            self.assertTrue(await standings(s))
            self.assertEqual(await world(s), [])
            await shift(s, 3, "حضور", "")
            await shift(s, 3, "انصراف", "")
            self.assertFalse((await s.get("shift", 3))["active"])
            self.assertEqual((await experiment(s, "اختبار"))["label"], "اختبار")

    async def test_public_requires_consent_and_escapes(self):
        actor = NS(id=2)
        guild = NS(
            id=1, get_member=lambda _: actor, text_channels=[], roles=[], owner_id=2
        )
        app = web.Application()
        routes = web.RouteTableDef()
        register(routes, AsyncMock(return_value=({"id": "2"}, guild)), None, None)
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            response = await client.get("/api/guild/1/community-os")
            self.assertEqual(response.status, 200)
            self.assertEqual((await client.get("/u/1/2")).status, 404)
            await self.act(2, "نبذة", "<script>unsafe()</script>")
            await self.act(2, "اهتمام", "سري")
            await self.act(2, "نشر", "أوافق")
            body = await (await client.get("/u/1/2")).text()
            self.assertIn("&lt;script&gt;", body)
            self.assertNotIn("سري", body)
            self.assertEqual((await client.get("/u/2/2")).status, 404)
            await self.act(2, "انسني")
            self.assertEqual((await client.get("/u/1/2")).status, 404)

    async def test_replay_requires_player_and_finished_match(self):
        game = await create_session(
            guild_id=1, channel_id=44, players=[2, 3], game_key="xo"
        )
        key = game["id"]
        with self.assertRaises(ValueError):
            await self.act(2, "إعادة", str(key))
        for uid, index in [(2, 0), (3, 3), (2, 1), (3, 4), (2, 2)]:
            await apply_action(key, uid, {"index": index})
        with self.assertRaises(ValueError):
            await self.act(4, "إعادة", str(key))
        self.assertEqual(len((await self.act(2, "إعادة", str(key))).splitlines()), 5)

        from community_os.replay import open_replay

        interaction = NS(guild=NS(id=1), user=NS(id=2), followup=NS(send=AsyncMock()))
        await open_replay(interaction, str(key))
        result = interaction.followup.send.await_args.kwargs
        self.assertIn("❌", result["embed"].description)
        self.assertTrue(result["ephemeral"])
        self.assertEqual(len(result["view"].rows), 5)

    async def test_two_distinct_admins_and_scope(self):
        from community_os.approval import approve_bulk

        admins = {x: NS(id=x, guild_permissions=NS(administrator=True)) for x in (2, 3)}
        guild = NS(id=1, get_member=admins.get)
        i = NS(guild=guild, user=admins[2], channel=NS(id=42))
        async with transaction(1, True) as s:
            await s.put("config", 0, {**self.cfg, "dual": True})
        self.assertFalse(await approve_bulk(i, "massrole", 10))
        self.assertFalse(await approve_bulk(i, "massrole", 10))
        i.user = admins[3]
        self.assertFalse(await approve_bulk(i, "massrole", 11))
        admins[2].guild_permissions.administrator = False
        self.assertFalse(await approve_bulk(i, "massrole", 10))
        admins[2].guild_permissions.administrator = True
        self.assertTrue(await approve_bulk(i, "massrole", 10))
        self.assertFalse(await approve_bulk(i, "massrole", 10))

    async def test_scheduled_plan_and_prize_once(self):
        from community_os.plans import parse_plan, pay_prizes

        now = datetime(2026, 12, 14, 20, tzinfo=ADEN)
        text = parse_plan(
            "افتح بطولة إكس أو بكرة الساعة 9 مساءً، وخلي الجائزة 500 نقطة، وانشر إعلان في روم الفعاليات وجهز التسجيل",
            now,
        )
        self.assertEqual(
            text,
            f"جدولة {int(datetime(2026,12,15,21,tzinfo=ADEN).timestamp())} 500 إكس أو",
        )
        self.assertIsNone(parse_plan("افتح بطولة بكرة يمكن", now))
        tid = await database.create_tournament(1, 40, "test", 2, 3)
        for uid in (7, 8):
            await database.add_tournament_entry(tid, uid)
        await database.start_tournament_with_bracket(tid, [7, 8], [7, 8])
        async with transaction(1, True) as s:
            await s.put("prize", tid, 500)
            await pay_prizes(s)
            self.assertEqual(await s.get("prize", tid), 500)
        await database.record_tournament_bracket_result(1, tid, 1, 1, 7, "2-1", 3)
        async with transaction(1, True) as s:
            await pay_prizes(s)
            await pay_prizes(s)
            self.assertIsNone(await s.get("prize", tid))
            self.assertEqual((await metrics(s))["total"], 600)

    async def test_clan_roles_and_contributions(self):
        await self.act(2, "كلان", "برايم")
        await self.act(3, "انضم", "برايم")
        with self.assertRaises(ValueError):
            await self.act(3, "شعار", "P")
        await self.act(2, "نائب", "3")
        await self.act(3, "شعار", "P")
        self.assertIn("80", await self.act(3, "خزينة", "80"))
        with self.assertRaises(ValueError):
            await self.act(3, "خزينة", "21")

    async def test_panel_and_role_events(self):
        from community_os import CommunityOS
        from community_os.discord_ui import Panel

        self.assertEqual(len(Panel().children), 3)
        cog = CommunityOS(NS())
        guild = NS(id=1, get_channel=lambda _: None)
        event = NS(guild=guild, member=NS(id=2, roles=[]), new_level=5)
        await cog.on_lona_text_level_up(event)
        await cog.on_lona_text_level_up(event)
        async with transaction(1) as s:
            self.assertEqual((await metrics(s))["total"], 115)

    async def test_interviews_consent_and_reservation(self):
        from unittest.mock import patch
        from community_os.interviews import interview, ADEN
        from datetime import timedelta

        class Person:
            def __init__(self, uid):
                self.id = uid
                self.guild_permissions = NS(administrator=uid == 2)

        people = {uid: Person(uid) for uid in (2, 3, 4)}
        g = NS(
            id=1,
            me=Person(5),
            default_role=Person(6),
            get_member=people.get,
            create_voice_channel=AsyncMock(return_value=NS(id=44, mention="<#44>")),
        )
        i = NS(guild=g, user=people[2])
        slot = (datetime.now(ADEN) + timedelta(days=2)).isoformat()
        with (
            patch(
                "community_os.interviews.apps.get_community_application",
                AsyncMock(return_value=dict(user_id=3, status="pending")),
            ),
            patch(
                "community_os.interviews.apps.schedule_application_interview",
                AsyncMock(),
            ) as book,
        ):
            await interview(i, "عرض", "77 " + slot)
            i.user = people[4]
            with self.assertRaises(ValueError):
                await interview(i, "حجز", "77 1")
            i.user = people[3]
            await interview(i, "حجز", "77 1")
            with self.assertRaises(ValueError):
                await interview(i, "حجز", "77 1")
            book.assert_awaited_once()
            self.assertFalse(
                g.create_voice_channel.await_args.kwargs["overwrites"][
                    g.default_role
                ].view_channel
            )

    async def test_real_scheduler_and_opt_out(self):
        from community_os import CommunityOS

        g = NS(id=1)
        await CommunityOS(NS()).tick(g)
        await self.act(3, "نبذة", "سري")
        await self.act(3, "خصوصية", "نبذة")
        async with transaction(1) as s:
            self.assertEqual(await s.get("hidden", 3), ["bio"])
            self.assertTrue(await s.items("cup"))

    async def test_staged_mission_and_search(self):
        from community_os.insights import search, journey

        self.cfg = validate(
            {**self.cfg, "question": "لون السماء|لون الثلج", "answer": "أزرق|أبيض"}
        )
        self.assertIn("السماء", await self.act(2, "لغز"))
        self.assertIn("الثلج", await self.act(2, "لغز", "أزرق"))
        with self.assertRaises(ValueError):
            await self.act(2, "لغز", "خطأ")
        self.assertIn("حلّال", await self.act(2, "لغز", "أبيض"))
        guild = NS(id=1, members=[])
        actor = NS(id=2, guild_permissions=NS(administrator=True))
        async with transaction(1, True) as s:
            self.assertIn("اهتمام", await journey(s, guild, actor))
            self.assertTrue(await search(s, guild, actor, "xo"))
