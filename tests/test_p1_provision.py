import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord
import database
import profile_store_db
from prime_ai import agent_dashboard, agent_schedule, local_drafts, provision
from prime_ai.agent_services import parse, Review
from prime_ai.errors import AccessDenied

ID = 123456789012345678


class LocalOptions(unittest.IsolatedAsyncioTestCase):
    def test_service_options(self):
        from prime_ai.agent_actions import explicit_action
        for verb in ("اطرد", "احظر", "تايم اوت"):
            duration = " ٣ دقائق" if verb == "تايم اوت" else ""
            step = explicit_action(f"{verb} <@{ID}>{duration} بسبب «سبب موثق»", 1)
            self.assertEqual(step["arguments"]["reason"], "سبب موثق")
        self.assertEqual(parse(f"محفظة <@{ID}>").kind, "member_wallet")
        self.assertEqual(parse(f"بطاقة بروفايل <@{ID}>").kind, "profile_card")
        event = parse("سوي فعالية تحدي | 2030-04-25 20:00 | منتج 12 | وصف | القاعة | ٢٥")
        self.assertEqual(event.args[3:], ("وصف", "القاعة", 25))

    def test_fields(self):
        examples = [
            ("افتح بطولة «الربيع» السعة ٤٨", {"max_players": 48}),
            ("افتح سكريم «ليلة» «لعبة» المقاعد ٣٢ الفريق ٤", {"team_size": 4, "max_slots": 32}),
            ("جولة اعلام مع البوت عدد ٣ مستوى صعب", {"level": "hard", "count": 3}),
            ("ارسم صورة «بحر» ابعاد 16:9 عدد ٢", {"count": 2, "aspect_ratio": "16:9"}),
            (f"تحدي تنافسي ضد <@{ID}> لعبة نرد", {"game_key": "dice"}),
            (f"xo ضد <@{ID}> نمط كبير", {"mode": "grand"}),
            ("دليل الاوامر «الإدارة»", {"category": "الإدارة"}),
            (f"احفظ في ذاكرة السيرفر «نص» نوع قرار اهمية ٤ ايام ٣٠ قناة <#{ID}>",
             {"scope": "CHANNEL", "memory_type": "DECISION", "importance": 4, "expires_in_days": 30}),
            ("الغ الاشتراك AB-123 بسبب «طلب المستخدم»", {"reason": "طلب المستخدم"}),
        ]
        for text, values in examples:
            with self.subTest(text=text):
                self.assertLessEqual(values.items(), dict(parse(text).args).items())

    def test_malformed(self):
        for text in ("افتح بطولة «اسم» السعة ١٠١", "افتح بطولة «اسم» السعة ٥ السعة ٦",
                     "ارسم صورة «بحر» عدد ٣", "افتح سكريم «أ» «ب» المقاعد 0",
                     f"احفظ في ذاكرة السيرفر «نص» قناة <#{ID}> رتبة <@&{ID}>"):
            self.assertIsNone(parse(text))

    async def test_application_first_response_and_binding(self):
        req = parse(f"سوي استمارة تقديم «مراقب» «فريق» <#{ID}> انتظار ٢٤ رتبة <@&{ID}>")
        message = NS(guild=NS(id=1), channel=NS(id=2), author=NS(id=3))
        review = Review(NS(), message, req, ())
        review.deliver = AsyncMock()
        it = NS(guild_id=1, guild=message.guild, channel_id=2, user=message.author,
                response=AsyncMock(), edit_original_response=AsyncMock())
        await review.respond(it)
        it.response.defer.assert_not_called()
        modal = it.response.send_modal.await_args.args[0]
        self.assertEqual((modal.cooldown_hours, modal.accepted_role_id), (24, ID))
        it.user = NS(id=9)
        await modal.on_submit(it)
        review.deliver.assert_not_awaited()
        it.user = message.author
        await modal.on_submit(it)
        await modal.on_submit(it)
        review.deliver.assert_awaited_once_with(it, form=modal)

    def test_join_conditions(self):
        prompt = "عند انضمام عضو عمر حسابه ٧ ايام وعدد الاعضاء اقل من ٥٠ ارسل هنا «هلا ٧»"
        job = agent_schedule.parse(local_drafts.schedule(prompt), prompt, 1, 100, allow_events=True)
        self.assertEqual(job["text"], "هلا ٧")
        now = datetime.now(timezone.utc)
        m = NS(guild=NS(member_count=49), created_at=now-timedelta(days=7), joined_at=now)
        self.assertTrue(agent_schedule.matches_join(job, m))
        m.guild.member_count = 50
        self.assertFalse(agent_schedule.matches_join(job, m))
        m.guild.member_count = 49
        m.created_at += timedelta(seconds=1)
        self.assertFalse(agent_schedule.matches_join(job, m))
        self.assertIn("50", agent_schedule.describe(job))

    def test_dashboard_join(self):
        body = dict(kind="join", when="", repeat="event", text="هلا", age_days=7, above=30)
        self.assertEqual(agent_dashboard.job_from_form(NS(id=1), 2, NS(id=3), body, 12)["above"], 30)
        for invalid in (dict(below=10), dict(above=True), dict(age_days=-1)):
            with self.assertRaises(agent_schedule.Notice):
                agent_dashboard.job_from_form(NS(id=1), 2, NS(id=3), body | invalid, 12)


class Provision(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(database, "DB_NAME", tmp.name+"/isolated.db")
        db.start()
        self.addCleanup(db.stop)
        await database.init_db()
        await profile_store_db.ensure_profile_store_schema()
        self.service = NS(db=database, cog=NS(bot=NS(owner_id=ID, get_cog=lambda name: True),
                                              _take_action_rate_limits=AsyncMock(return_value=0)))
        self.actor = NS(id=ID, guild_permissions=discord.Permissions.all())
        self.guild = NS(id=1, owner_id=ID, me=NS(id=5, top_role=3))
        self.channel = Mock(spec=discord.TextChannel, id=2, category_id=None)
        self.channel.permissions_for.return_value = discord.Permissions.all()
        self.it = NS(guild=self.guild, channel=self.channel)
        self.cfg = {"safety": {}}

    async def snapshot(self, req):
        return await provision.snapshot(self.service, self.guild, self.channel, self.actor, req, self.cfg)

    async def execute(self, req, snapshot):
        with patch("prime_ai_service.record_audit", new=AsyncMock()):
            return await provision.execute(self.service, self.it, self.actor, req, snapshot, self.cfg)

    async def test_draft_permission_and_storage(self):
        req = parse("سوي مسودة منتج شارة «مميز» prime-star بسعر ٥٠")
        expected = await self.snapshot(req)
        with patch("profile_store_admin.can_manage_catalog", return_value=False):
            with self.assertRaises(AccessDenied):
                await self.execute(req, expected)
        await self.execute(req, expected)
        async with database.connect() as db:
            cur = await db.execute("SELECT price,is_active,created_by FROM profile_store_items WHERE slug='prime-star'")
            self.assertEqual(tuple(await cur.fetchone()), (50, 0, ID))

    async def test_draft_undo_is_scoped_and_once(self):
        from profile_store_admin import review_p1_draft
        req = parse("سوي مسودة منتج شارة «تجربة» p1-test بسعر ٣٠")
        await self.execute(req, await self.snapshot(req))
        async with database.connect() as db:
            cur = await db.execute("SELECT item_id FROM profile_store_items WHERE slug='p1-test'")
            item = (await cur.fetchone())[0]
        undo = parse(f"تراجع عن مسودة المنتج #{item}")
        snapshot = await self.snapshot(undo)
        for gid, uid in [(3, ID), (1, ID+1)]:
            with self.assertRaises(ValueError):
                await review_p1_draft(gid, uid, item)
        with self.assertRaises(ValueError):
            await review_p1_draft(1, ID, item, expected=snapshot | {"price": 31})
        await self.execute(undo, snapshot)
        with self.assertRaises(ValueError):
            await self.snapshot(undo)

    async def test_shared_price_sale_and_scoped_undo(self):
        from prime_ai import catalog_prices as prices
        from prime_ai.agent_services import Notice
        from profile_store_admin import insert_catalog_item
        row = await insert_catalog_item(dict(slug="p1-price", name="سطوع", item_type="card_color",
                                             price=500, is_active=True), guild_id=1, actor_id=ID)
        item = row["item_id"]
        self.guild.default_role = NS(id=1)
        req = parse(f"عدل سعر المنتج #{item} إلى ٤٠٠")
        with self.assertRaises(Notice):
            await self.snapshot(req)
        self.channel.permissions_for.return_value = discord.Permissions.none()
        offered = await self.snapshot(req)
        self.assertIn("500", provision.preview(req, offered))
        await self.execute(req, offered)
        promo = parse(f"عرض للمنتج {item} بسعر ١٥٠ من 2090-10-01 15:00 إلى 2090-10-02 15:00")
        expected = await self.snapshot(promo)
        self.assertEqual(expected["before"]["price"], 400)
        self.assertEqual(expected["after"]["sale_starts_at"], "2090-10-01T12:00:00Z")
        await self.execute(promo, expected)
        undo = parse(f"تراجع عن تسعير المنتج {item}")
        for gid, uid in [(2, ID), (1, ID+1)]:
            with self.assertRaises(Notice):
                await prices.review(gid, uid, undo)
        stale = await self.snapshot(undo)
        end = parse(f"ألغ عرض المنتج {item}")
        await self.execute(end, await self.snapshot(end))
        with self.assertRaises(Notice):
            await prices.review(1, ID, undo, expected=stale)
        await self.execute(undo, await self.snapshot(undo))
        with self.assertRaises(Notice):
            await self.snapshot(undo)
        self.assertEqual((await self.snapshot(end))["before"]["sale_price"], 150)
        with self.assertRaises(ValueError):
            await self.snapshot(parse(f"غير سعر المنتج {item} الى ١٠٠"))

    async def test_channel_undo_is_private_and_single_use(self):
        from prime_ai import rename_history
        import prime_ai_runtime as runtime
        from prime_ai.agent_services import Notice, VerifySlash
        req = parse(f"تراجع عن تغيير اسم القناة <#{ID}>")
        target = NS(id=ID, guild=self.guild, name="new", permissions_for=lambda _: discord.Permissions.all())
        self.guild.fetch_channel = AsyncMock(return_value=target)
        self.guild.get_channel = lambda _: target
        await rename_history.record(1, ID, 2, ID, "old", "new")
        with patch.object(runtime, "validate_action_policy", AsyncMock()), patch.object(runtime, "execute_tool",
                AsyncMock(return_value=f"renamed_channel_id={ID}")) as run:
            with self.assertRaises(Notice):
                await rename_history.review(None, self.guild, NS(id=3), self.actor, ID, {})
            state = await self.snapshot(req)
            modal = VerifySlash(NS(req=req, snapshot=state), "استرجاع")
            self.assertIn("old", modal.children[0].content)
            target.name = "different"
            with self.assertRaises(AccessDenied):
                await self.execute(req, state)
            run.assert_not_awaited()
            target.name = "new"
            await self.execute(req, state)
            with self.assertRaises(AccessDenied):
                await rename_history.restore(None, self.guild, self.channel, self.actor, state)
            run.assert_awaited_once()
            self.assertEqual(run.await_args.kwargs["restore_name_from"], "new")

    async def test_global_catalog_publish_stock_and_visibility(self):
        from prime_ai.agent_services import Notice
        from profile_store_admin import insert_catalog_item
        from profile_store_public import _purchase_item, StoreActionError
        import asyncio
        self.guild.default_role = NS(id=1)
        row = await insert_catalog_item(dict(slug="a1-test", name="اللون", item_type="card_color",
                                             price=0, is_active=False), guild_id=1, actor_id=ID)
        item = row["item_id"]
        req = parse(f"انشر المنتج {item}")
        with self.assertRaises(Notice):
            await self.snapshot(req)
        self.channel.permissions_for.return_value = discord.Permissions.none()
        stale = await self.snapshot(req)
        for text in (f"غير سعر المنتج {item} إلى ١٠", f"تراجع عن تسعير المنتج {item}",
                     f"غير اسم المنتج {item} إلى «أزرق A1»", f"غير وصف المنتج {item} «إصدار محدود»",
                     f"حدد مخزون المنتج {item} إلى ١", f"ميّز المنتج {item}"):
            change = parse(text)
            await self.execute(change, await self.snapshot(change))
        with self.assertRaises(Notice):
            await self.execute(req, stale)
        await self.execute(req, await self.snapshot(req))
        info = parse(f"مخزون المنتج {item}")
        current = await self.snapshot(info)
        self.assertEqual(current["item"]["is_featured"], 1)
        self.assertEqual(current["item"]["stock_remaining"], 1)
        self.assertIn("أزرق A1", await self.execute(info, current))
        stock = parse(f"غير مخزون المنتج {item} إلى ٢")
        stale_stock = await self.snapshot(stock)
        purchases = await asyncio.gather(*(_purchase_item(dict(guild_id=g, user_id=ID), item)
                                             for g in (1, 2)), return_exceptions=True)
        self.assertEqual(sum(isinstance(r, dict) for r in purchases), 1)
        self.assertEqual([e.code for e in purchases if isinstance(e, StoreActionError)], ["out_of_stock"])
        with self.assertRaises(Notice):
            await self.execute(stock, stale_stock)
        self.assertEqual((await self.snapshot(info))["item"]["stock_remaining"], 0)
        await profile_store_db.ensure_profile_store_schema()
        self.assertEqual((await self.snapshot(info))["item"]["stock_remaining"], 0)
        for text in (f"اضبط مخزون المنتج {item} غير محدود", f"ألغ تمييز المنتج {item}", f"اخف المنتج {item}"):
            req = parse(text)
            await self.execute(req, await self.snapshot(req))
        current = (await self.snapshot(info))["item"]
        self.assertIsNone(current["stock_remaining"])
        self.assertEqual(current["is_featured"], 0)
        self.assertEqual(current["is_active"], 0)
        async with database.connect() as db:
            self.assertEqual(await db.execute_fetchall("SELECT COUNT(*) FROM user_profile_inventory WHERE item_id=?", (item,)), [(1,)])

    async def test_publish_needs_real_asset_and_global_permission(self):
        from prime_ai.agent_services import Notice
        from profile_store_admin import insert_catalog_item
        self.guild.default_role = NS(id=1)
        self.channel.permissions_for.return_value = discord.Permissions.none()
        row = await insert_catalog_item(dict(slug="a1-image", name="ملف", item_type="background",
                                             price=20, is_active=False), guild_id=1, actor_id=ID)
        req = parse(f"انشر المنتج {row['item_id']}")
        with self.assertRaises(Notice):
            await self.snapshot(req)
        with patch("profile_store_admin.can_manage_catalog", return_value=False):
            with self.assertRaises(AccessDenied):
                await self.snapshot(req)

    async def test_panel_with_a_separate_category_rechecks_protection(self):
        role = Mock(spec=discord.Role, id=ID, permissions=discord.Permissions.none(), managed=False)
        role.is_default.return_value = False
        role.__ge__ = Mock(return_value=False)
        self.guild.get_role = lambda _: role
        parent = Mock(spec=discord.CategoryChannel, id=ID+1, guild=self.guild)
        parent.permissions_for.return_value = discord.Permissions.all()
        self.guild.get_channel = lambda cid: parent if cid == parent.id else None
        prompt = f"سوي لوحة تذاكر «دعم، شكاوى» لرتبة <@&{ID}> تحت قسم "
        req = parse(prompt + str(parent.id))
        self.assertEqual(req.args, parse(prompt + f"<#{parent.id}>").args)
        self.assertIn(str(parent.id), provision.preview(req))
        expected = await self.snapshot(req)
        self.assertEqual([c["category_id"] for c in expected], [str(parent.id)] * 2)
        self.cfg["safety"]["protected_channel_ids"] = [str(parent.id)]
        with self.assertRaises(AccessDenied):
            await self.execute(req, expected)
        self.channel.send.assert_not_called()

    async def test_panel_and_undo(self):
        class Role:
            id = ID
            permissions = discord.Permissions.none()
            managed = False
            def is_default(self):
                return False
            def __ge__(self, other):
                return False

        self.guild.get_role = lambda rid: Role()
        req = parse(f"سوي لوحة تذاكر «شكاوى، دعم» لرتبة <@&{ID}>")
        expected = await self.snapshot(req)
        sent = NS(id=ID, edited_at=None, content="", author=self.guild.me, delete=AsyncMock(),
                  embeds=[NS(title="مركز التذاكر · A1")])
        self.channel.send = AsyncMock(return_value=sent)
        self.channel.fetch_message = AsyncMock(return_value=sent)
        self.channel.get_partial_message.return_value = sent
        with patch.object(database, "save_ticket_panel", side_effect=ValueError):
            with self.assertRaises(ValueError):
                await self.execute(req, expected)
            sent.delete.assert_awaited_once()
        await self.execute(req, expected)
        self.assertEqual(len((await database.get_ticket_panels())[0]["categories"]), 2)
        undo = parse(f"تراجع عن لوحة التذاكر {ID}")
        previous = await self.snapshot(undo)
        sent.edited_at = datetime.now(timezone.utc)
        with self.assertRaises(AccessDenied):
            await self.execute(undo, previous)
        sent.edited_at = None
        await self.execute(undo, previous)
        self.assertEqual(await database.get_ticket_panels(), [])


class SensitiveOptions(unittest.IsolatedAsyncioTestCase):
    def test_distinct_write_variants(self):
        from prime_ai.agent_services import READS, Notice
        for text in ("عدل اعدادات الاشتراك الخبرة تفعيل الاشعارات تعطيل الجديد ١٠ التجديد ٢٠",
                     "عدل قالب الاشتراك renewal «تجديد»", f"عدل نقاط الفعاليات <@{ID}> -5",
                     f"وزع رتبة <@&{ID}> لحاملي رتبة <@&{ID+1}>", "انشر اعلان للجميع «صيانة» «غدا»"):
            with self.subTest(text=text):
                req = parse(text)
                self.assertTrue(req.kind.startswith("edit:"))
                self.assertNotIn(req.kind, READS)
        self.assertIn(parse("اعدادات الاشتراك").kind, READS)
        with self.assertRaises(Notice):
            parse("عدل اعدادات الاشتراك الجديد 100001")

    async def test_write_cannot_use_read_path(self):
        from prime_ai.slash_targets import resolve
        req = parse("عدل اعدادات الاشتراك الجديد ٢٠")
        it = NS(guild=NS(owner_id=1), channel=NS())
        with self.assertRaises(AccessDenied):
            await resolve(None, it, NS(id=1), "subscription settings", req.args, {})
        with self.assertRaises(AccessDenied):
            await resolve(None, it, NS(id=2), "subscription settings", req.args, {}, edit=True)

    async def test_attachment_binding(self):
        from prime_ai import slash_edits, agent_services as services
        for text in (f"غير أيقونة رتبة <@&{ID}>", "ارسم صورة «بحر»", "اسال الذكاء «وش ظاهر؟»"):
            self.assertIsNone(slash_edits.attached(text, services.norm, services.PHRASES))
            self.assertTrue(slash_edits.attached(text+" بالمرفق", services.norm, services.PHRASES))
        actor = NS(id=1)
        file = NS(id=9, content_type="image/png", size=123)
        msg = NS(author=actor, attachments=[file], edited_at=None)
        channel = NS(permissions_for=lambda x: discord.Permissions.all(), fetch_message=AsyncMock(return_value=msg))
        self.assertIs(await slash_edits.attachment(channel, actor, "imagine", (1, 9), {}), file)
        with self.assertRaises(AccessDenied):
            await slash_edits.attachment(channel, actor, "imagine", (1, 8), {})
        msg.edited_at = True
        with self.assertRaises(AccessDenied):
            await slash_edits.attachment(channel, actor, "imagine", (1, 9), {})
