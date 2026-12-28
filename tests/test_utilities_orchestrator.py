import os
import re
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import database
from cogs.utilities import ShortcutInteraction, Utilities, dynamic_prefix, split_discord_message


class FakeChannel:
    id = 300
    name = "general"
    mention = "#general"

    def __init__(self):
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))
        return SimpleNamespace(id=900)


class FakeAuthor:
    id = 88
    mention = "<@88>"
    bot = False

    def __init__(self, administrator=False, roles=None):
        self.guild_permissions = SimpleNamespace(administrator=administrator)
        self.roles = [SimpleNamespace(id=role_id) for role_id in (roles or [])]


class FakeGuild:
    id = 700
    name = "Orchestrator Guild"
    member_count = 42


class FakeMessage:
    def __init__(self, content, author=None):
        self.content = content
        self.author = author or FakeAuthor()
        self.guild = FakeGuild()
        self.channel = FakeChannel()


class FakeBot:
    def __init__(self):
        self.commands = []
        self.guilds = []
        self.checks = []
        self.user = SimpleNamespace(id=999)
        self.tree = SimpleNamespace(
            interaction_check=self._tree_check,
            get_command=lambda name: None,
        )

    async def _tree_check(self, interaction):
        return True

    def add_check(self, check, **kwargs):
        self.checks.append(check)

    def remove_check(self, check):
        self.checks.remove(check)

    def get_command(self, name):
        return next(
            (
                command
                for command in self.commands
                if str(getattr(command, "name", "")).casefold() == str(name).casefold()
            ),
            None,
        )

    async def get_context(self, message):
        async def invoke(command, **kwargs):
            await command.callback(context, **kwargs)

        context = SimpleNamespace(
            message=message,
            guild=message.guild,
            author=message.author,
            channel=message.channel,
            command=None,
            send=message.channel.send,
            invoke=invoke,
        )
        return context


class UtilitiesOrchestratorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        database.DB_NAME = "/tmp/test_utilities_orchestrator.db"
        if os.path.exists(database.DB_NAME):
            os.remove(database.DB_NAME)
        await database.init_db()
        self.bot = FakeBot()
        self.cog = Utilities(self.bot)

    async def asyncTearDown(self):
        await self.cog.cog_unload()

    async def test_assistant_prompt_routes_multword_policy_alias_once(self):
        self.cog.auto_responders[700] = []
        self.cog.shortcuts[700] = []
        self.cog.command_aliases[700] = {
            "قفل المحادثة": (
                "lockdown",
                {
                    "enabled": True,
                    "allowed_roles": [],
                    "allowed_channels": [],
                },
            )
        }
        message = FakeMessage(
            "يا برايم نفذ قفل المحادثة",
            author=FakeAuthor(administrator=True),
        )
        message.id = 123456789

        with (
            patch.object(
                self.cog,
                "_execute_alias_command",
                new=AsyncMock(return_value=True),
            ) as execute,
            patch.object(
                self.cog, "_send_alias_confirmation", new=AsyncMock()
            ),
        ):
            self.assertTrue(
                await self.cog.dispatch_assistant_prompt(
                    message, "نفذ قفل المحادثة"
                )
            )
            # A second listener attempting the same message must not repeat the action.
            self.assertTrue(
                await self.cog.dispatch_assistant_prompt(
                    message, "نفذ قفل المحادثة"
                )
            )

        execute.assert_awaited_once_with(message, "lockdown", "")

    async def test_assistant_prompt_routes_localized_command_label_without_saved_alias(self):
        command = SimpleNamespace(
            name="lockdown",
            qualified_name="lockdown",
            aliases=[],
            hidden=False,
        )
        self.bot.tree.walk_commands = lambda: [command]
        self.cog.auto_responders[700] = []
        self.cog.shortcuts[700] = []
        message = FakeMessage(
            "يا برايم نفذ قفل المحادثة",
            author=FakeAuthor(administrator=True),
        )
        message.id = 123456790

        with (
            patch.object(
                self.cog,
                "_execute_alias_command",
                new=AsyncMock(return_value=True),
            ) as execute,
            patch.object(
                self.cog, "_send_alias_confirmation", new=AsyncMock()
            ),
        ):
            self.assertTrue(
                await self.cog.dispatch_assistant_prompt(
                    message, "نفذ قفل المحادثة"
                )
            )

        execute.assert_awaited_once_with(message, "lockdown", "")

    async def test_ambiguous_direct_command_does_not_fall_through_to_ai(self):
        self.bot.tree.walk_commands = lambda: [
            SimpleNamespace(name="secret", qualified_name="admin secret", hidden=False),
            SimpleNamespace(name="secret", qualified_name="chat secret", hidden=False),
        ]
        self.cog.auto_responders[700] = []
        self.cog.shortcuts[700] = []
        message = FakeMessage("secret", author=FakeAuthor(administrator=True))
        message.id = 123456791

        with patch.object(
            self.cog, "_execute_alias_command", new=AsyncMock()
        ) as execute:
            self.assertTrue(
                await self.cog.dispatch_assistant_prompt(message, "secret")
            )

        execute.assert_not_awaited()
        self.assertIn("اسم الأمر غير محدد", message.channel.sent[0][0])

    async def test_dynamic_prefix_reads_shared_settings_cache(self):
        await database.update_guild_settings(700, prefix="?")
        prefixes = await dynamic_prefix(self.bot, FakeMessage("hello"))
        self.assertIn("?", prefixes)
        self.assertNotIn("!", prefixes)

    async def test_prefixless_rank_mention_is_narrowly_recognized(self):
        for content in ("لفل <@123>", "لفل <@!123>"):
            prefixes = await dynamic_prefix(self.bot, FakeMessage(content))
            self.assertEqual(prefixes[0], "")
        for content in ("لفل", "لفل عضو", "مرحبا لفل <@123>", "!لفل <@123>"):
            prefixes = await dynamic_prefix(self.bot, FakeMessage(content))
            self.assertNotIn("", prefixes)

    async def test_prefixless_rank_mention_skips_dashboard_shortcut_dispatch(self):
        message = FakeMessage("لفل <@123>")
        with (
            patch.object(self.cog, "_dispatch_policy_alias", new=AsyncMock()) as alias_dispatch,
            patch.object(self.cog, "_dispatch_shortcut", new=AsyncMock()) as shortcut_dispatch,
        ):
            await self.cog.on_message(message)
        alias_dispatch.assert_not_awaited()
        shortcut_dispatch.assert_not_awaited()

    async def test_prefix_alias_runs_global_command_policy_before_callback(self):
        command = SimpleNamespace(
            name="secret",
            qualified_name="secret",
            clean_params={},
            can_run=AsyncMock(return_value=True),
        )
        self.bot.commands.append(command)
        message = FakeMessage("secret")
        message.id = 987654321
        context = await self.bot.get_context(message)

        with (
            patch.object(
                self.cog, "command_interceptor", new=AsyncMock(return_value=True)
            ) as policy_check,
        ):
            # The fake context invokes the registered callback. No target-side effect
            # is needed here: this regression is specifically about global policy.
            with patch.object(self.cog, "_parse_alias_arguments", new=AsyncMock(return_value=({}, None))):
                await self.cog._execute_prefix_alias(message, command, "", "secret")

        policy_check.assert_awaited_once()
        command.can_run.assert_awaited_once()

    async def test_command_interceptor_blocks_disabled_and_roleless_commands(self):
        command = SimpleNamespace(qualified_name="secret")
        ctx = SimpleNamespace(
            guild=FakeGuild(),
            command=command,
            author=FakeAuthor(),
        )
        await self.cog.toggle_command(700, "secret", False, [])
        with self.assertRaises(Exception):
            await self.cog.command_interceptor(ctx)

        await self.cog.toggle_command(700, "secret", True, [123])
        with self.assertRaises(Exception):
            await self.cog.command_interceptor(ctx)
        ctx.author = FakeAuthor(roles=[123])
        self.assertTrue(await self.cog.command_interceptor(ctx))

    async def test_exact_contains_regex_variables_and_cooldown(self):
        await self.cog.add_auto_responder(
            700,
            "hello",
            "exact",
            "Hi {user} in {channel} at {server} ({members})",
            cooldown_seconds=60,
        )
        await self.cog.add_auto_responder(
            700,
            r"^price\\s+\\d+$",
            "regex",
            "price",
        )
        await database.save_auto_responder(
            700,
            "keyword",
            "contains",
            "{random:one|two}",
            cooldown_seconds=0,
        )
        await self.cog.sync_auto_responders(700)
        self.assertTrue(
            self.cog._matches(
                {"trigger": "hello", "match_type": "exact"},
                " Hello ",
            )
        )
        self.assertTrue(
            self.cog._matches(
                {
                    "trigger": r"^price\s+\d+$",
                    "match_type": "regex",
                    "_compiled": __import__("regex").compile(r"^price\s+\d+$", __import__("regex").I),
                },
                "price 20",
            )
        )
        rendered = self.cog.render_response(
            "Hi {user} {channel} {server} {members} {random:a|b}",
            FakeMessage("hello"),
        )
        self.assertIn("<@88>", rendered)
        self.assertIn("#general", rendered)
        self.assertIn("Orchestrator Guild", rendered)
        self.assertRegex(rendered, r"\b(?:a|b)\b")

        message = FakeMessage("hello")
        await self.cog.on_message(message)
        await self.cog.on_message(message)
        self.assertEqual(len(message.channel.sent), 1)

    async def test_existing_auto_responder_blocks_conflicting_shortcut(self):
        await self.cog.add_auto_responder(
            700, "status", "exact", "رد تلقائي"
        )
        with self.assertRaisesRegex(ValueError, "تعارض مع الرد التلقائي"):
            await self.cog.add_shortcut(
                700, "status", "help", target="/warn"
            )

    async def test_existing_shortcut_is_reported_as_auto_responder_conflict(self):
        await self.cog.add_shortcut(
            700, "status", "help", target="/warn"
        )
        conflicts = self.cog.find_responder_shortcut_conflicts(
            {"trigger": "status", "match_type": "exact"},
            await database.get_shortcuts(700),
        )
        self.assertEqual([item["trigger"] for item in conflicts], ["status"])
        with self.assertRaisesRegex(ValueError, "تعارض مع الاختصار"):
            await self.cog.add_auto_responder(
                700, "status", "exact", "رد تلقائي"
            )

    async def test_disabled_auto_responder_remains_visible_and_can_be_reenabled(self):
        rule = await self.cog.add_auto_responder(
            700,
            "toggle-me",
            "exact",
            "رد الحالة",
        )

        disabled = await self.cog.set_auto_responder_enabled(
            700, int(rule["id"]), False
        )
        self.assertIsNotNone(disabled)
        self.assertFalse(disabled["enabled"])
        self.assertEqual(await database.get_auto_responders(700), [])
        all_rules = await database.get_auto_responders(700, include_disabled=True)
        self.assertEqual(len(all_rules), 1)
        self.assertFalse(all_rules[0]["enabled"])
        self.assertEqual(self.cog.auto_responders[700], [])

        reenabled = await self.cog.set_auto_responder_enabled(
            700, int(rule["id"]), True
        )
        self.assertIsNotNone(reenabled)
        self.assertTrue(reenabled["enabled"])
        self.assertEqual(len(await database.get_auto_responders(700)), 1)
        self.assertEqual(len(self.cog.auto_responders[700]), 1)

    async def test_zero_cooldown_allows_repeat_responses_for_same_member(self):
        rule = await self.cog.add_auto_responder(
            700,
            "repeat",
            "exact",
            "رد تلقائي",
            cooldown_seconds=0,
            bucket_capacity=1,
        )

        first = FakeMessage("repeat")
        second = FakeMessage("repeat")
        await self.cog.on_message(first)
        await self.cog.on_message(second)

        self.assertEqual(
            [content for content, _kwargs in first.channel.sent],
            ["رد تلقائي"],
        )
        self.assertEqual(
            [content for content, _kwargs in second.channel.sent],
            ["رد تلقائي"],
        )
        bucket_key = (700, int(rule["id"]), 88)
        self.assertNotIn(bucket_key, self.cog._cooldowns)

    async def test_long_auto_response_is_saved_and_sent_without_truncation(self):
        response = "نص إعلان طويل " * 350
        await self.cog.add_auto_responder(
            700,
            "إعلان",
            "exact",
            response,
        )

        stored_rules = await database.get_auto_responders(700)
        self.assertEqual(stored_rules[0]["response"], response)

        message = FakeMessage("إعلان")
        await self.cog.on_message(message)
        chunks = [content for content, _kwargs in message.channel.sent]

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(0 < len(chunk) <= 2000 for chunk in chunks))
        self.assertEqual("".join(chunks), response)

    def test_discord_message_split_preserves_content_and_limits_each_chunk(self):
        source = ("سطر أول\n" + ("كلمة " * 850) + "\nنهاية")
        chunks = split_discord_message(source)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 2000 for chunk in chunks))
        self.assertEqual("".join(chunks), source)

    async def test_shortcut_announcement_is_cached_and_rendered(self):
        await self.cog.add_shortcut(
            700,
            "rules",
            "announcement",
            announcement="Read the rules in {channel}, {user}.",
        )
        message = FakeMessage("rules")
        await self.cog.on_message(message)
        self.assertEqual(len(message.channel.sent), 1)
        self.assertIn("Read the rules", message.channel.sent[0][1]["embed"].description)

    async def test_command_help_shortcut_renders_a_smart_embed(self):
        command = SimpleNamespace(
            name="warn",
            description="تحذير عضو",
            aliases=[],
            parameters=[
                SimpleNamespace(name="member", required=True),
                SimpleNamespace(name="reason", required=True),
            ],
        )
        self.bot.tree.get_command = lambda name: command if name == "warn" else None
        await self.cog.add_shortcut(700, "عيب", "help", target="/warn")
        await self.cog.add_shortcut(700, "تحذير", "help", target="/warn")

        message = FakeMessage("عيب", author=FakeAuthor(administrator=True))
        await self.cog.on_message(message)
        embed = message.channel.sent[0][1]["embed"]
        self.assertEqual(embed.title, "تحذير 📖")
        self.assertIn("عيب", embed.fields[0].value)
        self.assertIn("عيب @أحمد", embed.fields[1].value)
        self.assertIn("تحذير", embed.fields[2].value)
        self.assertIn("طرد الأعضاء", embed.fields[3].value)

    def test_response_error_detection_ignores_failure_words_in_success_text(self):
        interaction = ShortcutInteraction(FakeMessage("trigger"))
        interaction._record_response(
            "تم تنفيذ الأمر بنجاح؛ عدد حالات الفشل السابقة: 2", {}
        )
        self.assertFalse(interaction.response_error)

        interaction._record_response("❌ لا تملك صلاحية تنفيذ هذا الأمر", {})
        self.assertTrue(interaction.response_error)

    async def test_command_shortcut_with_successful_failure_count_is_not_reported_failed(self):
        async def callback(interaction):
            await interaction.response.send_message(
                "تم تنفيذ الأمر بنجاح؛ عدد حالات الفشل السابقة: 0"
            )

        async def check_can_run(_interaction):
            return True

        command = SimpleNamespace(
            name="status",
            qualified_name="status",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "status" else None
        await self.cog.add_shortcut(700, "الحالة", "command", target="/status")

        message = FakeMessage("الحالة")
        await self.cog.on_message(message)

        self.assertEqual(len(message.channel.sent), 1)
        self.assertEqual(
            message.channel.sent[0][0],
            "تم تنفيذ الأمر بنجاح؛ عدد حالات الفشل السابقة: 0",
        )

    async def test_command_shortcut_executes_the_real_slash_callback(self):
        async def callback(interaction):
            await interaction.response.send_message("نفّذ الأمر فعلياً")

        async def check_can_run(interaction):
            return True

        command = SimpleNamespace(
            name="warn",
            qualified_name="warn",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "warn" else None
        await self.cog.add_shortcut(700, "تحذير", "command", target="/warn")

        message = FakeMessage("تحذير", author=FakeAuthor(administrator=True))
        await self.cog.on_message(message)

        self.assertEqual(len(message.channel.sent), 1)
        self.assertEqual(message.channel.sent[0][0], "نفّذ الأمر فعلياً")

    async def test_private_shortcut_response_never_reaches_public_channel(self):
        message = FakeMessage("secret")
        message.author.send = AsyncMock(return_value=SimpleNamespace(id=901))
        interaction = ShortcutInteraction(message)
        await interaction.response.send_message("private content", ephemeral=True)
        message.author.send.assert_not_awaited()
        self.assertEqual(len(message.channel.sent), 1)
        self.assertNotIn("private content", message.channel.sent[0][0])
        await interaction.edit_original_response(content="still private")
        self.assertEqual(len(message.channel.sent), 1)

    async def test_timeout_shortcut_receipt_is_public_without_dm(self):
        message = FakeMessage("timeout")
        message.author.send = AsyncMock()
        command = SimpleNamespace(qualified_name="sanctions timeout")
        interaction = ShortcutInteraction(message, command)
        await interaction.response.send_message("تم الكتم")
        message.author.send.assert_not_awaited()
        self.assertEqual(message.channel.sent[0][0], "تم الكتم")

    async def test_grouped_command_alias_keeps_the_qualified_slash_target(self):
        executed = []

        async def callback(interaction):
            executed.append(interaction.command.qualified_name)
            await interaction.response.send_message("نفّذ الأمر المجمع فعلياً")

        async def check_can_run(interaction):
            return True

        command = SimpleNamespace(
            name="lock",
            qualified_name="chat lock",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "chat lock" else None
        self.bot.tree.walk_commands = lambda: [command]
        await self.cog.toggle_command(700, "chat lock", True, aliases=["قفل_المحادثة"])

        message = FakeMessage("قفل_المحادثة", author=FakeAuthor(administrator=True))
        await self.cog.on_message(message)

        self.assertEqual(executed, ["chat lock"])
        self.assertEqual(message.channel.sent[0][0], "نفّذ الأمر المجمع فعلياً")

    async def test_command_shortcut_executes_prefix_command_with_context(self):
        executed = []

        async def callback(ctx):
            executed.append(ctx)
            await ctx.send("نفّذ أمر Prefix فعلياً")

        command = SimpleNamespace(
            name="راتب",
            qualified_name="راتب",
            callback=callback,
            aliases=["يومي"],
            clean_params={},
        )
        self.bot.commands.append(command)
        await self.cog.add_shortcut(700, "راتب", "command", target="/راتب")

        message = FakeMessage("راتب")
        await self.cog.on_message(message)

        self.assertEqual(len(executed), 1)
        self.assertEqual(message.channel.sent[0][0], "نفّذ أمر Prefix فعلياً")

    async def test_command_shortcut_enforces_native_slash_checks(self):
        executed = []

        async def callback(interaction):
            executed.append(True)
            await interaction.response.send_message("لا يجب أن يصل هنا")

        check = AsyncMock(return_value=False)
        command = SimpleNamespace(
            name="secret",
            qualified_name="secret",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check,
        )
        self.bot.tree.get_command = lambda name: command if name == "secret" else None
        await self.cog.add_shortcut(700, "سر", "command", target="/secret")

        message = FakeMessage("سر")
        await self.cog.on_message(message)

        check.assert_awaited_once()
        self.assertEqual(executed, [])

    async def test_command_shortcut_cannot_bypass_channel_policy(self):
        executed = []

        async def callback(interaction):
            executed.append(True)
            await interaction.response.send_message("لا يجب أن يصل هنا")

        async def check_can_run(interaction):
            return True

        command = SimpleNamespace(
            name="ping",
            qualified_name="ping",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "ping" else None
        await self.cog.toggle_command(700, "ping", True, [], [301])
        await self.cog.add_shortcut(700, "بنق", "command", target="/ping")

        message = FakeMessage("بنق")
        message.author.send = AsyncMock(return_value=SimpleNamespace(id=901))
        await self.cog.on_message(message)

        self.assertEqual(executed, [])
        self.assertEqual(len(message.channel.sent), 1)
        self.assertIn("قنوات محددة", message.channel.sent[0][0])
        message.author.send.assert_not_awaited()

    async def test_moved_command_preserves_existing_dashboard_scope_and_alias(self):
        from command_policy_service import CommandPolicyDenied, ensure_command_policy
        from database import save_command_policy

        await save_command_policy(
            700, "services application_view", True, allowed_channels=[301], aliases=["راجع"],
        )
        current = await self.cog._load_command_controls(700, refresh=True)
        self.assertNotIn("services application_view", current)
        self.assertIn("manage application_view", current)
        actor = FakeAuthor(administrator=True)
        with self.assertRaisesRegex(CommandPolicyDenied, "command_channel_restricted"):
            await ensure_command_policy(700, "manage application_view", actor, 302)

        command = SimpleNamespace(name="application_view", qualified_name="manage application_view")
        self.bot.tree.walk_commands = lambda: [command]
        self.assertIs(self.cog._registered_command("services application_view"), command)
        itx = ShortcutInteraction(FakeMessage("راجع", author=actor), command)
        itx.channel_id = 302
        self.assertFalse(await self.cog.app_command_interceptor(itx))
        itx.channel_id = 301
        self.assertTrue(await self.cog.app_command_interceptor(itx))

    async def test_bare_command_keyword_shows_adaptive_help_when_arguments_are_missing(self):
        command = SimpleNamespace(
            name="warn",
            qualified_name="warn",
            description="تحذير عضو",
            aliases=["تحذير"],
            parameters=[SimpleNamespace(name="member", required=True)],
        )
        self.bot.tree.walk_commands = lambda: [command]
        self.bot.tree.get_command = lambda name: command if name == "warn" else None

        message = FakeMessage("warn", author=FakeAuthor(administrator=True))
        await self.cog.on_message(message)

        self.assertEqual(len(message.channel.sent), 1)
        embed = message.channel.sent[0][1]["embed"]
        self.assertIn("الصيغة", embed.fields[0].name)
        self.assertIn("warn", embed.fields[0].value)

    async def test_policy_alias_parses_typed_slash_arguments_and_runs_checks(self):
        target = SimpleNamespace(
            id=42,
            name="Ahmed",
            display_name="Ahmed",
            global_name="Ahmed",
            mention="<@42>",
            bot=False,
        )
        checks = []

        async def callback(interaction, member, minutes, reason="غير محدد"):
            checks.append((member, minutes, reason, interaction.namespace.member))
            await interaction.response.send_message("تم التنفيذ")

        async def check_can_run(interaction):
            checks.append(("checked", interaction.permissions))
            return True

        command = SimpleNamespace(
            name="demo",
            qualified_name="demo",
            callback=callback,
            binding=None,
            parameters=[
                SimpleNamespace(name="member", required=True, type=6),
                SimpleNamespace(name="minutes", required=True, type=4),
                SimpleNamespace(name="reason", required=False, type=3),
            ],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "demo" else None
        self.bot.tree.walk_commands = lambda: [command]
        await self.cog.toggle_command(700, "demo", True, aliases=["run"])
        message = FakeMessage("run 42 2h policy reason")
        message.guild.get_member = lambda member_id: target if member_id == 42 else None

        await self.cog.on_message(message)

        self.assertEqual(checks[0][0], "checked")
        self.assertIs(checks[1][0], target)
        self.assertEqual(checks[1][1], 120)
        self.assertEqual(checks[1][2], "policy reason")
        self.assertIs(checks[1][3], target)
        self.assertEqual(len(message.channel.sent), 1)
        self.assertEqual(message.channel.sent[0][0], "تم التنفيذ")

    async def test_factory_alias_requires_prefix_and_routes_real_command(self):
        command = SimpleNamespace(name="ban", qualified_name="ban", callback=AsyncMock())
        self.bot.tree.get_command = lambda name: command if name == "ban" else None
        self.bot.tree.walk_commands = lambda: [command]
        with patch.object(self.cog, "_execute_alias_command", new=AsyncMock(return_value=True)) as execute:
            self.assertFalse(await self.cog._dispatch_factory_alias(FakeMessage("حظر <@42>")))
            message = FakeMessage("!حظر <@42> إزعاج")
            self.assertTrue(await self.cog._dispatch_factory_alias(message))
            execute.assert_awaited_once_with(message, "ban", "<@42> إزعاج")

    async def test_exact_command_and_group_leaf_win_over_legacy_synonym(self):
        callback = AsyncMock()
        mute = SimpleNamespace(name="mute", qualified_name="mute", callback=callback)
        timeout = SimpleNamespace(name="timeout", qualified_name="timeout", callback=callback)
        jail = SimpleNamespace(name="jail", qualified_name="jail jail", callback=callback)
        group = SimpleNamespace(name="jail", qualified_name="jail", commands=[jail])
        self.bot.tree.walk_commands = lambda: [group, jail, timeout, mute]
        self.bot.tree.get_command = lambda name: {"mute": mute, "timeout": timeout, "jail": group}.get(name)
        self.assertIs(self.cog._registered_command("mute"), mute)
        self.assertIs(self.cog._registered_command("jail"), jail)
        self.assertIs(self.cog._registered_command("jail jail"), jail)

    async def test_bulk_arguments_preserve_all_members_and_duration(self):
        command = SimpleNamespace(parameters=[
            SimpleNamespace(name="members", type=3, required=True),
            SimpleNamespace(name="duration", type=3, required=True),
            SimpleNamespace(name="reason", type=3, required=False),
        ])
        values, error = await self.cog._parse_alias_arguments(
            FakeMessage(""), command, "<@123> <@456> 10m إزعاج متكرر", "massmute")
        self.assertIsNone(error)
        self.assertEqual(values, {"members": "<@123> <@456>", "duration": "10m", "reason": "إزعاج متكرر"})

    async def test_shortcut_rejects_out_of_range_and_invalid_choice(self):
        command = SimpleNamespace(parameters=[
            SimpleNamespace(name="count", type=4, required=True, min_value=1, max_value=7),
            SimpleNamespace(name="level", type=3, required=True, choices=[SimpleNamespace(value="easy")]),
        ])
        _, error = await self.cog._parse_alias_arguments(FakeMessage(""), command, "8 easy", "practice")
        self.assertIsNotNone(error)
        _, error = await self.cog._parse_alias_arguments(FakeMessage(""), command, "3 invalid", "practice")
        self.assertIsNotNone(error)
        values, error = await self.cog._parse_alias_arguments(FakeMessage(""), command, "3 easy", "practice")
        self.assertIsNone(error)
        self.assertEqual(values, {"count": 3, "level": "easy"})

    async def test_ban_optional_days_can_be_skipped_when_reason_is_text(self):
        message = FakeMessage("")
        target = SimpleNamespace(id=42)
        message.guild.get_member = lambda ident: target if ident == 42 else None
        command = SimpleNamespace(parameters=[
            SimpleNamespace(name="member", type=6, required=True),
            SimpleNamespace(name="delete_days", type=4, required=False, min_value=0, max_value=7),
            SimpleNamespace(name="reason", type=3, required=False),
        ])
        values, error = await self.cog._parse_alias_arguments(message, command, "42 إزعاج متكرر", "ban")
        self.assertIsNone(error)
        self.assertEqual(values, {"member": target, "reason": "إزعاج متكرر"})

    def test_shortcut_uses_channel_permissions_instead_of_guild_permissions(self):
        message = FakeMessage("")
        effective = SimpleNamespace(manage_messages=False)
        message.channel.permissions_for = lambda member: effective
        self.assertIs(ShortcutInteraction(message).permissions, effective)

    def test_numeric_arguments_preserve_snowflake_precision(self):
        self.assertEqual(self.cog._parse_numeric("123456789012345678", "warning_id", "integer"), 123456789012345678)
        self.assertIsNone(self.cog._parse_numeric("10m", "delete_days", "integer"))
        self.assertEqual(self.cog._parse_numeric("٢h", "minutes", "integer"), 120)

    async def test_policy_alias_does_not_confirm_callback_error(self):
        async def callback(interaction):
            await interaction.response.send_message("❌ تعذر تنفيذ العملية")

        async def check_can_run(interaction):
            return True

        command = SimpleNamespace(
            name="demo",
            qualified_name="demo",
            callback=callback,
            binding=None,
            parameters=[],
            _check_can_run=check_can_run,
        )
        self.bot.tree.get_command = lambda name: command if name == "demo" else None
        await self.cog.toggle_command(700, "demo", True, aliases=["run"])

        message = FakeMessage("run")
        await self.cog.on_message(message)

        self.assertEqual(len(message.channel.sent), 1)
        self.assertIn("❌", message.channel.sent[0][0])


if __name__ == "__main__":
    unittest.main()
