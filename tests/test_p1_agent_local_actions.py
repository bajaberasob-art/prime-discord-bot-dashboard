import asyncio
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from prime_ai import agent_member, agent_security, agent_services, providers
from prime_ai.errors import AIProviderUnavailable


class LocalActions(unittest.IsolatedAsyncioTestCase):
    def test_profile_requests(self):
        for phrase, target in (("أعطيني تفاصيل عني", "self"), ("تفاصيل عن العضو هذا", "reply"),
                               ("معلومات عن هذا الشخص", "reply"), ("إنذارات <@!123456789012345678>", "123456789012345678")):
            self.assertEqual(agent_services.parse(phrase), agent_services.Request("member_profile", (target,)))

    def test_explicit_only(self):
        mention = "<@123456789012345678>"
        for verb in ("احضر", "لا تحظر", "هل احظر", "احظر " + mention, "timeout"):
            self.assertIsNone(agent_security.explicit_moderation(verb + " " + mention))
        step = agent_security.explicit_moderation(f"تايم أوت {mention} ١٠ دقائق")
        self.assertEqual(step["arguments"]["minutes"], 10)
        actor = NS(id=2, roles=[NS(id=4, managed=True)])
        cfg = dict(enabled=True, dry_run=False, instant_role_ids=["4"])
        self.assertFalse(agent_security.instant_allowed(NS(id=1, owner_id=3), actor, cfg, [step]))

    async def test_private_summary(self):
        now = datetime.now(timezone.utc)
        user = NS(id=7, display_name="test", created_at=now, joined_at=now, roles=[], is_timed_out=lambda: False)
        perms = NS(kick_members=False, view_audit_log=True)
        channel = NS(permissions_for=lambda _: perms)
        async def entries(**kwargs):
            for prior in (None, now + timedelta(minutes=5)):
                yield NS(target=user, created_at=now, before=NS(timed_out_until=prior),
                         after=NS(timed_out_until=now + timedelta(minutes=10)))
        guild = NS(id=1, fetch_member=AsyncMock(return_value=user), me=NS(guild_permissions=perms), audit_logs=entries)
        db = NS(member_warning_count=AsyncMock(return_value=12))
        actor = NS(id=2)
        profile = await agent_member.summary(db, guild, channel, actor, 7)
        self.assertIn("انضم", profile)
        self.assertNotIn("التحذيرات", profile)
        db.member_warning_count.assert_not_awaited()
        perms.kick_members = True
        with patch.object(agent_member, "ensure_command_policy_binding", AsyncMock()):
            profile = await agent_member.summary(db, guild, channel, actor, 7)
        db.member_warning_count.assert_awaited_once_with(1, 7)
        self.assertIn("· 12", profile)
        self.assertTrue(profile.endswith("· 1"))


class ProviderRoutes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(os.environ, {"GROQ_API_KEY": "fake", "OPENROUTER_API_KEY": "fake"}))
        self.messages = [dict(role="system", content="rules"), dict(role="user", content="x"*900),
                         dict(role="assistant", content="ok"), dict(role="user", content="now")]

    async def request(self, **options):
        return await providers.request_with_gemini_openrouter_fallback(
            None, dict(messages=self.messages, **options), timeout_seconds=10, retry_count=1,
            logger=Mock(), primary_provider=providers.GroqProvider(), allow_fallback=True)

    async def test_cooldown_uses_secondary(self):
        loop = asyncio.get_running_loop()
        response = AsyncMock(status=429, headers={"Retry-After": "25"})
        context = AsyncMock()
        context.__aenter__.return_value = response
        with self.assertRaises(AIProviderUnavailable):
            await providers.GroqProvider().complete(NS(post=Mock(return_value=context)),
                                                    {"messages": self.messages}, timeout_seconds=5)
        self.assertGreater(providers.GroqProvider.retry_at[loop], loop.time() + 20)
        with patch.object(providers.OpenRouterFreeProvider, "complete", AsyncMock(return_value=("ok", 1))), \
                patch.object(providers.GroqProvider, "complete", AsyncMock()) as primary:
            self.assertEqual((await self.request())[2], "OpenRouter Free")
            primary.assert_not_awaited()

    async def test_retry_smaller_history_or_omit_effort(self):
        for code in (400, 413):
            primary = AsyncMock(side_effect=[AIProviderUnavailable("error", status_code=code), ("ok", 1)])
            with patch.object(providers.GroqProvider, "complete", primary):
                self.assertEqual((await self.request())[2], "Groq")
            retried = primary.await_args.args[1]
            if code == 413:
                self.assertEqual(retried["messages"], [self.messages[0], self.messages[-1]])
            else:
                self.assertTrue(retried["_omit_effort"])
        self.messages[1]["media_parts"] = [{"type": "image"}]
        self.assertEqual(providers.trim_history(self.messages, 2), self.messages)


class ChannelRequests(unittest.IsolatedAsyncioTestCase):
    def test_parser_stays_local_and_requires_explicit_target(self):
        from prime_ai.agent_actions import explicit_action
        channel_id = 123456789012345678
        self.assertEqual(explicit_action("غيّر اسم هذه القناة إلى الدعم", channel_id), {
            "tool": "rename_channel", "arguments": {"channel_id": str(channel_id), "name": "الدعم"},
        })
        self.assertEqual(explicit_action("غير موضوع القناة إلى «دعم الأعضاء»", channel_id)["arguments"]["topic"],
                         "دعم الأعضاء")
        self.assertIsNone(explicit_action("لا تمنشن الكل", channel_id))
        self.assertIsNone(explicit_action("منشن الكل واحذف القناة", channel_id))
        step = explicit_action("منشن الكل", channel_id)
        self.assertEqual(step["tool"], "summon_everyone")
        owner = NS(id=3)
        config = dict(enabled=True, dry_run=False, instant_owner=True)
        self.assertFalse(agent_security.instant_allowed(NS(owner_id=3), owner, config, [step]))

    async def test_summon_requires_admin_and_only_dms_the_selected_member(self):
        import discord
        from channel_actions import summon

        guild = NS(id=7, owner_id=8, name="Test Server")
        actor = NS(id=1, guild_permissions=discord.Permissions(manage_messages=True))
        member = NS(id=3, bot=False, guild=guild, send=AsyncMock())
        perms = discord.Permissions(view_channel=False)
        channel = Mock(spec=discord.TextChannel)
        channel.guild = guild
        channel.jump_url = "https://discord.com/channels/7/10"
        channel.permissions_for.return_value = perms
        channel.send = AsyncMock()
        with self.assertRaises(PermissionError):
            await summon(channel, actor, member)
        member.send.assert_not_awaited()
        actor.guild_permissions.administrator = True
        with self.assertRaises(PermissionError):
            await summon(channel, actor, everyone=True)
        await summon(channel, actor, member, reason="راجع الإدارة")
        kwargs = member.send.await_args.kwargs
        self.assertEqual(kwargs["allowed_mentions"].to_dict(), {"parse": []})
        self.assertEqual([field.value for field in kwargs["embed"].fields], ["راجع الإدارة"])
        member.send.side_effect = discord.Forbidden(NS(status=403, reason="Forbidden"), "Closed DM")
        with self.assertRaisesRegex(PermissionError, "قد تكون رسائل العضو مغلقة"):
            await summon(channel, actor, member)
        channel.send.assert_not_awaited()


class BanHistory(unittest.IsolatedAsyncioTestCase):
    def test_explicit_days_and_review(self):
        from prime_ai.agent_actions import explicit_action, ban_history_request
        from prime_ai_runtime import _validate_tool_step, InvalidToolPlan
        text = "احظر <@123456789012345678> واحذف رسائله آخر ٣ أيام"
        self.assertTrue(ban_history_request(text))
        step = explicit_action(text + " بسبب «إغراق»", 1)
        self.assertEqual(step["delete_days"], 3)
        self.assertEqual(step["arguments"]["reason"], "إغراق")
        self.assertFalse(agent_security.instant_allowed(NS(owner_id=2), NS(id=2),
                         dict(enabled=True, dry_run=False, instant_owner=True), [step]))
        for bad in ("٨", "٠", "٣٥", "-1"):
            self.assertIsNone(explicit_action(text.replace("٣", bad), 1))
        self.assertIsNone(explicit_action("لا " + text, 1))
        self.assertNotIn("delete_days", _validate_tool_step(step))
        with self.assertRaises(InvalidToolPlan):
            _validate_tool_step(dict(step, arguments=dict(step["arguments"], delete_days=2)))

    async def test_only_confirmed_native_ban(self):
        import prime_ai_runtime as runtime
        from prime_ai.errors import AccessDenied
        step = dict(tool="ban_member", arguments={"user_id":"123456789012345678"}, delete_days=2)
        cfg = {"safety": {"dry_run": False}}
        guild, actor, target = NS(id=1), NS(id=2), NS(id=3)
        cog = NS(execute_ban_command=AsyncMock())
        bot = NS(get_cog=lambda name: cog)
        def checked(*args):
            return dict(step=runtime._validate_tool_step(step), targets={"member":target})
        with patch.object(runtime.control, "get_control_settings", AsyncMock(return_value=dict(config=cfg))), \
                patch.object(runtime, "validate_action_policy", AsyncMock(side_effect=checked)), \
                patch("prime_ai.linked_commands.ensure_command_policy_binding", AsyncMock()):
            for days in (0, 3, True):
                with self.assertRaises(AccessDenied):
                    await runtime.execute_tool(bot, guild, actor, None, step, confirmed_delete_days=days)
            cfg["safety"]["protected_channel_ids"] = ["9"]
            with self.assertRaises(AccessDenied):
                await runtime.execute_tool(bot, guild, actor, None, step, confirmed_delete_days=2)
            cog.execute_ban_command.assert_not_awaited()
            cfg["safety"].pop("protected_channel_ids")
            await runtime.execute_tool(bot, guild, actor, None, step, confirmed_delete_days=2)
            cog.execute_ban_command.assert_awaited_once_with(guild, actor, target, 2, "AIGES AI action requested")
