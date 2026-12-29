import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord

from prime_ai import agent_services as services, local_slash, slash_phrases, slash_targets
from prime_ai.errors import AccessDenied
from tests.p1_option_cases import CHANNEL, DIRECT, ROLE, SOURCE, USER, direct_values, service_values
from tests.test_p1_agent_extended import examples


class OptionContracts(unittest.IsolatedAsyncioTestCase):
    def test_all_examples_and_variants_resolve(self):
        for path, first, second in examples():
            with self.subTest(path=path):
                cases = direct_values if path in local_slash.ALL_ROUTES else service_values
                self.assertGreaterEqual(len(list(cases(path, (first, second)))), 2)

    def test_party_names_and_difficulty(self):
        from prime_games.party_data import GAMES
        for key, name in GAMES.items():
            for label in (key, *name.split(" · ")):
                with self.subTest(label=label):
                    req = services.parse(f"شغل {label} ضد الكمبيوتر مستوى متوسط عدد ٢")
                    self.assertEqual(req.kind, "slash:game party_ai")
                    self.assertEqual(dict(req.args), {"game_key": key, "level": "medium", "count": 2})

    def test_no_partial_options(self):
        for text in ("شغل math ضد الكمبيوتر عدد ٨", "شغل لعبة_وهمية ضد الكمبيوتر",
                     "شغل math ضد الكمبيوتر عدد ١ عدد ٢", "كافئ حضور الفعالية 12 0",
                     "كافئ حضور الفعالية 12 1000001", "صدر سجل المحادثة ٢٠١",
                     "سوي فعالية حضور «لقاء» «2032-02-30 17:00»",
                     DIRECT["event_create"][0] + " السعة ٤", "لا " + DIRECT["event_reward"][0],
                     f"حدد لقب العضو {USER}", f"حدد لقب العضو {USER} «@everyone»",
                     f"امسح لقب {USER} واطرده"):
            with self.subTest(text=text):
                self.assertIsNone(services.parse(text))
        for text in (f"اسحب رتبة {ROLE} من حاملي رتبة {ROLE}", "انشر اعلان للجميع «تنبيه» «صيانة» في هنا"):
            with self.assertRaises(services.Notice):
                services.parse(text)

    def test_relative_targets_are_frozen_before_review(self):
        message = NS(author=NS(id=1, voice=NS(channel=NS(id=12))), channel=NS(id=5))
        for text, key, value in (("رتب هذه القناة ٤", "channel", "5"), ("انسخ هذه القناة", "channel", "5"),
                                 ("تفاصيل هذه القناة", "channel", "5"), ("نقاط فعالياتي", "member", "1"),
                                 ("رتب صوتي الحالي ٢", "channel", "12"), (f"انقل إلى صوتي {USER}", "channel", "12")):
            with self.subTest(text=text):
                req = services.bind_context(services.parse(text), message)
                self.assertEqual(dict(req.args)[key], value)
        message.author.voice = None
        self.assertEqual(dict(req.args)["channel"], "12")
        with self.assertRaises(services.Notice):
            services.bind_context(services.parse(f"انقل إلى صوتي {USER}"), message)
        self.assertEqual(services.bind_context(services.parse("بروفايلي"), message).args, (1,))

    def test_defaults_and_zone(self):
        for text, limit in (("نظف الشات", 100), ("لخص الشات", 50), (f"نظف رسائل العضو {USER}", 50),
                            ("صدر سجل المحادثة ٢٠٠", 200)):
            self.assertEqual(dict(services.parse(text).args)["limit"], limit)
        args = dict(services.parse(DIRECT["event_create"][0]).args)
        self.assertEqual(args["starts_at"], "2032-01-02T15:30:00+03:00")
        self.assertEqual(args["capacity"], 10)

    async def test_disabled_selected_game_does_not_fall_back_to_default(self):
        with patch.object(local_slash, "registered"), patch.object(local_slash, "ensure_command_policy_binding"), \
                patch("prime_games.game_catalog.game_entry", new=AsyncMock(return_value={"enabled": False})) as entry:
            for path, family, key in (("game party_ai", "party", "math"), ("game ranked", "room", "dice"),
                                      ("game tournament_match", "room", "memory")):
                with self.assertRaises(AccessDenied):
                    await local_slash.authorize(None, NS(id=4, owner_id=3), None, NS(id=1, guild_permissions=NS(administrator=True)), {}, path,
                                                args=(("game_key", key),))
                entry.assert_awaited_with(4, family, key)

    async def test_mass_roles_and_event_reviews_require_owner(self):
        actor, guild = NS(id=1), NS(owner_id=2)
        for path in ("admin massrole", "event_reward", "event_create"):
            with self.assertRaises(AccessDenied):
                slash_targets.authorize(guild, None, actor, path, {})
        for text, action, scope in ((f"اسحب رتبة {ROLE} من الجميع", "remove", "all"),
                                    (f"وزع رتبة {ROLE} للبوتات", "add", "bots"),
                                    (f"اسحب رتبة {ROLE} من حاملي رتبة {SOURCE}", "remove", "role")):
            req = services.parse(text)
            self.assertEqual(req.kind, "edit:admin massrole")
            self.assertEqual(dict(req.args)["scope"], scope)
            expected = "remove_role" if action == "remove" else "assign_role"
            self.assertEqual(slash_targets.equivalent("admin massrole", req.args), expected)
            self.assertIn("سحب" if action == "remove" else "إضافة",
                          slash_phrases.preview("admin massrole", req.args, 4))

    async def test_announcement_requires_permission_at_destination(self):
        from cogs.admin_advanced import AdminAdvancedCog
        actor = NS(id=1)
        guild = NS(id=5, owner_id=1, me=NS(id=2))
        channel = NS(id=3, permissions_for=lambda m: discord.Permissions.all())
        dest = NS(id=4, guild=guild, type=discord.ChannelType.text,
                  permissions_for=lambda m: discord.Permissions(view_channel=True, send_messages=True,
                                                                manage_messages=True))
        guild.get_channel = lambda ident: dest
        req = services.parse(f"انشر اعلان للجميع «عنوان» «إعلان» في {CHANNEL}")
        with patch("prime_ai_runtime.action_access", new=AsyncMock(return_value=({}, {}, {}))):
            with self.assertRaisesRegex(AccessDenied, "mention_everyone"):
                await slash_targets.resolve(AdminAdvancedCog.announce, NS(guild=guild, channel=channel),
                                            actor, "announce", req.args, {}, edit=True)

    async def test_native_reward_receives_exact_review_and_reports_payment_even_if_post_missing(self):
        from cogs import community_events as events
        actor = NS(id=1)
        guild = NS(id=2, me=NS(id=3), owner_id=1, get_channel=lambda ident: None)
        channel = NS(id=4, permissions_for=lambda member: discord.Permissions.all())
        interaction = NS(guild=guild, channel=channel, user=actor, edit_original_response=AsyncMock())
        state = events.RewardState(4, 5, "فعالية", (10, 20))
        utilities = NS(app_command_interceptor=AsyncMock(return_value=True))
        bot = NS(get_cog=lambda name: utilities)
        command = events.CommunityEvents(bot).event_reward
        args = services.parse("كافئ حضور الفعالية ٦ ٥٠").args
        with patch.object(local_slash, "registered", return_value=command), \
                patch.object(events, "get_event", return_value={"channel_id": 4, "message_id": 5}), \
                patch.object(events, "payout_event_rewards", return_value=2) as pay:
            with self.assertRaises(AccessDenied):
                await local_slash.invoke(bot, interaction, actor, "event_reward", args, config={})
            pay.assert_not_awaited()
            await local_slash.invoke(bot, interaction, actor, "event_reward", args, config={}, reward_snapshot=state)
            pay.assert_awaited_once_with(2, 6, 50, 1, expected=state)
            result = interaction.edit_original_response.await_args.kwargs["content"]
            self.assertIn("تم صرف", result)
            self.assertIn("تعذّر تحديث", result)

    async def test_announcement_never_pings_roles_or_users(self):
        from cogs.admin_advanced import AdminAdvancedCog
        guild = NS(id=2, name="test", me=NS(id=3))
        channel = NS(id=4, mention="<#4>", send=AsyncMock(), permissions_for=lambda member: discord.Permissions.all())
        interaction = NS(guild=guild, channel=channel, user=NS(id=1))
        cog = NS(_respond=AsyncMock(), _error=AsyncMock())
        for mention in (True, False):
            await AdminAdvancedCog.announce.callback(cog, interaction, "عنوان", "إعلان", channel, mention)
            args = channel.send.await_args.kwargs
            self.assertEqual(args["content"], "@everyone" if mention else None)
            self.assertEqual(args["allowed_mentions"].everyone, mention)
            self.assertFalse(args["allowed_mentions"].roles)
            self.assertFalse(args["allowed_mentions"].users)
        channel.permissions_for = lambda member: discord.Permissions.none()
        await AdminAdvancedCog.announce.callback(cog, interaction, "عنوان", "إعلان", channel, True)
        cog._error.assert_awaited_once()
        self.assertEqual(channel.send.await_count, 2)
