import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord

from cogs.ai_tools import AITools
from cogs.chat_jail import ChatJailCog
from prime_ai import local_plans as local, agent_builder as builder
from prime_ai.errors import AccessDenied


class LocalPlans(unittest.IsolatedAsyncioTestCase):
    def test_requests(self):
        steps = local.layout("سوي كاتيجوري باسم السجن، وحط فيه شات السجن وفعاليات السجن وفعاليات السجن وإعلانات السجن، واربطه بأمر السجن")
        self.assertEqual(steps, local.layout("جهز نظام السجن كامل"))
        self.assertEqual(len(steps), 4)
        self.assertIn("يقرؤون فقط", builder.preview(builder.page(steps, [], {})))
        self.assertNotIn("bind_jail", local.layout("سوي قسم السجن")[-1]["layout"])
        self.assertEqual(steps, local.layout("سوي قسم السجن وحط فيه شات السجن، فعاليات السجن، وإعلانات السجن واربطه بأمر jail"))
        self.assertEqual(len(local.layout("جهزلي قسم البطولات كامل")), 4)
        self.assertIsNone(local.layout("سوي قسم خاص فيه شات ونتائج"))
        self.assertIsNone(local.layout("اسجن <@1234>"))
        self.assertIsNone(local.layout("لا تسوي قسم السجن"))
        self.assertEqual(local.layout("سوي قسم البطولة فيه شات ونتائج وروم صوتي نهائي")[-1]["layout"]["kind"], "voice")

    def test_order(self):
        steps = local.actions("غير اسم القناة إلى جديد ثم اقفل القناة", 77)
        self.assertEqual([step["tool"] for step in steps], ["rename_channel", "set_channel_mode"])
        steps = local.actions('غير موضوع القناة إلى "جديد، ثم أخبار" وافتح القناة', 77)
        self.assertEqual(steps[0]["arguments"]["topic"], "جديد، ثم أخبار")
        self.assertIsNone(local.actions("اقفل القناة ثم احذف كل شيء", 77))
        self.assertIsNone(local.actions("اقفل القناة ثم منشن الكل", 77))

    async def test_no_provider(self):
        for prompt in ("جهز نظام السجن كامل", "غير اسم القناة إلى اخبار ثم اقفل القناة"):
            cog = NS(_run_action_request=AsyncMock(return_value="review"), _record_message_turn=AsyncMock(),
                     _agent_decision=AsyncMock(side_effect=AssertionError()))
            msg = NS(content=prompt, id=4, guild=NS(id=1), author=NS(id=2), channel=NS(id=3), reply=AsyncMock())
            await AITools._reply_to_turn(cog, msg, prompt, {}, None, [], None, 5, False, True, "CHAT", None)
            self.assertTrue(cog._run_action_request.await_args.kwargs["local_steps"])
            cog._agent_decision.assert_not_called()

    async def test_bound_rooms(self):
        g = NS(id=1, owner_id=2, categories=[], roles=[], text_channels=[], voice_channels=[],
               me=Mock(guild_permissions=discord.Permissions.all()), default_role=Mock())
        actor = NS(id=2, guild_permissions=discord.Permissions.all())
        objects = {}
        def create(name, **kwargs):
            room = Mock(spec=discord.TextChannel if "category" in kwargs else discord.CategoryChannel)
            room.id = len(objects)+10
            room.guild, room.name, room.category_id = g, name, 10
            room.overwrites = kwargs["overwrites"]
            room.overwrites_for.side_effect = lambda target: room.overwrites.get(target, discord.PermissionOverwrite())
            room.permissions_for.return_value = discord.Permissions.all()
            objects[room.id] = room
            return room
        g.create_voice_channel = g.create_category = g.create_text_channel = AsyncMock(side_effect=create)
        g.fetch_channel = AsyncMock(side_effect=objects.get)
        g.get_channel = objects.get
        steps = local.layout("جهز نظام السجن كامل")
        done = []
        with patch("database.bind_jail_layout", new_callable=AsyncMock) as bind:
            while steps:
                batch = json.loads(json.dumps(builder.page(steps, done, {})))
                self.assertFalse(bind.called)
                state = batch[0]["build_state"]
                done = list(state["done"])
                for step in batch:
                    await builder.create(g, actor, step, done, {"safety": {}})
                steps = state["remaining"]
            bind.assert_awaited_once()
            layout = bind.await_args.args[1]
            self.assertEqual(layout["rooms"], {"11": "chat", "12": "chat", "13": "read"})
        cog = ChatJailCog.__new__(ChatJailCog)
        self.assertIs(await cog._general_jail_channel(g, "test", layout), objects[11])
        member = Mock(guild=g)
        for key in (11, 12, 13):
            room = objects[key]
            await cog._restrict_jail_channel(room, member, 11, "test", layout)
            overwrite = room.set_permissions.await_args.kwargs["overwrite"]
            self.assertTrue(overwrite.view_channel)
            self.assertEqual(overwrite.send_messages, key != 13)
        self.assertFalse(overwrite.create_public_threads)
        objects[12].category_id = 99
        with self.assertRaises(RuntimeError):
            await cog._general_jail_channel(g, "test", layout)
        with self.assertRaises(AccessDenied):
            await builder._bind_jail(g, done, {"safety": {"protected_channel_ids": ["11"]}})
        await cog._restrict_jail_channel(objects[12], member, 11, "test", layout)
        self.assertFalse(objects[12].set_permissions.await_args.kwargs["overwrite"].view_channel)

    async def test_reconcile_and_release(self):
        cog = ChatJailCog.__new__(ChatJailCog)
        g = NS(id=1, default_role=Mock())
        member = Mock(guild=g)
        room = Mock(spec=discord.TextChannel)
        room.guild, room.id, room.category_id = g, 3, 9
        g.get_channel = lambda key: room
        previous = discord.PermissionOverwrite(create_public_threads=True)
        room.overwrites_for.side_effect = lambda target: (
            discord.PermissionOverwrite(view_channel=False) if target == g.default_role else previous)
        record = {"jail_type": "general", "jail_channel_id": 2,
                  "permission_snapshot": json.dumps({"3": cog._jail_snapshot(room, member)})}
        layout = {"category": 9, "main": 2, "rooms": {"2": "chat", "3": "read"}}
        with patch("cogs.chat_jail.get_jail_layout", return_value=layout):
            await cog._enforce_jail_channel(room, member, record)
            self.assertTrue(previous.view_channel)
            self.assertFalse(previous.send_messages)
            await cog._restore_jail_permissions(g, member, record, "release")
            self.assertTrue(previous.create_public_threads)
            self.assertIsNone(previous.view_channel)
            await cog._enforce_jail_channel(room, member, dict(record, jail_type="solo", private_channel_id=5))
            self.assertFalse(previous.view_channel)

    def test_pronouns_and_new_private_category(self):
        user = "123456789012345678"
        role = "123456789012345679"
        group = local.layout("سوي قسم الإدارة خاص برتبة جديدة اسمها مشرفين وفيه شات وروم صوتي اجتماع")
        self.assertEqual(group[-1]["layout"], {"kind": "voice", "role": 1, "parent": 2})
        plan = local.actions(f"عط <@{user}> رتبة <@&{role}> وغير لقبه إلى المسؤول", 8)
        self.assertEqual(plan[1]["arguments"]["user_id"], user)
        plan = local.actions(f"غير اسم <#{user}> إلى أخبار واقفلها", 8)
        self.assertEqual(plan[1]["arguments"]["channel_id"], user)
        self.assertIsNone(local.actions("سوي قناة باسم جديد ثم اقفل القناة", 8))

    def test_slots(self):
        from prime_ai.agent_actions import clarification, timeout_turn
        uid = "123456789012345678"
        for question, value, expected in [
            ("غير اسم الروم", "«الروم العام»", "rename_channel"),
            ("عدل وصف القناة", "«تواصل معنا»", "set_channel_topic"),
            (f"غير لقب <@{uid}>", "مشرف", "set_member_nickname"),
            (f"عط <@{uid}> رتبة", f"<@&{uid}>", "assign_role"),
            (f"شيل رتبة من <@{uid}>", f"<@&{uid}>", "remove_role"),
        ]:
            token, _, _ = clarification(question, None, uid)
            self.assertIsNone(clarification("اي", token, uid)[2])
            self.assertIsNone(clarification("احذف القناة", token, uid)[2])
            candidate = clarification(value, token, uid)[2]
            self.assertEqual(local.agent_actions.explicit_action(candidate, uid)["tool"], expected)
        self.assertEqual(timeout_turn("ساعتين", "p1:timeout:" + uid), (uid, 120))

    def test_sections_rebase_and_reject_partial(self):
        plan = local.layout("سوي قسم الدعم فيه دردشة ونتائج، وقسم الإدارة خاص برتبة جديدة اسمها مشرفين وفيه شات وروم صوتي اجتماع")
        self.assertEqual(plan[-1]["layout"], {"kind": "voice", "role": 4, "parent": 5})
        self.assertIsNone(local.layout("سوي قسم الدعم كامل وقسم الإدارة بدون تحديد"))
        self.assertIsNone(local.layout("سوي قسم الدعم كامل وقسم السجن كامل"))

    async def test_followup_bound_to_review(self):
        from cogs.ai_tools import prime_ai_control as control
        cog = NS(_run_action_request=AsyncMock(return_value="review"), _record_message_turn=AsyncMock(),
                 _agent_decision=AsyncMock(side_effect=AssertionError()))
        uid = "123456789012345678"
        msg = NS(content="غير اسم الروم", id=4, guild=NS(id=1), author=NS(id=2), channel=NS(id=int(uid)),
                 mentions=[], reply=AsyncMock())
        async def turn(pending):
            await AITools._reply_to_turn(cog, msg, msg.content, {}, pending, [], None, 5, False, True, "CHAT", None)
        with patch.object(control, "save_pending_action_context", AsyncMock()) as save:
            await turn(None)
            token = save.await_args.args[3]
            save.assert_awaited_once_with(1, int(uid), 2, "p1:arg:rename:" + uid, expires_in=180)
            msg.content = "اي"
            await turn(token)
            cog._run_action_request.assert_not_awaited()
            msg.content = "«أخبار السيرفر»"
            await turn(token)
            self.assertTrue(cog._run_action_request.await_args.kwargs["require_review"])
            self.assertIn(uid, cog._run_action_request.await_args.args[3])
            cog._agent_decision.assert_not_called()
