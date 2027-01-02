import json
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import database
from aigon.activity import defaults, Event, apply, validate
from aigon.activity_routes import gate, deliver, bare
from aigon.activity_service import Activity, fingerprint, multiplier, register, settle, rows


class ActivityRules(unittest.TestCase):
    def setUp(self):
        self.c = defaults()
        self.c["enabled"] = True
        self.s = {}

    def test_cooldown_spam_and_daily_claim(self):
        self.c["rules"]["messages"]["target"] = 3
        self.c["rules"]["peers"]["target"] = 2
        self.c["rules"]["minutes"]["on"] = False
        def send(ts, mid, digest, peer):
            return apply(self.c, self.s, Event(1, 2, ts, "text", mid, digest=digest, peer=peer))
        self.assertEqual(send(500, 1, "a", 3), {"text": 5})
        self.assertFalse(send(502, 2, "b", 4))
        self.assertFalse(send(520, 3, "a", 4))
        self.assertFalse(send(550, 4, "b", 3))
        self.assertEqual(send(620, 5, "c", 4), dict(text=5, messages=100, peers=75, complete=250))
        self.assertFalse(send(760, 5, "c", 4))
        self.assertEqual(self.s["messages"], 3)
        self.assertEqual(send(86420, 6, "a", 3), {"text": 5})
        self.assertEqual(self.s["messages"], 1)
        self.assertEqual(self.s["streak"], 2)

    def test_level_replay_cap_and_midnight_boost(self):
        self.c.update(start=23, hours=3, cap=405)
        t = 21 * 3600
        ev = Event(1, 2, t, "text_level", 5, 150, source=3)
        self.assertEqual(apply(self.c, self.s, ev), {"level": 405})
        self.assertFalse(apply(self.c, self.s, ev))
        self.assertFalse(apply(self.c, self.s, Event(1, 2, t+86400, "text_level", 4, source=3)))
        self.assertEqual(apply(self.c, self.s, Event(1, 2, t+86401, "voice_level", 4, source=3)), {"level":200})

    def test_roles_and_channels(self):
        self.c.update(include=["5"], boost={"6": 150, "7": 180})
        member = NS(bot=False, roles=[NS(id=6), NS(id=7)])
        self.assertEqual(multiplier(self.c, member, NS(id=5)), 180)
        self.assertFalse(multiplier(self.c, member, NS(id=3)))
        self.c["ignored"] = ["6"]
        self.assertFalse(multiplier(self.c, member, NS(id=5)))
        self.c["rules"]["text"]["low"] = -1
        with self.assertRaises(ValueError):
            validate(self.c, {"5"}, set(), {"6","7"})
        self.assertEqual(fingerprint("ســلام!"), fingerprint("سلام"))
        self.assertFalse(fingerprint("<@11111> !!!"))
        self.assertIsNone(bare("وش رايك في توب"))
        self.assertEqual(bare("P"), ("profile", ""))

    def test_voice_requires_two_eligible_members(self):
        svc = Activity(None)
        svc.configs[1] = 1, self.c
        channel = NS(id=3, members=[], guild=NS(id=1, afk_channel=None, unavailable=False))
        for uid in (1, 2):
            v = NS(channel=channel, suppress=False, self_mute=False, mute=False, deaf=False, self_deaf=False)
            channel.members.append(NS(id=uid, bot=False, voice=v, roles=[]))
            svc.sample(channel, 100*uid)
        self.assertFalse(svc.queue)
        for t in range(260, 501, 60):
            svc.sample(channel, t)
        channel.members[1].voice.self_mute = True
        svc.sample(channel, 500)
        svc.sample(channel, 560)
        self.assertEqual(len(svc.queue), 10)
        for event, _ in svc.queue:
            if event.user == 1:
                apply(self.c, self.s, event)
        self.assertEqual(self.s["earned"], {"voice":15})

    def test_streak_and_random_amount(self):
        self.c["rules"]["text"]["high"] = 25
        with patch("aigon.activity.random.randint", side_effect=lambda lo, hi: hi):
            for i in range(7):
                apply(self.c, self.s, Event(1, 2, 500+i*86400, "text", i+1, digest="abc"))
        self.assertEqual(self.s["earned"], {"streak":500, "text":25})


class ActivityIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", tmp.name+"/db"))
        await database.init_db()
        self.svc = Activity(None)
        await self.svc.initialize()
        self.c = defaults()
        self.c["enabled"] = True
        self.cog = NS(activity=self.svc, bot=NS())
        self.dest = NS(id=55, name="commands", mention="<#55>", send=AsyncMock(),
                       permissions_for=lambda m: NS(view_channel=True, send_messages=True,
                                                      attach_files=True, embed_links=True))
        self.guild = NS(id=1, owner_id=11, roles=[], me=NS(), text_channels=[self.dest],
                        stage_channels=[], voice_channels=[], get_channel=lambda x:self.dest if x==55 else None)

    async def test_owner_api_revision_atomic_replay(self):
        from aigon import store
        await store.initialize()
        routes = web.RouteTableDef()
        auth = AsyncMock(return_value=({"id":"12"}, self.guild))
        register(routes, auth, lambda r:r.json(), lambda:self.cog)
        app = web.Application()
        app.add_routes(routes)
        url = "/api/guild/1/economy/activity"
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.get(url)).status, 403)
            auth.return_value = ({"id":"11"}, self.guild)
            self.c["routes"]["top"] = ["66"]
            body = dict(config=self.c, revision=0)
            self.assertEqual((await client.post(url, json=body)).status, 400)
            self.c["routes"]["top"] = ["55"]
            self.assertEqual((await client.post(url, json=body)).status, 200)
            self.assertEqual((await client.post(url, json=body)).status, 409)
            ev = Event(1, 20, 1300, "text", 42, digest="hello")
            self.svc.enqueue(ev)
            await self.svc.flush()
            svc = Activity(None)
            await svc.initialize()
            svc.enqueue(ev)
            await svc.flush()
            await settle([(Event(1, 20, 2000, "text", 43), 0)])
            user = await database.get_or_create_user(20, 1)
            self.assertEqual(user["balance"], 105)
            async with database.connect() as db:
                self.assertEqual((await rows(db, 1, 20))["messages"], 1)
            self.assertEqual((await (await client.get(url)).json())["paid"], 5)

    async def test_channel_policy_and_safe_forward(self):
        self.svc.configs[1] = 1, self.c
        bot = NS(get_cog=lambda name:self.cog)
        self.c["routes"]["top"] = ["55"]
        user = NS(id=9, roles=[], mention="<@9>")
        ctx = NS(author=user, guild=self.guild, command=NS(qualified_name="top"),
                 channel=NS(id=44, send=AsyncMock()), message=NS(delete=AsyncMock()))
        self.c["mode"] = "delete"
        self.assertFalse(await gate(bot, ctx))
        ctx.message.delete.assert_awaited_once()
        self.assertFalse(await gate(bot, ctx))
        ctx.channel.send.assert_awaited_once()
        self.c["mode"] = "forward"
        self.assertTrue(await gate(bot, ctx))
        fallback = AsyncMock()
        from interaction_runtime import InteractionProxy
        ctx.response = NS()
        ctx.followup = NS()
        ctx.user = user
        await deliver(InteractionProxy(ctx, deferred=True), fallback, content="leaderboard")
        self.dest.send.assert_awaited_once()
        fallback.assert_not_awaited()
        slash = NS(guild=self.guild, command=NS(qualified_name="pay"), user=user,
                   channel=ctx.channel, extras={}, response=NS(send_message=AsyncMock()))
        self.c["routes"]["bank"] = ["55"]
        self.svc.notices.clear()
        self.assertFalse(await gate(bot, slash, slash=True))
        self.assertFalse(slash.extras)
        slash.response.send_message.assert_awaited_once()
        self.c["bypass"] = ["80"]
        user.roles.append(NS(id=80))
        self.assertTrue(await gate(bot, slash, slash=True))

    async def test_unified_member_channel_covers_new_commands_and_custom_commands(self):
        from aigon.activity_routes import message_gate
        self.c.update(command_channel="55", mode="silent")
        self.c["routes"]["profile"] = ["44"]
        self.svc.configs[1] = 1, self.c
        bot = NS(get_cog=lambda name: self.cog)
        user = NS(id=9, roles=[], mention="<@9>")
        ctx = NS(author=user, user=user, guild=self.guild, channel=NS(id=44, send=AsyncMock()),
                 extras={}, response=NS(defer=AsyncMock()), delete_original_response=AsyncMock())
        for name in ("help", "new_group future_command", "profile", "مهماتي"):
            ctx.command = NS(qualified_name=name)
            self.assertFalse(await gate(bot, ctx))
            self.assertFalse(await gate(bot, ctx, slash=True))
        self.assertFalse(await message_gate(bot, ctx))
        ctx.channel.send.assert_not_awaited()
        ctx.command = NS(qualified_name="give_points")
        self.assertTrue(await gate(bot, ctx))
        ctx.command = NS(qualified_name="staff_tool")
        self.assertTrue(await gate(bot, ctx, management=True))
        ctx.command = NS(qualified_name="new_group future_command")
        ctx.channel = self.dest
        self.assertTrue(await gate(bot, ctx))
        self.assertTrue(await gate(bot, ctx, slash=True))
        self.assertTrue(await message_gate(bot, ctx))

    async def test_unified_setting_validation_and_legacy_config(self):
        self.c.pop("command_channel")
        self.assertEqual(validate(self.c, {"55"}, {"55"}, set())["command_channel"], "")
        self.c["command_channel"] = "56"
        with self.assertRaises(ValueError):
            validate(self.c, {"55", "56"}, {"55"}, set())
        self.c["command_channel"] = "55"
        self.assertEqual(validate(self.c, {"55"}, {"55"}, set())["command_channel"], "55")
