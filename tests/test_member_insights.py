import asyncio, tempfile, unittest
from types import SimpleNamespace as NS
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch
import database as db
import community_applications_store as apps
from community_os.store import install, transaction
from community_os.choices import settle, rewards, browse, manage
from community_os.automation import DEFAULT
from prime_games.engine import ensure_game_schema
from member_insights import activity, statement, assets_view, PersonalView, reset_hint
from request_navigation import RequestActions, RequestPicker


class MemberTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.enterContext(patch.object(db, "DB_NAME", self.tmp.name + "/test.db"))
        await db.init_db()
        await install()
        self.i = NS(
            guild_id=1,
            guild=NS(id=1),
            user=NS(id=2),
            channel_id=5,
            response=AsyncMock(),
            followup=AsyncMock(),
            client=Mock(),
        )
        self.cfg = dict(DEFAULT, enabled=True, reward=5)
        async with transaction(1, True) as s:
            await s.put("config", 0, self.cfg)

    async def test_wallet(self):
        results = await asyncio.gather(
            *(db.claim_work_reward(1, 2, 100) for n in range(3))
        )
        self.assertEqual(results.count(0), 1)
        self.assertEqual(await db.claim_work_reward(3, 2, 200), 0)
        now = datetime.now(timezone.utc)
        await db.claim_scaled_daily_reward(2, 1, str(now.date()), 30, 1.0)
        self.assertTrue(await db.move_balance(2, 1, 10, "balance", "bank"))
        self.assertTrue(await db.transfer_balance(1, 2, 4, 5))
        card = await statement(1, 2, 7)
        for text in ("+100", "+30", "-10", "-5"):
            self.assertIn(text, card.description)
        self.assertNotIn("+200", card.description)
        self.assertIn("+5", (await statement(1, 4, 30)).description)
        self.assertIn("التالي", reset_hint(now.date(), now))
        self.assertEqual(2, len(PersonalView(2, 1, "wallet").children))

    async def test_activity(self):
        async with db.connect() as con:
            await con.execute(
                "INSERT INTO level_xp_daily VALUES (1,2,date('now'),30,12),(1,2,date('now','-7 days'),3,4),(2,2,date('now'),400,500)"
            )
            await con.commit()
        card = await activity(1, 2, 7)
        self.assertIn("42", card.description)
        self.assertIn("+35", card.fields[2].value)

    async def test_private(self):
        i = self.i
        i.user.id = 3
        await PersonalView(2, 1, "wallet").children[0].callback(i)
        self.assertTrue(i.response.send_message.call_args.kwargs["ephemeral"])
        i.response.defer.assert_not_awaited()
        actions = RequestActions(
            2, 1, dict(id=1, status="pending"), [dict(kind="request", id=8)]
        )
        await actions.children[0].callback(i)
        i.response.send_modal.assert_not_awaited()
        self.assertEqual(
            len(RequestPicker(2, 1, [dict(id=1, form_name="test")]).children), 1
        )

    async def test_reply_race(self):
        await apps.ensure_community_application_schema()
        form = await apps.create_application_form(
            guild_id=1,
            name="الإدارة",
            description="التسجيل",
            review_channel_id=800,
            accepted_role_id=900,
            cooldown_hours=0,
            questions=[
                dict(key="experience", label="خبرة", style="short", required=True)
            ],
            created_by=100,
        )
        key = (
            await apps.submit_community_application(
                1, form["id"], 2, "member", {"experience": "خبرة"}
            )
        )["id"]
        await apps.add_application_message(1, key, 9, "request", "سؤال")
        prompt = (await apps.list_application_messages(1, key, user_id=2))[0]["id"]
        self.assertFalse(
            await apps.add_application_message(
                1, key, 3, "reply", "رد", prompt_id=prompt
            )
        )
        self.assertTrue(
            await apps.add_application_message(
                1, key, 2, "reply", "رد", prompt_id=prompt
            )
        )
        await apps.add_application_message(1, key, 9, "request", "جديد")
        self.assertFalse(
            await apps.add_application_message(
                1, key, 2, "reply", "قديم", prompt_id=prompt
            )
        )

    async def test_claim(self):
        await ensure_game_schema()
        async with db.connect() as con:
            await con.execute(
                "INSERT INTO level_xp_daily VALUES (1,2,date('now'),30,12)"
            )
            await con.commit()
        season = datetime.now(timezone.utc).strftime("%Y-%m")
        self.assertIn("view", await rewards(self.i, self.cfg))
        with self.assertRaises(ValueError):
            await settle(1, 2, "استلام", "1", (season, 6), "")
        await settle(1, 2, "استلام", "1", (season, 5), "")
        self.assertFalse(await rewards(self.i, self.cfg))
        with self.assertRaises(ValueError):
            await settle(1, 2, "استلام", "1", (season, 5), "")

    async def test_sale(self):
        item = dict(name="شارة", owner="3", price=50)
        async with transaction(1, True) as s:
            await s.put("item", 7, item)
        with patch("community_os.discord_ui.check", new=AsyncMock()):
            await browse(self.i, True)
            self.assertEqual(
                "7",
                self.i.followup.send.call_args.kwargs["view"]
                .children[0]
                .options[0]
                .value,
            )
        self.assertEqual(2, len(manage(self.i, "7", item).children))
        await db.claim_work_reward(1, 2, 100)
        before = (await db.get_or_create_user(2, 1))["balance"]
        with self.assertRaises(ValueError):
            await settle(1, 2, "شراء", "7", dict(item, owner="5"), 50)
        with self.assertRaises(ValueError):
            await settle(1, 2, "شراء", "7", dict(item, price=10), 10)
        results = await asyncio.gather(
            *(settle(1, 2, "شراء", "7", item, 50) for n in range(2)),
            return_exceptions=True,
        )
        self.assertEqual(sum(isinstance(x, ValueError) for x in results), 1)
        self.assertEqual((await db.get_or_create_user(2, 1))["balance"], before - 50)
        await settle(1, 2, "هدية", "7", dict(item, owner="2", price=0), 6)
        async with transaction(1) as s:
            self.assertEqual((await s.get("item", 7))["owner"], "6")

    async def test_formats(self):
        asset = Mock()
        asset.is_animated.return_value = False
        self.assertEqual(
            [b.label for b in assets_view(asset).children], ["PNG", "WEBP"]
        )
        asset.is_animated.return_value = True
        self.assertEqual(assets_view(asset).children[-1].label, "GIF")

    async def test_directory(self):
        from guild_directory import page, Directory

        guild = NS(
            roles=[
                NS(
                    id=n,
                    name=f"Role{n}",
                    is_default=lambda: False,
                    position=n,
                    mention=f"<@&{n}>",
                    members=[],
                )
                for n in range(188)
            ]
        )
        body, index, last = page(guild, "roles", "", 500)
        self.assertEqual((index, last), (12, 12))
        self.assertIn("<@&0>", body)
        view = Directory(1, 2, "roles", index, last)
        self.assertTrue(view.next_page.disabled)
        self.assertIn("<@&157>", page(guild, "roles", "role157")[0])
        self.assertIn("لا توجد", page(guild, "roles", "missing")[0])
