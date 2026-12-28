"""Local-only contract for every documented P1 phrase and high-impact guard."""
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

import discord

from prime_ai import agent_actions, agent_services as services, local_slash, slash_phrases, slash_targets
from prime_ai.errors import AccessDenied
from routed_command_tree import LEGACY_SLASH_PATHS


def examples():
    doc = Path(__file__).resolve().parents[1] / "docs" / "P1_COMMANDS_AR.md"
    for row in doc.read_text(encoding="utf-8").splitlines():
        if row.startswith("| `/"):
            parts = row.replace("&#124;", "|").split("`")
            path = parts[1][1:]
            yield LEGACY_SLASH_PATHS.get(path, path), parts[3], parts[5]


def resolve(text):
    req = services.parse(text)
    if req and req.kind != "game":
        return req
    return agent_actions.explicit_action(text, 123456789012345678)


EXISTING = {
    "admin bot_list": "bot_list", "admin dossier": "member_profile", "admin give_role": "assign_role",
    "admin member_stats": "member_stats", "admin no_role": "no_role", "admin role_members": "role_members",
    "admin setnick": "set_member_nickname", "admin take_role": "remove_role", "ban": "ban_member",
    "channels channel_list": "channel_list", "channels create_channel": "create_channel",
    "channels delete_channel": "delete_channel", "channels rename_channel": "rename_channel",
    "channels rename_voice": "rename_channel", "channels set_topic": "set_channel_topic",
    "channels summon": "summon_member", "chat lock": "set_channel_mode", "chat unlock": "set_channel_mode",
    "event_cancel": "cancel_event", "event_create": "event", "event_reward": "award", "events": "upcoming",
    "game history": "matches", "game list": "games", "game season": "season", "kick": "kick_member",
    "leaderboard": "wealth", "profile": "products", "services application_form_toggle": "form_toggle",
    "services application_forms": "forms", "services application_view": "review_application",
    "services applications_pending": "applications", "standings": "standings", "timeout": "timeout_member",
    "tools roles": "roles", "tools userinfo": "member_profile", "tournament bracket": "bracket",
    "unban": "unban_member", "wallet": "wallet", "warnings": "member_profile",
}


class Extended(unittest.IsolatedAsyncioTestCase):
    def test_every_documented_route(self):
        rows = list(examples())
        self.assertEqual(len(rows), 246)
        self.assertEqual({p for p, _, _ in rows}, set(local_slash.ALL_ROUTES) | set(EXISTING))
        for path, first, second in rows:
            with self.subTest(path=path):
                self.assertNotEqual(first, second)
                req = resolve(first)
                self.assertEqual(req, resolve(second))
                kind = req["tool"] if isinstance(req, dict) else req.kind
                self.assertEqual(kind, EXISTING.get(path, "slash:" + path))
                for text in (first, second):
                    self.assertIsNone(resolve("لا " + text))
                    if path in slash_phrases.ROUTES:
                        self.assertIsNone(slash_phrases.parse(text + " واحظره", services.norm, services.PHRASES))

    def test_bad_arguments(self):
        for phrase in ("طرد جماعي <@123456789012345678>", "احذف رسائل 101", "اضبط التمهل 21601",
                       "سجل ملاحظة <@123456789012345678> «@everyone»", "احذف الروم الصوتي 123",
                       "قل في الشات «<@&123456789012345678>»", "انسخ ملصق https://example.org/a «رائع»",
                       "احذف رسائل 1.5", "اسجن @everyone", "اعدادات الاشتراك true", "فك التايم اوت",
                       "انشر اعلان «تنبيه» «الكل» واطرده", "امسح تحذير -2", "اعط نقاط 22 50"):
            self.assertIsNone(slash_phrases.parse(phrase, services.norm, services.PHRASES))
        self.assertEqual(services.parse("ذكرني بعد ١٠ دقايق «ABC»").args, (("delay", "10m"), ("text", "ABC")))

    def setUp(self):
        self.actor = NS(id=1, roles=[], top_role=10, guild_permissions=discord.Permissions.all())
        self.guild = NS(id=2, me=NS(id=9, top_role=15), owner_id=1)
        self.channel = NS(id=3, guild=self.guild, permissions_for=lambda _: self.actor.guild_permissions)
        self.it = NS(guild=self.guild, channel=self.channel, user=self.actor, guild_id=2, channel_id=3,
                     response=AsyncMock(), followup=AsyncMock(), message=AsyncMock(), extras={})
        self.it.response.is_done = lambda: True
        self.cfg = {"safety": {"enabled": True, "dry_run": False}, "agent": {}}

    async def test_scope_and_target_safety(self):
        self.guild.owner_id = 8
        with self.assertRaises(AccessDenied):
            slash_targets.authorize(self.guild, self.channel, self.actor, "chat nuke", self.cfg)
        self.guild.owner_id = 1
        self.cfg["safety"]["protected_channel_ids"] = ["4"]
        with self.assertRaises(AccessDenied):
            slash_targets.authorize(self.guild, self.channel, self.actor, "chat lockall", self.cfg)
        self.guild.get_channel = lambda _: NS(id=4, guild=self.guild, permissions_for=self.channel.permissions_for)
        with self.assertRaises(AccessDenied):
            await slash_targets.resolve(NS(parameters=[NS(name="channel")]), self.it, self.actor,
                                        "channels clone_channel", (("channel", "4"),), self.cfg)
        self.cfg["safety"]["protected_role_ids"] = ["99"]
        self.guild.fetch_member = AsyncMock(return_value=NS(id=5, guild=self.guild, top_role=1,
                                                           roles=[NS(id=99)], guild_permissions=discord.Permissions.none()))
        with self.assertRaises(AccessDenied):
            await slash_targets.resolve(NS(parameters=[NS(name="member")]), self.it, self.actor,
                                        "jail jail", (("member", "5"),), self.cfg)
        with self.assertRaises(AccessDenied):
            await slash_targets.resolve(NS(parameters=[]), self.it, self.actor, "chat hide", (), self.cfg)

    async def test_extra_confirmation_and_replay(self):
        service = NS(execute=AsyncMock(return_value="ok"))
        msg = NS(guild=self.guild, channel=self.channel, author=self.actor)
        for value in ("wrong", "chat nuke"):
            review = services.Review(service, msg, services.parse("طهر القناة باعادة انشائها"), ())
            await review.respond(self.it)
            modal = self.it.response.send_modal.await_args.args[0]
            service.execute.assert_not_awaited()
            modal.entry._value = value
            await modal.on_submit(self.it)
            await modal.on_submit(self.it)
        service.execute.assert_awaited_once()

    async def test_private_coupon(self):
        service = NS(execute=AsyncMock(return_value="ok"))
        msg = NS(guild=self.guild, channel=self.channel, author=self.actor)
        review = services.Review(service, msg, services.parse("استخدم كوبون للخدمة 5"), ())
        await review.respond(self.it)
        modal = self.it.response.send_modal.await_args.args[0]
        modal.entry._value = "Sample"
        await modal.on_submit(self.it)
        self.assertEqual(dict(service.execute.await_args.args[1].args)["coupon"], "Sample")
        self.assertNotIn("coupon", dict(review.req.args))

    async def test_missing_target_stays_local(self):
        msg = NS(reply=AsyncMock())
        self.assertTrue(await services.Services(None, None).handle(msg, "حذر العضو"))
        self.assertIn("@عضو", msg.reply.await_args.args[0])
        self.assertTrue(await services.Services(None, None).handle(msg, "استخدم كوبون للخدمة 5 secret"))
        self.assertNotIn("secret", msg.reply.await_args.args[0])

    async def test_native_dispatch_rechecks_before_call(self):
        from unittest.mock import patch
        from cogs.moderation import Moderation

        uid = 123456789012345678
        target = NS(id=uid, guild=self.guild, top_role=2, roles=[], guild_permissions=discord.Permissions.none())
        self.guild.fetch_member = AsyncMock(return_value=target)
        self.actor.voice = None
        self.it.edit_original_response = AsyncMock()
        cmd = NS(binding=NS(), parameters=Moderation.warn.parameters, callback=AsyncMock(),
                 _check_can_run=Moderation.warn._check_can_run)
        utilities = NS(app_command_interceptor=AsyncMock(return_value=True))
        bot = NS(get_cog=lambda _: utilities)
        fresh = AsyncMock(return_value=(NS(author=self.actor), self.cfg))
        cog = NS(bot=bot, media=NS(fresh=fresh), _take_action_rate_limits=AsyncMock(return_value=0))
        service = services.Services(cog, None)
        req = services.parse(f"اعط انذار <@{uid}> «السبب»")
        policies = {}
        with patch.object(local_slash, "registered", return_value=cmd), patch(
                "command_policy_service.get_command_policies", AsyncMock(return_value=policies)):
            await service.execute(self.it, req, ())
            cmd.callback.assert_awaited_once()
            self.assertIs(cmd.callback.await_args.kwargs["member"], target)
            self.assertEqual(cmd.callback.await_args.kwargs["reason"], "السبب")
            policies["warn"] = {"enabled": False}
            with self.assertRaises(AccessDenied):
                await service.execute(self.it, req, ())
            policies.clear()
            self.actor.guild_permissions = discord.Permissions(view_channel=True, send_messages=True)
            with self.assertRaises(AccessDenied):
                await service.execute(self.it, req, ())
            cmd.callback.assert_awaited_once()

    def test_optional_parameters(self):
        uid = "123456789012345678"
        for phrase, path, values in [
            ("توب الصوتي", "top", {"mode": "voice"}),
            (f"بطاقة مستوى <@{uid}>", "rank", {"member": uid}),
            (f"اسجن <@{uid}> بسبب «إزعاج»", "jail jail", {"member": uid, "reason": "إزعاج"}),
            ("امسح رسائل 10 البوتات", "clear", {"amount": 10, "bots_only": True}),
            (f"انشر اعلان «عنوان» «رسالة» في <#{uid}>", "announce",
             {"title": "عنوان", "content": "رسالة", "channel": uid}),
        ]:
            request = services.parse(phrase)
            self.assertEqual(request.kind, "slash:" + path)
            self.assertEqual(dict(request.args), values)
        self.assertIsNone(services.parse(f"اسجن <@{uid}> بسبب «@everyone»"))
        self.assertIsNone(services.parse(f"اسجن <@{uid}> بسبب «تنبيه» واحظره"))

    async def test_local_draft_before_malformed_slash_hint(self):
        svc = services.Services(NS(), NS())
        msg = NS(reply=AsyncMock())
        self.assertFalse(await svc.handle(msg, "ذكرني بعد ربع ساعة «اجتماع»"))
        msg.reply.assert_not_awaited()

    async def test_pending_slash_target_is_typed_and_reviewed(self):
        from unittest.mock import patch
        service = services.Services(NS(), NS())
        service.handle = AsyncMock(return_value=True)
        msg = NS(guild=self.guild, channel=self.channel, author=self.actor, reply=AsyncMock())
        with patch("prime_ai_control.save_pending_action_context", AsyncMock()) as save, patch(
                "prime_ai_control.clear_pending_action_context", AsyncMock()) as clear:
            self.assertTrue(await service.target_followup(msg, "اسجن", None))
            save.assert_awaited_once_with(2, 3, 1, "p1:slash:jail jail", expires_in=180)
            for invalid in ("اي", "<@&123456789012345678>", "<@123456789012345678> واحظره"):
                await service.target_followup(msg, invalid, "p1:slash:jail jail")
            service.handle.assert_not_awaited()
            await service.target_followup(msg, "<@123456789012345678>", "p1:slash:jail jail")
            service.handle.assert_awaited_once_with(msg, "jail jail <@123456789012345678>")
            clear.assert_awaited_once_with(2, 3, 1)
