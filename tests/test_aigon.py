import asyncio
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch, MagicMock

import database
import discord
from aigon import COLORS, store
from aigon.market import Market, personal_data, check_role
from aigon.panel import Panel
from aigon.store import ShopError
from cogs.utilities import aigon_alias


class MarketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", folder.name + "/db"))
        await database.init_db()
        await store.initialize()
        self.items = store.defaults()
        self.items["1"]["price"] = 40
        await store.save(10,20,0,self.items,panel=(50,60))
        await database.get_or_create_user(30,10)
        self.member = NS(id=30, bot=False, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock())
        self.guild = NS(id=10, roles=[], channels=[], get_role=lambda _:None,
                        me=NS(guild_permissions=discord.Permissions.all()),
                        fetch_member=AsyncMock(return_value=self.member),
                        create_role=AsyncMock(return_value=NS(id=91)))
        self.member.guild = self.guild

    async def balance(self):
        return (await database.get_or_create_user(30,10))["balance"]

    async def test_palette_and_shortcuts(self):
        self.assertEqual(len(set(COLORS)),90)
        self.assertEqual(personal_data("gold","١"),("gold",0xFFDF00))
        self.assertTrue(Panel().is_persistent())
        self.assertEqual(aigon_alias("G <@123456789012345678> ٢k AG"),("pay","<@123456789012345678> 2000"))
        self.assertIsNone(aigon_alias("G @everyone 100"))
        self.assertIsNone(aigon_alias("GR <@123456789012345678> -٥"))

    async def test_personal_product_opens_modal_without_preceding_defer_or_database(self):
        from aigon.panel import Product, Pick
        from interaction_runtime import _callback_manages_response
        response = NS(send_modal=AsyncMock(), defer=AsyncMock())
        interaction = NS(user=NS(id=30), guild=self.guild, guild_id=10, response=response)
        view = Product(interaction, 60, "personal")
        self.assertTrue(_callback_manages_response(view.purchase.callback))
        with patch("aigon.panel.store.inventory", AsyncMock(side_effect=AssertionError("DB before modal"))):
            await view.purchase.callback(interaction)
        response.defer.assert_not_awaited()
        response.send_modal.assert_awaited_once()
        self.assertIsInstance(response.send_modal.await_args.args[0], Pick)

    async def test_replacement_button_and_private_cancellation(self):
        from aigon.panel import ConfirmReplacement
        response = NS(send_modal=AsyncMock(), edit_message=AsyncMock())
        owner = NS(guild_id=10, channel_id=50, user=self.member, message=NS(id=60), response=response)
        await Panel().replace_personal.callback(owner)
        modal = response.send_modal.await_args.args[0]
        self.assertTrue(modal.replacing)
        self.assertEqual(modal.panel_id, 60)
        prompt = ConfirmReplacement(owner, 60, 42, 2, "Updated", "2")
        with patch("aigon.panel.reply", AsyncMock()) as reply:
            await prompt.confirm.callback(NS(guild_id=10, channel_id=50, user=NS(id=31)))
            reply.assert_awaited_once()
            self.assertFalse(prompt.used)
            await prompt.cancel.callback(owner)
            self.assertTrue(prompt.used)
            await prompt.confirm.callback(owner)
            self.assertEqual(reply.await_count, 2)
        response.edit_message.assert_awaited_once()
        self.guild.create_role.assert_not_awaited()

    async def test_regular_product_acknowledges_before_quote(self):
        from aigon.panel import Product
        response = NS(send_modal=AsyncMock(), defer=AsyncMock())
        interaction = NS(user=NS(id=30), guild=self.guild, guild_id=10, response=response)
        view = Product(interaction, 60, "1")
        async def quote(*args):
            response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        with patch("aigon.panel.offer", AsyncMock(side_effect=quote)) as offer:
            await view.purchase.callback(interaction)
            offer.assert_awaited_once_with(interaction, 60, "1")

    async def test_paid_and_owned(self):
        await Market().checkout(self.guild,30,7,"1",1,40)
        self.assertEqual(await self.balance(),60)
        self.assertEqual(self.guild.create_role.await_args.kwargs["colour"].value,0xFFDF00)
        await store.initialize()
        self.assertEqual(await store.quote(10,30,"1",1),0)
        self.assertEqual(await store.inventory(10,30),["1"])
        self.assertEqual(await store.inventory(11,30),[])

    async def test_checkout_checkpoints_before_discord_delivery_and_after_settle(self):
        snapshots=[]
        async def persist():
            async with database.connect() as db:
                rows=await db.execute_fetchall("SELECT state FROM aigon_orders WHERE id=7")
                snapshots.append(rows[0][0])
        async def deliver(*args,**kwargs):
            self.assertEqual(snapshots,["sending"])
        self.member.add_roles.side_effect=deliver
        result=await Market(persist=persist).checkout(self.guild,30,7,"1",1,40)
        self.assertIn("تم التسليم",result)
        self.assertEqual(snapshots,["sending","complete"])

    async def test_failed_durable_checkpoint_prevents_discord_delivery(self):
        persist=AsyncMock(side_effect=RuntimeError("snapshot unavailable"))
        with self.assertRaises(RuntimeError):
            await Market(persist=persist).checkout(self.guild,30,7,"1",1,40)
        self.member.add_roles.assert_not_awaited()
        self.assertEqual(await self.balance(),100)
        self.assertEqual(await store.inventory(10,30),[])

    async def test_duplicate_and_refund(self):
        results = await asyncio.gather(*(store.reserve(i,10,30,"1",1,40) for i in (7,8)),return_exceptions=True)
        self.assertEqual(results.count(None),1)
        self.assertEqual(await self.balance(),60)
        for i in (7,8,7,8):
            await store.settle(i,False)
        self.assertEqual(await self.balance(),100)

    async def test_level_rechecked(self):
        self.items["1"].update(level=8,track="voice")
        await store.save(10,20,1,self.items)
        with self.assertRaises(ShopError):
            await store.quote(10,30,"1",2)
        async with database.connect() as db:
            await db.execute("INSERT INTO user_levels(guild_id,user_id,text_level,voice_level) VALUES(10,30,1,8)")
            await db.commit()
        self.assertEqual(await store.quote(10,30,"1",2),40)
        self.items["1"]["waive"] = True
        await store.save(10,20,2,self.items)
        self.assertEqual(await store.quote(10,30,"1",3),0)
        with self.assertRaises(ShopError):
            await store.reserve(7,10,30,"1",2,40)
        self.assertEqual(await self.balance(),100)

    async def test_promotions_stock_and_refund(self):
        self.items["1"].update(stock=1,sale_price=20,sale_until=4102444800,
                               coupon="PRIME",coupon_percent=50,rarity="rare")
        await store.save(10,20,1,self.items)
        self.assertEqual(await store.quote(10,30,"1",2),20)
        self.assertEqual(await store.quote(10,30,"1",2,coupon="prime"),10)
        with self.assertRaises(ShopError):
            await store.quote(10,30,"1",2,coupon="wrong")
        await store.reserve(7,10,30,"1",2,10,coupon="prime")
        self.assertEqual(await self.balance(),90)
        with self.assertRaises(ShopError):
            await store.quote(10,31,"1",2)
        await store.settle(7,False)
        self.assertEqual(await self.balance(),100)
        self.assertEqual(await store.quote(10,31,"1",2),20)
        self.assertEqual(store.promotional_price(self.items["1"],40,now=4102444800),40)

    async def test_bundle_is_atomic_and_owned_colors_are_free(self):
        for key in ("1","2"):
            self.items[key].update(price=40,bundle="Gold",bundle_percent=25)
        await store.save(10,20,1,self.items)
        quote=await store.bundle_quote(10,30,"Gold",2,())
        self.assertEqual(sum(cost for _,cost in quote),60)
        self.assertEqual(await store.buy_bundle(7,10,30,"Gold",2,(),quote),(2,60))
        self.assertEqual(await self.balance(),40)
        self.assertEqual(set(await store.inventory(10,30)),{"1","2"})
        self.assertEqual(await store.quote(10,30,"1",2),0)
        self.items["3"].update(price=50,loyalty_after=2,loyalty_percent=20)
        await store.save(10,20,2,self.items)
        self.assertEqual(await store.quote(10,30,"3",3),40)
        with self.assertRaises(ShopError):
            await store.buy_bundle(7,10,30,"Gold",2,(),quote)
        self.assertEqual(await self.balance(),40)

    async def test_preferences_and_analytics_are_scoped(self):
        self.assertTrue(await store.toggle_preference(10,30,"1","favorite"))
        self.assertEqual(await store.preferences(10,30,"favorite"),{"1"})
        self.assertEqual(await store.preferences(11,30,"favorite"),set())
        self.assertEqual(await store.preferences(10,31,"favorite"),set())
        self.assertFalse(await store.toggle_preference(10,30,"1","favorite"))
        self.assertEqual((await store.member_summary(10,30))["balance"],100)
        self.assertEqual((await store.analytics(10))["audit"][0]["revision"],1)
        self.assertEqual((await store.analytics(11))["audit"],[])

    async def test_bad_price_and_inactive(self):
        for value in (True, 1.5,-1,10**10):
            self.items["1"]["price"] = value
            with self.assertRaises(ShopError):
                await store.save(10,20,1,self.items)
        with self.assertRaises(ShopError):
            await store.reserve(1,10,30,"1",1,0)
        await store.save(10,20,1,store.defaults(),panel=(None,None))
        with self.assertRaises(ShopError):
            await store.quote(10,30,"1",2)

    async def test_failed_delivery(self):
        self.member.add_roles.side_effect = discord.Forbidden(NS(status=403,reason="denied"),"denied")
        with self.assertRaises(ShopError):
            await Market().checkout(self.guild,30,7,"1",1,40)
        self.assertEqual(await self.balance(),100)
        self.assertEqual(await store.inventory(10,30),[])

    async def test_disconnect_after_delivery(self):
        self.member.add_roles.side_effect = TimeoutError()
        market = Market()
        with self.assertRaises(TimeoutError):
            await market.checkout(self.guild,30,7,"1",1,40)
        self.member.roles = [NS(id=91)]
        async with database.connect() as db:
            await db.execute("UPDATE aigon_orders SET created=0")
            await db.commit()
        await market.reconcile(NS(get_guild=lambda _:self.guild))
        self.assertEqual(await self.balance(),60)
        self.assertEqual(await store.inventory(10,30),["1"])

    async def test_auto_reward_never_debits(self):
        key = "r123456789012345678"
        self.items[key] = dict(self.items["1"], level=7, auto=True)
        with self.assertRaises(ShopError):
            await store.save(10,20,1,self.items)
        self.items[key]["waive"] = True
        await store.save(10,20,1,self.items)
        event = NS(member=self.member,guild=self.guild,old_level=5,new_level=8)
        market = Market()
        market.checkout = AsyncMock()
        await market.level_up(event,"voice")
        market.checkout.assert_not_awaited()
        await market.level_up(event,"text")
        market.checkout.assert_awaited_once()
        self.assertEqual(market.checkout.await_args.args[-3:], (key,2,0))

    async def test_publish_and_revoke(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        from aigon.api import register
        from aigon.panel import active, PANEL_TITLE, repair_published_panels
        self.guild.owner_id = 20
        self.guild.me.id = 999
        self.guild.get_member = lambda uid: NS(display_name="Buyer")
        channel = MagicMock(spec=discord.TextChannel, id=50, guild=self.guild)
        channel.permissions_for.return_value = discord.Permissions.all()
        new_message = NS(id=70, author=NS(id=999), embeds=[NS(title=PANEL_TITLE)],
                         attachments=[NS(filename="aigon-colors.png")], components=[])
        async def activate(**kwargs):
            # The first clickable view must be attached only after persistence.
            current = await store.shop(10)
            self.assertEqual((current["channel"], current["message"]), ("50", "70"))
            new_message.components = [NS(children=kwargs["view"].children)]
        new_message.edit = AsyncMock(side_effect=activate)
        channel.send = AsyncMock(return_value=new_message)
        async def fetch_message(message_id):
            if message_id == new_message.id:
                return new_message
            raise discord.NotFound(NS(status=404, reason="missing"), "missing")
        channel.fetch_message = AsyncMock(side_effect=fetch_message)
        channel.get_partial_message.return_value.edit = AsyncMock()
        self.guild.get_channel = lambda _:channel
        auth = AsyncMock(return_value=({"id":"21"},self.guild))
        routes = web.RouteTableDef()
        market = Market()
        persist = AsyncMock()
        register(routes, auth, lambda req:req.json(), lambda:NS(market=market, bot=NS(persist_guild_restore=persist)))
        app = web.Application()
        app.add_routes(routes)
        url = "/api/guild/10/economy/market"
        body = dict(items=self.items,revision=1,action="publish",channel="50")
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.post(url,json=body)).status,403)
            orders_url = url + "/orders"
            self.assertEqual((await client.get(orders_url)).status,403)
            auth.return_value = ({"id":"20"},self.guild)
            order_id = 123456789012345678
            await store.reserve(order_id, 10, 30, "1", 1, 40)
            await store.save(11, 20, 0, self.items, panel=(51, 61))
            await database.get_or_create_user(30, 11)
            await store.reserve(order_id + 1, 11, 30, "1", 1, 40)
            response = await client.get(orders_url + "?status=pending")
            self.assertEqual(response.status, 200)
            orders = (await response.json())["orders"]
            self.assertEqual([(o["id"],o["member_name"],o["cost"]) for o in orders], [(str(order_id),"Buyer",40)])
            await store.settle(order_id, False)
            self.assertEqual((await (await client.get(orders_url + "?status=pending")).json())["orders"], [])
            refunded = (await (await client.get(orders_url + "?status=refunded")).json())["orders"]
            self.assertEqual(refunded[0]["state"], "refunded")
            self.assertEqual((await client.get(orders_url + "?status=other")).status, 400)
            self.assertEqual((await client.post(url,json=body)).status,200)
            auth.assert_awaited()
            self.assertTrue(auth.await_args.kwargs["write"])
            self.assertEqual((await client.post(url,json=body)).status,400)
            channel.send.assert_awaited_once()
            kwargs = channel.send.await_args.kwargs
            self.assertNotIn("view", kwargs)
            self.assertTrue(new_message.edit.await_args.kwargs["view"].is_persistent())
            persist.assert_awaited_once()
            self.assertEqual(kwargs["file"].filename,"aigon-colors.png")
            kwargs["file"].close()
            it = NS(guild_id=10,channel_id=50)
            await active(it,70)
            with self.assertRaisesRegex(ShopError, "discord.com/channels/10/50/70"):
                await active(it,60)
            fallback = NS(guild_id=10, channel_id=None, message=NS(channel=NS(id=50)))
            await active(fallback,70)
            with self.assertRaises(ShopError):
                await active(NS(guild_id=10,channel_id=51),70)
            self.assertEqual((await (await client.get(url+"/panel-status")).json())["state"],"active")
            new_message.components = []
            self.assertEqual((await (await client.get(url+"/panel-status")).json())["state"],"needs_repair")
            new_message.author.id = 123
            self.assertEqual((await client.post(url,json=dict(action="repair",revision=2))).status,400)
            new_message.author.id = 999
            repair = await client.post(url,json=dict(action="repair",revision=2))
            self.assertEqual(repair.status,200)
            self.assertTrue((await repair.json())["panel_ready"])
            self.assertEqual((await store.shop(10))["message"], "70")
            self.assertEqual((await client.post(url,json=dict(action="stop",revision=3))).status,200)
            with self.assertRaises(ShopError):
                await active(it,70)
            # Explicit owner adoption restores a valid original message even after identity loss.
            new_message.edit.side_effect = discord.Forbidden(NS(status=403, reason="denied"), "denied")
            adoption = await client.post(url,json=dict(action="repair",revision=4,channel="50",message="70"))
            self.assertEqual(adoption.status, 200)
            self.assertFalse((await adoption.json())["panel_ready"])
            new_message.edit.side_effect = activate
            fixed = await client.post(url,json=dict(action="repair",revision=5))
            self.assertTrue((await fixed.json())["panel_ready"])
            await active(it,70)
            persist.side_effect=RuntimeError("snapshot unavailable")
            new_message.edit.reset_mock()
            failed=await client.post(url,json=dict(action="repair",revision=6))
            self.assertEqual(failed.status,200)
            self.assertFalse((await failed.json())["panel_ready"])
            new_message.edit.assert_not_awaited()

            # A restart can leave the catalog saved but its Discord buttons absent.
            new_message.components = []
            recovered_bot = NS(get_guild=lambda gid: self.guild if gid == 10 else None,
                               persist_guild_restore=persist)
            await repair_published_panels(recovered_bot, Market())
            new_message.edit.assert_not_awaited()
            persist.side_effect = None
            await repair_published_panels(recovered_bot, Market())
            new_message.edit.assert_awaited_once()
            self.assertEqual((await (await client.get(url + "/panel-status")).json())["state"], "active")
            unchanged = await client.post(url, json=dict(body, revision=7))
            self.assertEqual(unchanged.status, 200)
            self.assertTrue((await unchanged.json())["reused"])
            channel.send.assert_awaited_once()
            self.assertEqual((await store.shop(10))["message"], "70")

            # With no saved catalog or usable checkpoint a real old panel
            # must never activate automatically with default prices.
            async with database.connect() as db:
                await db.execute("DELETE FROM aigon_shops WHERE guild=10")
                await db.execute("UPDATE aigon_audit SET catalog=NULL,channel=NULL,message=NULL WHERE guild=10")
                await db.commit()
            response = await client.get(url + "/panel-status")
            self.assertEqual((await response.json())["state"], "not_configured")
            response = await client.post(url, json=dict(action="repair", revision=0, channel="50", message="70"))
            self.assertEqual(response.status, 400)
            self.assertIn("استعد إعدادات المتجر", (await response.json())["message"])
            await repair_published_panels(recovered_bot, Market())
            self.assertEqual((await store.shop(10))["message"], "")

    async def test_admin_role_denied(self):
        role = MagicMock(managed=False, permissions=discord.Permissions.all())
        role.is_default.return_value = False
        role.__lt__.return_value = True
        self.guild.me.top_role = object()
        with self.assertRaises(ShopError):
            await check_role(self.guild, role)


    async def test_custom_color_requires_role_before_debit_and_keeps_number(self):
        rid = "123456789012345678"
        self.items["91"] = dict(self.items["1"], hex="#AC66FE", requires_role=rid)
        await store.save(10,20,1,self.items)
        with self.assertRaises(ShopError):
            await store.reserve(7, 10, 30, "91", 2, 40)
        self.assertEqual(await self.balance(), 100)
        self.member.roles = [NS(id=int(rid), colour=discord.Colour.default())]
        self.assertEqual(await store.quote(10,30,"91",2,{rid}), 40)
        await Market().checkout(self.guild,30,7,"91",2,40)
        self.assertEqual(await self.balance(),60)
        self.assertEqual(self.guild.create_role.await_args.kwargs["colour"].value,0xAC66FE)
        with self.assertRaises(ShopError):
            await store.quote(10,30,"91",2)
        self.assertEqual(await store.quote(10,30,"91",2,{rid}),0)
        self.items["91"]["hex"] = "#110000"
        with self.assertRaises(ShopError):
            await store.save(10,20,2,self.items)

    async def test_renewal_extends_existing_lease_and_expiry_removes_just_that_role(self):
        rid = 123456789012345678
        key = "r" + str(rid)
        role = NS(id=rid, name="VIP")
        another = NS(id=rid+1)
        self.guild.get_role = lambda item: role if item == rid else None
        self.items[key] = dict(self.items["1"], days=7)
        await store.save(10,20,1,self.items)
        market = Market()
        with patch("aigon.market.check_role", AsyncMock()):
            await market.checkout(self.guild,30,7,key,2,40)
            first = await store.lease(10,30,rid)
            self.member.roles = [role, another]
            self.member.add_roles.reset_mock()
            self.assertIn("تم التجديد", await market.checkout(self.guild,30,8,key,2,40))
            self.member.add_roles.assert_not_awaited()
            self.assertEqual(await store.lease(10,30,rid), first+7*86400)
            self.assertEqual(await self.balance(),20)
            with self.assertRaises(ShopError):
                await market.checkout(self.guild,30,8,key,2,40)
            async with database.connect() as db:
                await db.execute("UPDATE aigon_leases SET expires=0")
                await db.commit()
            await market.expire(NS(get_guild=lambda _:self.guild))
            self.member.remove_roles.assert_awaited_once_with(role, reason="AIGON rental expired")
            self.assertIsNone(await store.lease(10,30,rid))
            self.assertEqual(await store.inventory(10,30),[])

    async def test_exclusive_swatches_only_visible_to_members_with_access_role(self):
        access = 123456789012345678
        items = {"91": dict(self.items["1"], hex="#AC66FE", requires_role=str(access))}
        view = Panel()
        member = NS(roles=[])
        interaction = NS(extras={"aigon": {"items":items}}, user=member,
                         response=NS(is_done=lambda: False, send_message=AsyncMock()))
        await view.extra_colors.callback(interaction)
        self.assertNotIn("file", interaction.response.send_message.await_args.kwargs)
        member.roles = [NS(id=access)]
        await view.extra_colors.callback(interaction)
        sent = interaction.response.send_message.await_args.kwargs
        self.assertTrue(sent["ephemeral"])
        self.assertEqual(sent["file"].filename, "extra-colors.png")
        self.assertEqual(sent["file"].fp.read(8), b"\x89PNG\r\n\x1a\n")
        sent["file"].close()

    async def test_native_gradient_is_sent_and_requires_discord_feature_before_debit(self):
        self.items["91"] = dict(self.items["1"], hex="#6FF4CE", secondary_hex="#5380FF")
        await store.save(10,20,1,self.items)
        market = Market()
        with self.assertRaisesRegex(ShopError, "Enhanced Role Colors"):
            await market.checkout(self.guild,30,7,"91",2,40)
        self.assertEqual(await self.balance(), 100)
        self.guild.create_role.assert_not_awaited()
        self.guild.features = ["ENHANCED_ROLE_COLORS"]
        await market.checkout(self.guild,30,7,"91",2,40)
        payload = self.guild.create_role.await_args.kwargs
        self.assertEqual(payload["colour"].value, 0x6FF4CE)
        self.assertEqual(payload["secondary_colour"].value, 0x5380FF)
        self.assertEqual(await self.balance(), 60)
        self.items["91"]["secondary_hex"] = "#000001"
        with self.assertRaises(ShopError):
            await store.save(10,20,2,self.items)

    async def test_personal_role_uses_the_selected_public_gradient(self):
        self.guild.features = ["ENHANCED_ROLE_COLORS"]
        self.items["personal"] = dict(self.items["1"])
        self.items["91"] = dict(self.items["1"], hex="#6FF4CE", secondary_hex="#5380FF")
        await store.save(10,20,1,self.items)
        await Market().checkout(self.guild,30,7,"personal",2,40,("Sky","91"))
        self.assertEqual(self.guild.create_role.await_args.kwargs["secondary_colour"].value, 0x5380FF)

    async def test_gift_color_charges_donor_without_equipping_and_replay_fails(self):
        await store.reserve(7,10,31,"1",1,40,payer=30)
        self.assertEqual(await store.inventory(10,31),["1"])
        self.assertEqual(await store.inventory(10,30),[])
        self.assertEqual(await store.quote(10,31,"1",1),0)
        self.assertEqual(await self.balance(),60)
        self.assertEqual((await store.history(10,"complete"))[0]["payer"],"30")
        with self.assertRaises(ShopError):
            await store.reserve(8,10,31,"1",1,0,payer=30)
        self.assertEqual(await self.balance(),60)

    async def test_gift_failed_delivery_refunds_donor(self):
        key = "r123456789012345678"
        self.items[key] = dict(self.items["1"])
        await store.save(10,20,1,self.items)
        await store.reserve(7,10,31,key,2,40,payer=30)
        await store.settle(7,False)
        await store.settle(7,False)
        self.assertEqual(await self.balance(),100)
        self.assertEqual(await store.inventory(10,31),[])

    async def test_treasury_and_mission_rollback_idempotency_and_guild_scope(self):
        from aigon import treasury
        await treasury.create(10,1001,"text",3,70)
        await treasury.move(10,10,30,30,60,True)
        with self.assertRaises(ShopError):
            await treasury.move(10,10,30,30,60,True)
        self.assertEqual(await self.balance(),40)
        with self.assertRaises(ShopError):
            await treasury.claim(11,10,30,1001)
        async with database.connect() as db:
            await db.execute("INSERT INTO user_levels(guild_id,user_id,text_level) VALUES(10,30,3)")
            await db.commit()
        with self.assertRaises(ShopError):
            await treasury.claim(11,10,30,1001)
        await treasury.move(12,10,30,30,10,True)
        with self.assertRaises(ShopError):
            await treasury.claim(11,11,30,1001)
        results = await asyncio.gather(treasury.claim(21,10,30,1001),treasury.claim(22,10,30,1001),
                                       return_exceptions=True)
        self.assertEqual(results.count(70),1)
        self.assertEqual(await self.balance(),100)
        self.assertEqual(await treasury.balance(10),0)
        await treasury.stop(10,1001)
        self.assertEqual(await treasury.missions(10),[])

    async def test_a1_owner_edit_and_stale_confirmation(self):
        from prime_ai import agent_aigon, agent_services
        from prime_ai.errors import AccessDenied
        self.guild.owner_id = 30
        self.member.roles = []
        self.cog = NS(bot=NS(get_cog=lambda _:NS(market=Market())),
                      _take_action_rate_limits=AsyncMock(return_value=0))
        service = NS(cog=self.cog)
        req = agent_services.parse("عدل سعر اللون 1 آيغون إلى 50")
        self.assertEqual(req.kind,"aigon_edit")
        self.assertIsNone(agent_services.parse("عدل سعر اللون 1 آيغون إلى 50 ثم احذف القناة"))
        self.assertEqual(agent_services.parse("أهدي اللون 1 آيغون إلى <@123456789012345678>").kind,"aigon_gift")
        self.assertEqual(agent_services.parse("سوي مهمة آيغون مستوى كتابي 5 بمكافأة 100").kind,"aigon_new_mission")
        with self.assertRaises(AccessDenied):
            await agent_aigon.snapshot(service,self.guild,None,NS(id=99),req,{})
        current = await agent_aigon.snapshot(service,self.guild,None,self.member,req,{})
        it = NS(guild=self.guild,channel=None,id=700)
        await agent_aigon.execute(service,it,self.member,req,current,{})
        self.assertEqual((await store.shop(10))["items"]["1"]["price"],50)
        with self.assertRaises(agent_services.Notice):
            await agent_aigon.execute(service,it,self.member,req,current,{})

    async def test_personal_replacement_retains_purchase_and_rejects_replay(self):
        self.items["personal"] = dict(self.items["1"])
        await store.save(10, 20, 1, self.items)
        market = Market()
        old = NS(id=42, name="Original", members=[self.member], delete=AsyncMock())
        new = NS(id=43, name="Updated", delete=AsyncMock())
        self.guild.create_role.return_value = old
        await market.checkout(self.guild, 30, 7, "personal", 2, 40, ("Original", "1"))
        self.member.roles = [old]
        self.guild.roles = [old]
        self.guild.fetch_roles = AsyncMock(return_value=[old, new])
        self.guild.create_role.return_value = new
        with patch("aigon.market.check_role", AsyncMock()):
            self.member.add_roles.side_effect = ShopError("delivery failed")
            with self.assertRaises(ShopError):
                await market.replace_personal(self.guild, 30, 42, "Updated", "2", 2)
            old.delete.assert_not_awaited()
            new.delete.assert_awaited_once()
            self.assertEqual((await store.roles(10))["p30"], 42)
            self.member.add_roles.side_effect = lambda role, **kw: self.member.roles.append(role)
            await market.replace_personal(self.guild, 30, 42, "Updated", "2", 2)
            with self.assertRaises(ShopError):
                await market.replace_personal(self.guild, 30, 42, "Again", "1", 2)
        old.delete.assert_awaited_once()
        self.assertEqual((await store.roles(10))["p30"], 43)
        self.assertEqual(await self.balance(), 60)

    async def test_personal_role_edit_is_owner_bound_and_cosmetic(self):
        self.items["personal"] = dict(self.items["1"])
        await store.save(10,20,1,self.items)
        market = Market()
        role = NS(id=42, name="Original", edit=AsyncMock())
        self.guild.create_role.return_value = role
        await market.checkout(self.guild,30,7,"personal",2,40,("Original","1"))
        self.member.roles = [role]
        with self.assertRaises(ShopError):
            await market.edit_personal(self.guild,31,"No","2")
        with patch("aigon.market.check_role", AsyncMock()):
            await market.edit_personal(self.guild,30,"Updated","2")
        self.assertEqual(set(role.edit.await_args.kwargs), {"name","colour","reason"})
        self.assertEqual(role.edit.await_args.kwargs["name"], "Updated")
        self.assertEqual(role.edit.await_args.kwargs["colour"].value, int(COLORS[1][1:],16))
