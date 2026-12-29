import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord

import prime_ai_control as control
import prime_ai_runtime as runtime
from cogs.ai_tools import AITools
from guild_directory import page
from prime_ai import agent_services as services, category_preview
from prime_ai.errors import AccessDenied
from prime_ai.linked_commands import read_command_links


class LocalReads(unittest.IsolatedAsyncioTestCase):
    async def test_profile_name_must_be_unique(self):
        self.guild.members = [NS(id=i, display_name="أحمد") for i in (28, 29)]
        req = services.parse("عطني تفاصيل عن العضو أحمد")
        with self.assertRaises(services.Notice):
            await self.service.execute(self.it, req, ())
        self.guild.members.pop()
        with patch.object(services.agent_member, "summary", AsyncMock(return_value="ok")) as summary:
            await self.service.execute(self.it, req, ())
        self.assertEqual(summary.await_args.args[-1], 28)

    async def test_private_profile_from_fetched_reply(self):
        msg = NS(guild=self.guild, channel=self.channel, author=self.actor, reply=AsyncMock(),
                 reference=NS(resolved=None, message_id=66))
        original = NS(id=66, channel=self.channel, guild=self.guild, author=NS(id=123456789012345678))
        await self.service.handle(msg, "تفاصيل عن هذا الشخص", referenced=original)
        review = msg.reply.await_args.kwargs["view"]
        self.it.message = AsyncMock()
        with patch.object(services.agent_member, "summary", AsyncMock(return_value="private")) as summary:
            await review.respond(self.it)
        self.assertEqual(summary.await_args.args[-1], original.author.id)
        self.assertTrue(self.it.followup.send.await_args.kwargs["ephemeral"])
        self.assertNotIn("private", msg.reply.await_args.args[0])
        self.policies["tools userinfo"] = {"enabled": False}
        with self.assertRaises(AccessDenied):
            await self.service.authorize(self.guild, self.channel, 2, "member_profile")

    def setUp(self):
        self.actor = NS(id=2, roles=[], guild_permissions=discord.Permissions.all())
        self.guild = NS(id=3, owner_id=1, roles=[], members=[], member_count=42, chunked=False)
        self.channel = NS(id=4, guild=self.guild, permissions_for=lambda actor: actor.guild_permissions)
        self.guild.channels = [NS(id=i, name=f"room{i}", permissions_for=lambda actor: actor.guild_permissions)
                               for i in range(1, 18)]
        self.guild.channels.append(NS(id=99, name="hidden", permissions_for=lambda actor: discord.Permissions.none()))
        self.it = NS(user=self.actor, guild=self.guild, channel=self.channel, channel_id=4,
                     guild_id=3, followup=AsyncMock(), response=AsyncMock())
        self.cfg = control.normalize_control_settings({})
        self.rules = [dict(s, enabled=True, required_permission=s["permission"],
                           allowed_actions=s["actions"], allowed_channels=[], allowed_roles=[])
                      for s in control.SKILL_CATALOG]
        self.enterContext(patch.object(control, "get_skills", AsyncMock(return_value=self.rules)))
        self.policies = {}
        self.enterContext(patch("command_policy_service.get_command_policies", AsyncMock(return_value=self.policies)))
        self.limit = self.enterContext(patch.object(runtime.service, "allow_request", return_value=0))
        fresh = AsyncMock(return_value=(NS(author=self.actor), self.cfg))
        cog = NS(media=NS(fresh=fresh), _agent_catalog=AITools._agent_catalog.__get__(NS()))
        self.service = services.Services(cog, NS())

    async def test_admin_reports_recheck_command_and_permissions(self):
        self.service.cog.bot = NS(get_cog=lambda _: True)
        role = NS(name="staff", is_default=lambda: False)
        self.guild.get_role = lambda _: role
        self.guild.members = [NS(display_name="m", roles=[role], bot=True, id=99, status=discord.Status.online)]
        for text, kind in [("ورني البوتات", "bot_list"), ("إحصائيات الأعضاء", "member_stats"),
                           ("مين بدون رتب", "no_role"), ("أعضاء رتبة <@&123456789012345678>", "role_members")]:
            req = services.parse(text)
            self.assertEqual(req.kind, kind)
            output = await self.service.execute(self.it, req, ())
            self.assertIn("المحمّلين فقط", output)
            self.policies["admin " + kind] = {"enabled": False}
            with self.assertRaises(AccessDenied):
                await self.service.execute(self.it, req, ())
            self.policies.clear()
            self.actor.guild_permissions = discord.Permissions(view_channel=True, send_messages=True)
            with self.assertRaises(AccessDenied):
                await self.service.execute(self.it, req, ())
            self.actor.guild_permissions = discord.Permissions.all()

    def test_exact_requests_only(self):
        for text in ("أعرض لي قنوات السيرفر", "ورّني الرومات", "show channels", "قائمة القنوات"):
            self.assertEqual(services.parse(text).kind, "channel_list")
        self.assertEqual(services.parse("كم عضو في السيرفر؟").kind, "member_count")
        self.assertEqual(services.parse("هات الرتب").kind, "roles")
        for text in ("لا تعرض القنوات", "اعرض القنوات واحذفها", "سوي رتبة", "اي", "رتبة"):
            self.assertIsNone(services.local_read(text))
        self.assertEqual(read_command_links()["channels channel_list"], "fetch_channels")

    async def test_reply_to_bot_image_skips_media_and_model(self):
        self.actor.bot = False
        self.cfg["talk_channel"].update(enabled=True, channel_id="4", agent_routing=True)
        self.cfg.update(mode="CHAT", modes={"chat": True}, natural_commands={"enabled": True})
        bot = NS(user=NS(id=10, bot=True), get_context=AsyncMock(return_value=NS(valid=False)))
        settings = {"enabled": True, "allowed_channel_ids": []}
        cog = NS(bot=bot, services=self.service, moderate_message=AsyncMock(),
                 _runtime_policies=AsyncMock(return_value=(settings, {"config": self.cfg})),
                 _take_runtime_limits=AsyncMock(return_value=0), media=NS(handle=AsyncMock()),
                 _reply_to_turn=AsyncMock(),
                 _category_references=category_preview.CategoryReferences())
        image = NS(id=27, author=bot.user, guild=self.guild, channel=self.channel, attachments=[object()])
        msg = NS(author=self.actor, content="أعرض لي قنوات السيرفر", guild=self.guild, channel=self.channel,
                 mentions=[], reference=NS(resolved=image, message_id=27), reply=AsyncMock())
        with patch.object(control, "get_pending_action_context", AsyncMock(return_value=None)), patch.object(
                runtime, "access_allowed", return_value=(True, "")):
            await AITools._handle_agent_message(cog, msg)
        msg.reply.assert_awaited_once()
        self.assertEqual(msg.reply.await_args.kwargs["view"].req.kind, "channel_list")
        cog.media.handle.assert_not_awaited()
        cog._reply_to_turn.assert_not_awaited()

    async def test_private_directory_and_revocation(self):
        msg = NS(guild=self.guild, channel=self.channel, author=self.actor, reply=AsyncMock())
        self.assertTrue(await self.service.handle(msg, "اعرض لي قنوات السيرفر"))
        review = msg.reply.await_args.kwargs["view"]
        self.assertNotIn("room", msg.reply.await_args.args[0])
        self.it.message = AsyncMock()
        await review.respond(self.it)
        sent = self.it.followup.send.await_args.kwargs
        self.assertTrue(sent["ephemeral"])
        self.assertEqual(sent["embed"].description, page(self.guild, "channel_list", actor=self.actor)[0])
        self.assertIn("17 نتيجة", sent["embed"].description)
        await sent["view"].open(self.it, 1, "", True)
        second = self.it.response.edit_message.await_args.kwargs["embed"].description
        self.assertIn("room17", second)
        self.assertNotIn("hidden", second)
        self.policies["channels channel_list"] = {"enabled": False}
        await sent["view"].open(self.it, 0, "room", True)
        self.it.response.edit_message.assert_awaited_once()
        self.it.response.send_message.assert_awaited_once()

    async def test_native_bindings_and_skill_limits(self):
        for kind, command in (("channel_list", "channels channel_list"), ("roles", "tools roles"),
                              ("member_count", "tools serverinfo")):
            for key in (command, command.split()[-1]):
                self.policies[key] = {"enabled": False}
                with self.assertRaises(AccessDenied):
                    await self.service.execute(self.it, services.Request(kind), ())
                self.policies.clear()
        self.assertIn("42", await self.service.execute(self.it, services.Request("member_count"), ()))
        self.limit.return_value = 10
        with self.assertRaises(services.Notice):
            await self.service.execute(self.it, services.Request("roles"), ())
        self.it.followup.send.assert_not_awaited()


class LocalEngine(unittest.IsolatedAsyncioTestCase):
    def test_profile_phrases(self):
        for text, target in (("متى انضميت؟", "self"), ("كم علي إنذار", "self"),
                             ("كم عليه مخالفات", "reply"), ("وش وضع <@!123456789012345678>", "123456789012345678")):
            self.assertEqual(services.profile_target(text), target)

    def test_directory_steps_validate(self):
        from prime_ai.agent_actions import explicit_action
        member, role = "<@123456789012345678>", "<@&123456789012345679>"
        for text, tool in [
            (f"عط {member} رتبة {role}", "assign_role"),
            (f"شيل {role} من {member}", "remove_role"),
            (f"غير لقب {member} إلى «صقر»", "set_member_nickname"),
            ("سوي روم باسم الدعم", "create_channel"),
            ("سوي رتبه اسمها متعاونين", "create_role"),
        ]:
            self.assertEqual(runtime._validate_tool_step(explicit_action(text, 1))["tool"], tool)
            self.assertIsNone(explicit_action("لا " + text, 1))
            self.assertIsNone(explicit_action(text + " واحظره", 1))

    async def test_timeout_no_model(self):
        uid = "123456789012345678"
        cog = NS(_agent_decision=AsyncMock(), _run_action_request=AsyncMock(return_value="review"),
                 _record_message_turn=AsyncMock())
        pending = "p1:timeout:" + uid

        async def turn(text, state):
            msg = NS(content=text, guild=NS(id=1), channel=NS(id=2), author=NS(id=3),
                     id=4, mentions=[], reply=AsyncMock())
            await AITools._reply_to_turn(cog, msg, text, {}, state, [], None, 5, False, True, "CHAT", None)

        with patch.object(control, "save_pending_action_context", AsyncMock()) as save, patch.object(
                control, "clear_pending_action_context", AsyncMock()) as clear:
            await turn(f"عط <@{uid}> تايم أوت", None)
            save.assert_awaited_once_with(1, 2, 3, pending, expires_in=180)
            for invalid in ("اي", "٠ دقائق", "عشر دقايق واحظره", "99999 ساعة"):
                await turn(invalid, pending)
            cog._run_action_request.assert_not_awaited()
            await turn("إلغاء", pending)
            clear.assert_awaited_once_with(1, 2, 3)
            await turn("عشر دقايق", pending)
            cog._run_action_request.assert_awaited_once()
            call = cog._run_action_request.await_args
            self.assertEqual(call.args[3], f"timeout <@{uid}> 10 min")
            self.assertTrue(call.kwargs["require_review"])
            cog._agent_decision.assert_not_awaited()
