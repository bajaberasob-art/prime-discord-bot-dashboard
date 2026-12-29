import asyncio
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, patch

import aiosqlite

from cogs import community_events as events
from prime_ai import agent_services as s
from prime_ai.errors import AccessDenied


class ServicesTests(unittest.IsolatedAsyncioTestCase):
    async def test_bracket_private_scoped_reauthorization(self):
        req = s.parse("اعرض لي شجرة مواجهات البطولة رقم ١٢")
        self.assertEqual(req, s.Request("bracket", (12,)))
        self.assertIsNone(s.parse("مواجهات البطولة 0"))
        self.assertIsNone(s.parse("مواجهات البطولة 7 واحذفها"))
        actor = N(id=9)
        cfg = {"agent": {"games": True}}
        cog = N(media=N(fresh=AsyncMock(return_value=(N(author=actor), cfg))))
        db = N(get_tournament_bracket=AsyncMock(return_value=[
            dict(round_number=1, match_number=2, player_one_id=9, player_two_id=8)]))
        service = s.Services(cog, db)
        channel = N(id=3, permissions_for=lambda _: N(view_channel=True, send_messages=True))
        it = N(user=actor, channel=channel, guild=N(id=88), followup=AsyncMock())
        policies = {}
        with patch("command_policy_service.get_command_policies", AsyncMock(return_value=policies)):
            self.assertIsNone(await service.execute(it, req, ()))
            for key in ("bracket", "tournament bracket"):
                policies.clear()
                policies[key] = {"enabled": False}
                with self.assertRaises(AccessDenied):
                    await service.execute(it, req, ())
            cfg["agent"]["games"] = False
            with self.assertRaises(s.Notice):
                await service.execute(it, req, ())
        db.get_tournament_bracket.assert_awaited_once_with(88, 12)
        self.assertTrue(it.followup.send.await_args.kwargs["ephemeral"])
        self.assertIn("#2", it.followup.send.await_args.kwargs["embed"].description)

    async def test_native_leaderboards(self):
        db = N(get_economy_leaderboard=AsyncMock(return_value=[dict(user_id=4, total=12500)]),
               get_tournament_scores=AsyncMock(return_value=[
                   dict(team_name="@everyone", points=6, wins=2, losses=1)]))
        service = s.Services(N(), db)
        guild = N(id=88, get_member=lambda uid: N(display_name="@here"))
        self.assertEqual(s.parse("ورني ترتيب فرق البطولات").kind, "standings")
        self.assertEqual(s.parse("مين أغنى أعضاء السيرفر؟").kind, "wealth")
        self.assertIsNone(s.parse("لا تعرض ترتيب الاقتصاد"))
        wealth = await service.report(guild, N(), "wealth")
        standings = await service.report(guild, N(), "standings")
        self.assertIn("12,500", wealth)
        self.assertIn("6 نقطة", standings)
        self.assertNotIn("@here", wealth)
        self.assertNotIn("@everyone", standings)
        db.get_economy_leaderboard.assert_awaited_once_with(88, 10)
        db.get_tournament_scores.assert_awaited_once_with(88, 10)

    async def test_competition_reports_use_original_reads_and_requester(self):
        service = s.Services(N(), N())
        self.assertEqual(s.parse("وريني آخر مبارياتي").kind, "matches")
        self.assertEqual(s.parse("وش ترتيب الموسم؟").kind, "season")
        self.assertIsNone(s.parse("وريني مباريات أحمد"))
        guild, member = N(id=100), N(id=101)
        with patch("prime_games.ranked.history", AsyncMock(return_value=[
                dict(id=3, game_key="retired", winner_id=101, result="win"),
                dict(id=4, game_key="xo", winner_id=None, result="draw")])) as history:
            text = await service.report(guild, member, "matches")
            self.assertIn("فوز", text)
            self.assertIn("تعادل", text)
            history.assert_awaited_once_with(100, 101)
        with patch("prime_games.ranked.standings", AsyncMock(return_value=[
                dict(user_id=101, rating=1501, tier="DIAMOND")])) as standings:
            text = await service.report(guild, member, "season")
            self.assertIn("1501", text)
            self.assertEqual(standings.await_args.args[0], 100)

    async def test_competition_reports_honor_policies_and_integration(self):
        actor = N(id=101)
        cfg = {"agent": {"games": True}}
        cog = N(media=N(fresh=AsyncMock(return_value=(N(author=actor), cfg))))
        service = s.Services(cog, N())
        channel = N(id=3, permissions_for=lambda _: N(view_channel=True, send_messages=True))
        for kind, name in [("matches", "game history"), ("wealth", "leaderboard"), ("standings", "standings"), ("season", "game season")]:
            with patch("command_policy_service.get_command_policies", AsyncMock(return_value={name: {"enabled": False}})):
                with self.assertRaises(AccessDenied):
                    await service.authorize(N(id=100), channel, actor.id, kind)
        cfg["agent"]["games"] = False
        with self.assertRaises(s.Notice):
            await service.authorize(N(id=100), channel, actor.id, "matches")

    def test_examples(self):
        for text, kind in [
            ("طلع لي التذاكر اللي محد استلمها", "tickets"),
            ("اعرض لي التقديمات المعلقة", "applications"),
            ("وش أكثر منتج انشرى بالمتجر؟", "sales"),
            ("منتجات المتجر", "products"), ("قائمة الألعاب", "games")]:
            self.assertEqual(s.parse(text).kind, kind)
        self.assertEqual(s.parse("شغّل مافيا لـ ١٠ أشخاص").args, ("مافيا", 10))
        self.assertEqual(s.parse("سلم جائزة الفعالية ٧ <@!123456789012345678>").args,
                         (7, 123456789012345678))
        self.assertEqual(s.parse("سوي فعالية ليلة التحدي | 2030-01-01 20:00 | منتج 12").args[1].utcoffset(),
                         timedelta(hours=3))

    def test_non_requests(self):
        for text in ("لا تشغل مافيا", "هل سلم جائزة الفعالية 1 <@123456789012345678>",
                     "قال شغل مافيا", "اقفل تذاكر", "سلم جائزة الفعالية 5 @everyone"):
            self.assertIsNone(s.parse(text))
        with self.assertRaises(s.Notice):
            s.parse("سو فعالية واربطها بجائزة من المتجر")

    def test_catalog(self):
        row = dict(name="مافيا", family="live", key="mafia", aliases=["mf"], enabled=True)
        self.assertEqual(s.resolve([row], "mf", 10), ("live", "mafia", "مافيا", 10))
        self.assertIsNone(s.resolve([row], "مافيا واحظر فلان", None))
        for rows, count in [([row], 4), ([row], 16), ([dict(row, enabled=False)], 10),
                            ([row, row], 7), ([dict(row, key="uno_visual")], 10)]:
            with self.assertRaises(s.Notice):
                s.resolve(rows, "مافيا", count)

    async def test_visible_unclaimed_only(self):
        g = N(id=1, get_channel=lambda i: N(id=i, permissions_for=lambda a:N(view_channel=i!=2)))
        community = N(_is_ticket_staff=lambda a, row:row["id"]!=3)
        rows = [dict(guild_id=1, id=i, status="open", channel_id=i) for i in range(1,7)]
        rows[3]["guild_id"]=2
        rows[4]["claimed_by"]=5
        rows[5]["status"]="closed"
        self.assertEqual(await s.tickets(g, N(), community, rows), ["#1 · <#1>"])

    async def test_review_filter(self):
        data = N(list_community_applications=AsyncMock(return_value=[
            dict(id=i, username="test", form_name="form") for i in range(1,4)]),
            get_community_application=AsyncMock(side_effect=[dict(status="pending"), dict(status="pending"), None]))
        checks = N(may_review_application=AsyncMock(side_effect=[True,False]))
        with patch.dict("sys.modules", community_applications_store=data, application_review_permissions=checks):
            self.assertEqual(await s.applications(N(id=1), N()), ["#1 · form · test"])

    async def test_bound_single_use(self):
        service = N(execute=AsyncMock(return_value="done"))
        view = s.Review(service, N(guild=N(id=1),channel=N(id=2),author=N(id=3)),s.Request("tickets"),())
        it = N(guild_id=1, channel_id=2, user=N(id=4), response=AsyncMock(), followup=AsyncMock(),message=AsyncMock())
        await view.respond(it)
        service.execute.assert_not_called()
        it.user.id = 3
        await asyncio.gather(view.respond(it), view.respond(it))
        service.execute.assert_awaited_once()
        self.assertTrue(it.followup.send.await_args.kwargs["ephemeral"])

    async def test_recheck_before_launch(self):
        games = N(launch_selected=AsyncMock())
        svc = s.Services(N(bot=N(get_cog=lambda name:games)),None)
        req = s.Request("game", ("مافيا", 10))
        it = N(guild=N(id=1), channel=N(id=2), user=N(id=3))
        svc.authorize = AsyncMock(side_effect=AccessDenied())
        selected = ("live","mafia","مافيا",10)
        with self.assertRaises(AccessDenied):
            await svc.execute(it,req,selected)
        svc.authorize = AsyncMock(return_value=it.user)
        svc.snapshot = AsyncMock(return_value=None)
        with self.assertRaises(s.Notice):
            await svc.execute(it,req,selected)
        games.launch_selected.assert_not_called()
        svc.snapshot.return_value = selected
        await svc.execute(it,req,selected)
        self.assertEqual(games.launch_selected.await_args.kwargs["capacity"],10)

    async def test_owner_and_dry_run(self):
        guild = N(id=1,owner_id=3,me=N(id=8))
        actor = N(id=4)
        channel = N(id=2,permissions_for=lambda a:N(view_channel=True,send_messages=True,manage_guild=True))
        svc = s.Services(N(media=N(fresh=AsyncMock(return_value=(N(author=actor),
                         {"safety":{"dry_run":True}})))),None)
        with self.assertRaises(AccessDenied):
            await svc.authorize(guild,channel,4,"award")
        with self.assertRaises(s.Notice):
            await svc.authorize(guild,channel,4,"game")


class Prizes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        def connect(factory=None):
            db = aiosqlite.connect(tmp.name+"/test.db")
            return db
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def rows(factory=None):
            async with connect() as db:
                db.row_factory = factory
                yield db
        self.connect = rows
        ctx = patch.object(events, "connect", rows)
        ctx.start()
        self.addCleanup(ctx.stop)
        await events.ensure_community_events_schema()
        async with rows() as db:
            await db.executescript("""
                CREATE TABLE profile_store_settings(settings_id,enabled);
                INSERT INTO profile_store_settings VALUES(1,1);
                CREATE TABLE profile_store_items(item_id INTEGER,name,currency,is_active,deleted_at,sort_order,stock_remaining,updated_at);
                INSERT INTO profile_store_items VALUES(1,'star','gem',1,NULL,0,1,NULL);
                CREATE TABLE user_profile_inventory(guild_id,user_id,item_id,currency,acquisition_source,
                    PRIMARY KEY(guild_id,user_id,item_id));
                CREATE TABLE profile_store_transactions(guild_id,item_id,transaction_type,delta);
                INSERT INTO profile_store_transactions VALUES(1,1,'purchase',-5),(2,1,'purchase',-15),
                    (1,1,'purchase',0),(1,1,'gem_adjustment',-1);
            """)
        when = datetime.now(timezone.utc)+timedelta(days=1)
        row = await events.create_event(1,"test","",when.isoformat(),"",0,3,prize=(1,"star"))
        self.eid = row["id"]
        await events.attach_event_message(1,self.eid,5,6)
        await events.toggle_event_rsvp(1,self.eid,7)
        self.expected = (1,"star","gem")

    async def start(self):
        async with self.connect() as db:
            await db.execute("UPDATE prime_community_events SET starts_at='2020-01-01T00:00:00+00:00'")
            await db.commit()

    async def test_sales(self):
        async with self.connect() as db:
            self.assertEqual(await s.store_rows(db,1,True), ["#1 · star · 1 عملية شراء"])
            self.assertEqual(await s.store_rows(db,3,True), [])
            self.assertEqual(await s.store_rows(db,1,False), ["#1 · star"])

    async def test_wrong_time_member_guild(self):
        with self.assertRaises(ValueError):
            await events.award_item(1,self.eid,7,3,self.expected)
        await self.start()
        for gid,uid in [(1,9),(2,7)]:
            with self.assertRaises(ValueError):
                await events.award_item(gid,self.eid,uid,3,self.expected)
        with self.assertRaises(ValueError):
            await events.payout_event_rewards(1,self.eid,10,3)

    async def test_exactly_once(self):
        await self.start()
        results = await asyncio.gather(*(events.award_item(1,self.eid,7,3,self.expected)
                                       for _ in range(2)),return_exceptions=True)
        self.assertEqual(results.count(None),1)
        self.assertEqual(sum(isinstance(x,ValueError) for x in results),1)
        async with self.connect() as db:
            self.assertEqual(await db.execute_fetchall("SELECT stock_remaining FROM profile_store_items"), [(0,)])
            self.assertEqual(await s.store_rows(db, 1, False), ["#1 · star · نفدت الكمية"])
            self.assertEqual(await db.execute_fetchall("SELECT * FROM user_profile_inventory"),[(1,7,1,"gem","event")])
        self.assertEqual((await events.get_event(1,self.eid))["status"],"completed")

    async def test_rollback_and_ownership(self):
        await self.start()
        async with self.connect() as db:
            await db.execute("INSERT INTO user_profile_inventory VALUES(1,7,1,'gem','purchase')")
            await db.commit()
        with self.assertRaises(ValueError):
            await events.award_item(1,self.eid,7,3,self.expected)
        self.assertEqual((await events.get_event(1,self.eid))["status"],"scheduled")

        async with self.connect() as db:
            self.assertEqual(await db.execute_fetchall("SELECT stock_remaining FROM profile_store_items"), [(1,)])

    async def test_cancelled(self):
        await self.start()
        await events.cancel_event(1,self.eid)
        with self.assertRaises(ValueError):
            await events.award_item(1,self.eid,7,3,self.expected)
