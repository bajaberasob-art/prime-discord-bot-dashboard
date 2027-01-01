"""P1 dashboard API, SQLite, policy and preview regressions. No live Discord calls."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import discord

import database
import prime_ai_control as control
import prime_ai_multimodal as media
import prime_ai_service as ai
import web_server as ws
from cogs.ai_tools import AITools
from prime_ai import agent_commands, agent_dashboard as dashboard, agent_schedule, providers
from prime_ai.errors import AIProviderUnavailable
from tests.dashboard_harness import CHANNELS, ROLES, Chan, FakeBot, FakeGuild
from tests.test_settings_api import call, request


class Dashboard(unittest.IsolatedAsyncioTestCase):
    async def test_only_owner_can_delegate(self):
        cfg = control.normalize_control_settings({})
        cfg["safety"]["instant_owner"] = True
        self.assertIn((await self.save(cfg, security=True))[0], (400, 403))
        self.guild.owner_id = self.uid
        cfg["safety"]["instant_role_ids"] = [str(ROLES[-1].id)]
        self.assertEqual((await self.save(cfg, security=True))[0], 400)
        cfg["safety"]["instant_role_ids"] = [str(ROLES[4].id)]
        status, data = await self.save(cfg, security=True)
        self.assertEqual(status, 200, str(data)[:200])
        saved = (await control.get_control_settings(self.guild.id))["config"]["safety"]
        self.assertTrue(saved["instant_owner"])
        self.assertEqual(saved["instant_role_ids"], [str(ROLES[4].id)])

    async def test_instant_moderation(self):
        import prime_ai_runtime as runtime
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, channel_id=self.cid, agent_routing=True)
        cfg["safety"].update(enabled=True, dry_run=False, instant_role_ids=["100000000000000044"])
        self.actor.bot = False
        self.actor.roles = [NS(id=100000000000000044, managed=False)]
        for obj, key, result in (
            (runtime, "_resolve_member", self.actor), (runtime, "validate_action_policy", None),
            (ai, "get_settings", {"enabled": True, "allowed_channel_ids": []}),
            (ai, "record_audit", None), (self.cog, "_take_action_rate_limits", 0),
        ):
            self.enterContext(patch.object(obj, key, AsyncMock(return_value=result)))
        self.enterContext(patch.object(runtime, "access_allowed", return_value=(True, "")))
        execute = self.enterContext(patch.object(runtime, "execute_tool", AsyncMock(return_value="banned_user=123456789012345678")))
        live = self.enterContext(patch.object(control, "get_control_settings", AsyncMock(return_value={"config": cfg})))
        review = self.enterContext(patch.object(self.cog, "_post_approval", AsyncMock(return_value="review")))
        async def send(uid):
            q = f"احظر <@{uid}>"
            return await self.cog._run_action_request(
                self.guild, self.actor, self.channel, q, cfg, source="p1_agent",
                forced_tool="ban_member", normalized_request=q, direct_message_id=uid)
        result = await send(123456789012345678)
        self.assertEqual(execute.await_count, 1, result)
        self.assertIn("تكرار", await send(123456789012345678))
        live.return_value = {"config": {**cfg, "safety": {**cfg["safety"], "instant_role_ids": []}}}
        await send(123456789012345679)
        execute.assert_awaited_once()
        review.assert_not_awaited()
        ai._RATE_BUCKETS.clear()
        self.actor.roles = []
        self.assertEqual(await send(123456789012345680), "review")

    async def test_local_rename_and_everyone_skip_model_and_keep_review(self):
        import prime_ai_runtime as runtime
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, channel_id=self.cid, agent_routing=True)
        cfg["safety"].update(enabled=True, dry_run=False)
        self.enterContext(patch.object(runtime, "_resolve_member", AsyncMock(return_value=self.actor)))
        self.enterContext(patch.object(runtime, "access_allowed", return_value=(True, "")))
        self.enterContext(patch.object(runtime, "validate_action_policy", AsyncMock()))
        plan = self.enterContext(patch.object(runtime, "plan_action", AsyncMock()))
        review = self.enterContext(patch.object(self.cog, "_post_approval", AsyncMock(return_value="review")))
        for tool, question in (("rename_channel", "غير اسم القناة إلى الدعم"),
                               ("summon_everyone", "منشن الكل")):
            result = await self.cog._run_action_request(
                self.guild, self.actor, self.channel, question, cfg, source="p1_agent",
                forced_tool=tool, normalized_request=question, direct_message_id=123456789012345678,
            )
            self.assertEqual(result, "review")
            steps = review.await_args.args[3]["steps"]
            self.assertEqual([step["tool"] for step in steps], [tool])
            self.assertEqual(steps[0]["arguments"]["channel_id"], self.cid)
        plan.assert_not_awaited()

    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(database, "DB_NAME", str(Path(temp.name) / "p1.sqlite")))
        await database.init_db()
        self.guild, self.bot = FakeGuild(), FakeBot()
        self.uid = 100000000000000010
        self.channel = CHANNELS[1]
        self.cid = str(self.channel.id)
        self.enterContext(patch.object(Chan, "permissions_for", return_value=discord.Permissions.all()))
        self.enterContext(patch.object(Chan, "guild", self.guild, create=True))
        self.actor = self.guild.get_member(self.uid)
        self.actor.roles = []
        self.guild.fetch_member = AsyncMock(return_value=self.actor)
        self.bot.get_guild = Mock(return_value=self.guild)
        self.cog = AITools(self.bot)
        self.bot.get_cog = Mock(return_value=self.cog)
        await self.cog.custom.store.init()
        await self.cog.scheduler.store.init()
        self.enterContext(patch.object(ws, "bot_ref", self.bot))
        self.enterContext(patch.dict(ws.SESSIONS, {"admin": {
            "id": str(self.uid), "guilds": [{"id": str(self.guild.id)}],
            "csrf": "token", "expires_at": time.time()+60,
        }}, clear=True))
        for buckets in (ws.RATE_BUCKETS, ws.GRANT_CACHE, ai._RATE_BUCKETS):
            self.enterContext(patch.dict(buckets, {}, clear=True))
        self.headers = {"Origin": "https://dash.test", "X-CSRF-Token": "token"}

    async def post(self, op, **payload):
        req = request("POST", "/ai/agent/" + op, "admin", dict(channel=self.cid, **payload), self.headers)
        req.match_info["operation"] = op
        return await call(ws.api_p1_agent, req)

    async def save(self, cfg, version=0, security=False):
        return await call(ws.api_save_prime_ai_control, request(
            "POST", "/ai/control", "admin", dict(config=cfg, revision=version, security_change=security), self.headers))

    async def test_real_catalog_without_credentials(self):
        with patch.dict(os.environ, GROQ_API_KEY="secret-token", OPENROUTER_API_KEY="other-secret"):
            status, data = await call(ws.api_get_prime_ai_control, request("GET", "/ai/control", "admin"))
        self.assertEqual(status, 200)
        self.assertNotIn("secret-token", json.dumps(data))
        self.assertNotIn("other-secret", json.dumps(data))
        tools = {row["key"] for row in data["agent"]["tools"]}
        self.assertIn("send_message", tools)
        self.assertIn("query_leveling", tools)
        self.assertEqual(data["agent"]["media"]["each"], media.MAX_ATTACHMENT_BYTES)

    async def test_saved_game_flag_does_not_break_a1_dashboard_or_runtime(self):
        previous = control.normalize_control_settings({})
        previous["agent"].update(games=True, audio=False, gemini=False)
        previous["safety"].update(p1_paused=True, protected_role_ids=[str(ROLES[2].id)])
        previous["access"]["allowed_channels"] = [self.cid]
        previous["personality"]["custom_instructions"] = "إعدادات السيرفر"
        async with database.connect() as db:
            await db.execute(
                "INSERT INTO prime_ai_control_settings "
                "(guild_id, settings_json, revision) VALUES (?, ?, ?)",
                (self.guild.id, json.dumps(previous), 7),
            )
            await db.commit()

        # The same stored policy is read by incoming Discord messages and the
        # dashboard. Existing security and agent preferences must be preserved.
        snapshot = await control.get_control_settings(self.guild.id)
        self.assertEqual(snapshot["revision"], 7)
        expected = json.loads(json.dumps(previous))
        del expected["agent"]["games"]
        self.assertEqual(snapshot["config"], expected)
        status, data = await call(ws.api_get_prime_ai_control, request("GET", "/ai/control", "admin"))
        self.assertEqual(status, 200, data)
        self.assertEqual(data["control"]["config"], expected)

        await control.save_control_settings(self.guild.id, self.uid, expected, 7)
        self.assertEqual((await control.get_control_settings(self.guild.id))["config"], expected)
        self.assertIn("games", previous["agent"])
        with self.assertRaisesRegex(ValueError, "unknown_agent_field"):
            control.normalize_control_settings(previous)
        previous["agent"]["unexpected_permission"] = True
        with self.assertRaisesRegex(ValueError, "unknown_agent_field"):
            control.normalize_control_settings(previous, allow_legacy_values=True)

    async def test_public_chat_channel_selection_and_legacy_save(self):
        cfg = control.normalize_control_settings({})
        public_id = str(CHANNELS[0].id)
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=self.cid,
                                   public_chat_enabled=True, public_channel_id=public_id)
        status, data = await self.save(cfg)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["control"]["config"]["talk_channel"], cfg["talk_channel"])
        old_client = json.loads(json.dumps(cfg))
        del old_client["talk_channel"]["public_chat_enabled"]
        del old_client["talk_channel"]["public_channel_id"]
        status, data = await self.save(old_client, version=1)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["control"]["config"]["talk_channel"], cfg["talk_channel"])
        cfg["talk_channel"]["public_channel_id"] = self.cid
        self.assertEqual((await self.save(cfg, version=2))[0], 400)
        cfg["talk_channel"]["public_channel_id"] = public_id
        cfg["access"]["allowed_channels"] = [self.cid]
        self.assertEqual((await self.save(cfg, version=2))[0], 400)

    async def test_social_style_save_preview_and_legacy_policy(self):
        from prime_ai import social
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=self.cid,
                                   public_chat_enabled=True, public_channel_id=str(CHANNELS[0].id))
        cfg["social"].update(style="formal", length=15, initiative=0, humor=0)
        status, data = await self.save(cfg)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["control"]["config"]["social"], cfg["social"])
        old = json.loads(json.dumps(cfg))
        old.pop("social")
        self.assertEqual((await self.save(old, version=1))[0], 200)
        self.assertEqual((await control.get_control_settings(self.guild.id))["config"]["social"], cfg["social"])
        preview = self.enterContext(patch.object(ai, "generate_response", AsyncMock(return_value="مرحبًا بك.")))
        draft = social.normalize({"style": "playful", "length": 25})
        status, data = await self.post("social", action="preview", prompt="هلا", style=draft)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["message"], "مرحبًا بك.")
        self.assertEqual(preview.await_args.kwargs["social_preview"], draft)
        self.assertTrue(preview.await_args.kwargs["public_chat"])
        self.assertFalse(preview.await_args.kwargs["include_memories"])
        self.assertEqual((await control.get_control_settings(self.guild.id))["config"]["social"], cfg["social"])
        self.assertEqual((await self.post("social", action="preview", prompt="هلا", style={"humor": True}))[0], 400)
        self.actor.guild_permissions.administrator = False
        self.assertEqual((await self.post("social", action="stats"))[0], 403)

    async def test_social_memory_management_is_scoped_to_session_member(self):
        import prime_ai_persistence as persistence
        cfg = control.normalize_control_settings({})
        public_id = CHANNELS[0].id
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=self.cid,
                                   public_chat_enabled=True, public_channel_id=str(public_id))
        self.assertEqual((await self.save(cfg))[0], 200)
        for mid, uid, topic in ((1, self.uid, "public_chat"), (2, self.uid+1, "public_chat"), (3, self.uid, "general")):
            await persistence.record_turn(turn_key=f"social:{mid}", guild_id=self.guild.id,
                channel_id=public_id, user_id=uid, topic_key=topic, user_content=f"turn{mid}", assistant_content="answer")
        status, data = await self.post("social", action="stats")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["memory"], {"turns":2,"members":2,"own_turns":1})
        status, data = await self.post("social", action="memory", user_id=str(self.uid+1))
        self.assertEqual(status, 200, data)
        self.assertEqual(data["turns"][0]["content"], "turn1")
        self.assertEqual((await self.post("social", action="forget"))[0], 400)
        self.assertEqual((await self.post("social", action="forget", confirm=True, user_id=str(self.uid+1)))[0], 200)
        self.assertEqual(await persistence.load_turns(self.guild.id, public_id, self.uid, "public_chat"), [])
        self.assertEqual(len(await persistence.load_turns(self.guild.id, public_id, self.uid+1, "public_chat")), 2)
        self.assertEqual(len(await persistence.load_turns(self.guild.id, public_id, self.uid, "general")), 2)

    async def test_public_channel_bypasses_all_pending_action_routing(self):
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=self.cid,
                                   public_chat_enabled=True, public_channel_id=str(CHANNELS[0].id))
        self.actor.bot = False
        self.enterContext(patch.object(self.bot, "user", NS(id=4242), create=True))
        self.enterContext(patch.object(self.bot, "get_context", AsyncMock(return_value=NS(valid=False)), create=True))
        self.enterContext(patch.object(self.cog, "moderate_message", AsyncMock()))
        self.enterContext(patch.object(self.cog, "_runtime_policies", AsyncMock(return_value=(
            {"enabled": True, "allowed_channel_ids": []}, {"config": cfg}))))
        run_public = self.enterContext(patch.object(self.cog, "_public_chat_turn", AsyncMock()))
        pending = self.enterContext(patch.object(control, "get_pending_action_context", AsyncMock()))
        msg = NS(guild=self.guild, author=self.actor, channel=CHANNELS[0], id=90001,
                 mentions=[], content="وش علومك", reference=None, reply=AsyncMock())
        await self.cog._handle_agent_message(msg)
        run_public.assert_awaited_once()
        pending.assert_not_awaited()
        msg.channel, msg.id, msg.content, msg.mentions = CHANNELS[2], 90002, "<@4242> هلا", [NS(id=4242)]
        await self.cog._handle_agent_message(msg)
        run_public.assert_awaited_once()
        msg.reply.assert_not_awaited()
        pending.assert_not_awaited()
        # Previous brand calls are social-only; unrelated retired aliases remain silent.
        from prime_ai import social
        self.enterContext(patch.object(social, "ATTENTION", social.Attention()))
        self.enterContext(patch.object(self.cog, "_take_runtime_limits", AsyncMock(return_value=0)))
        for idx, channel in enumerate((CHANNELS[0], self.channel)):
            for j, content in enumerate(("يا برايم هلا", "P1 احذف الرسائل", "هلا يا إبراهيم", "يا بي ون")):
                msg.channel, msg.id, msg.content, msg.mentions = channel, 90010+idx*10+j, content, []
                await self.cog._handle_agent_message(msg)
        self.assertEqual(run_public.await_count, 3)
        for call_args, prompt in zip(run_public.await_args_list[1:], ("هلا", "احذف الرسائل")):
            self.assertEqual(call_args.args[1], prompt)
            self.assertTrue(call_args.kwargs["legacy"])
            self.assertTrue(call_args.kwargs["addressed"])
        pending.assert_not_awaited()
        # Admin legacy calls only receive one correction and never dispatch actions.
        msg.reply.assert_awaited_once()
        self.assertIn("إيقوس", msg.reply.await_args.args[0])
        msg.channel, msg.id, msg.content = CHANNELS[0], 90100, "يا إي ون"
        await self.cog._handle_agent_message(msg)
        self.assertEqual(run_public.await_count, 4)
        self.assertEqual(run_public.await_args.args[1], "هلا")
        self.assertTrue(run_public.await_args.kwargs["addressed"])
        self.assertFalse(run_public.await_args.kwargs["legacy"])
        pending.assert_not_awaited()

    async def test_public_dialogue_persists_only_the_public_topic(self):
        from prime_ai import dialogue, public_chat
        from prime_ai.conversation import ConversationStateStore
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=str(CHANNELS[0].id),
                                   public_chat_enabled=True, public_channel_id=self.cid)
        self.enterContext(patch.object(control, "get_control_settings", AsyncMock(return_value={"config": cfg})))
        previous = [{"role": "user", "content": "كنا نسولف عن البرمجة"}, {"role": "assistant", "content": "إيه صح"}]
        load = self.enterContext(patch.object(dialogue.persistence, "load_turns", AsyncMock(return_value=previous)))
        record = self.enterContext(patch.object(dialogue.persistence, "record_turn", AsyncMock()))
        self.enterContext(patch.object(dialogue.intelligence, "load_user_profile", AsyncMock(return_value={})))
        model = self.enterContext(patch.object(ai, "generate_response", AsyncMock(return_value="كمل وش صار؟")))
        store = ConversationStateStore()
        store.record_turn((self.guild.id, self.channel.id, self.uid), "PRIVATE_ADMIN", "PRIVATE_ANSWER")
        answer = await dialogue.generate_public_response(None, self.guild, self.actor, self.channel,
            "وبعدين؟", store=store, config=cfg, context={}, mode="CHAT", turn_key="public:test")
        self.assertEqual(answer, "كمل وش صار؟")
        load.assert_awaited_once_with(
            self.guild.id, self.channel.id, self.uid, public_chat.TOPIC,
            limit=20, recall_query="وبعدين؟", recent_turns=6,
        )
        self.assertEqual(model.await_args.kwargs["conversation"], previous)
        self.assertTrue(model.await_args.kwargs["public_chat"])
        self.assertFalse(model.await_args.kwargs["include_memories"])
        self.assertNotIn("PRIVATE_ADMIN", str(model.await_args))
        self.assertEqual(record.await_args.kwargs["topic_key"], public_chat.TOPIC)

    async def test_public_response_uses_cheap_chat_provider_and_no_private_sources(self):
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, agent_routing=True, channel_id=str(CHANNELS[0].id),
                                   public_chat_enabled=True, public_channel_id=self.cid)
        self.enterContext(patch.object(control, "get_control_settings", AsyncMock(return_value={"config": cfg})))
        self.enterContext(patch.object(ai, "get_settings", AsyncMock(return_value={"enabled": True, "allowed_channel_ids": [], "system_prompt": "PRIVATE_ADMIN_INSTRUCTIONS"})))
        self.enterContext(patch.object(control, "check_usage_budget", AsyncMock(return_value={"exceeded": False})))
        self.enterContext(patch.object(control, "record_request", AsyncMock()))
        self.enterContext(patch.object(ai, "record_audit", AsyncMock()))
        provider = self.enterContext(patch.object(ai, "request_with_gemini_openrouter_fallback", AsyncMock(return_value=("هلا والله", 20, "Groq", "test"))))
        memories = self.enterContext(patch.object(ai, "list_context_memories", AsyncMock()))
        knowledge = self.enterContext(patch.object(ai.prime_ai_knowledge, "retrieve", AsyncMock()))
        answer = await ai.generate_response(NS(closed=False), self.guild.id, self.uid, self.channel.id,
            "هلا", public_chat=True, context={"user_profile": {"last_topic": "PRIVATE_ADMIN_TOPIC", "preferences": {"preferred_name": "PRIVATE_NAME"}}})
        self.assertEqual(answer, "هلا والله")
        payload = provider.await_args.args[1]
        self.assertEqual(payload["thinking_level"], "low")
        self.assertLessEqual(payload["max_tokens"], 180)
        self.assertNotIn("PRIVATE_", json.dumps(payload))
        memories.assert_not_awaited()
        knowledge.assert_not_awaited()
        with self.assertRaises(ai.AIChannelDenied):
            await ai.generate_response(NS(closed=False), self.guild.id, self.uid, CHANNELS[2].id, "هلا", public_chat=True)

    async def test_inventory_separates_routed_tools_from_guild_aliases(self):
        self.bot.walk_commands = lambda: [NS(qualified_name="rank", aliases=["lvl"])]
        self.bot.tree = NS(walk_commands=lambda guild=None: [] if guild else [
            NS(qualified_name="chat lock"), NS(qualified_name="other lock"), NS(qualified_name="tools roleinfo")])
        with patch.object(database, "get_command_policies", AsyncMock(return_value={
                "chat lock": {"aliases": ["قفل"], "enabled": False}})), patch.object(
                database, "get_shortcuts", AsyncMock(return_value=[
                    dict(trigger="فتح", target_type="slash", target="chat unlock")])):
            status, data = await self.post("inventory")
        self.assertEqual(status, 200, data)
        self.assertEqual(set(data["commands"]), {
            "text rank (lvl)", "global /chat lock → set_channel_mode", "global /other lock",
            "global /tools roleinfo → fetch_role", "alias قفل → chat lock (معطّل)",
            "shortcut فتح → slash chat unlock"})

    async def test_session_csrf_and_revoked_admin(self):
        req = request("POST", "/ai/agent/jobs", "admin", {"action": "list"})
        req.match_info["operation"] = "jobs"
        self.assertEqual((await call(ws.api_p1_agent, req))[0], 403)
        self.actor.guild_permissions.administrator = False
        self.assertEqual((await self.post("jobs", action="list"))[0], 403)
        self.assertEqual((await self.post("commands", action="list"))[0], 403)

    async def test_security_change_scoped_and_revision_checked(self):
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, channel_id=self.cid, agent_routing=True)
        cfg["safety"].update(p1_paused=True, protected_role_ids=[str(ROLES[2].id)])
        cfg["agent"].update(audio=False, gemini=False)
        status, data = await self.save(cfg, security=True)
        self.assertEqual(status, 200, data)
        self.assertEqual((await self.save(cfg, security=True))[0], 409)
        legacy = control.normalize_control_settings({})
        del legacy["agent"]
        status, data = await self.save(legacy, version=1)
        self.assertEqual(status, 200)
        saved = data["control"]["config"]
        self.assertTrue(saved["safety"]["p1_paused"])
        self.assertFalse(saved["agent"]["audio"])
        self.assertNotIn("games", saved["agent"])
        self.assertFalse(saved["agent"]["gemini"])
        other = await control.get_control_settings(self.guild.id + 1)
        self.assertFalse(other["config"]["safety"]["p1_paused"])

    async def test_pause_only_can_survive_a_deleted_channel(self):
        cfg = control.normalize_control_settings({})
        cfg["talk_channel"].update(enabled=True, channel_id="123456789012345678", agent_routing=True)
        await control.save_control_settings(self.guild.id, self.uid, cfg, 0)
        cfg["safety"]["p1_paused"] = True
        cfg["agent"]["audio"] = not cfg["agent"]["audio"]
        self.assertEqual((await self.save(cfg, 1, security=True))[0], 400)
        cfg["agent"]["audio"] = not cfg["agent"]["audio"]
        self.assertEqual((await self.save(cfg, 1, security=True))[0], 200)
        cfg["safety"]["p1_paused"] = False
        self.assertEqual((await self.save(cfg, 2, security=True))[0], 400)

    async def test_unknown_targets_and_bad_flags_rejected(self):
        cfg = control.normalize_control_settings({})
        cfg["safety"]["protected_role_ids"] = ["123456789012345678"]
        self.assertEqual((await self.save(cfg, security=True))[0], 400)
        cfg["agent"]["images"] = "yes"
        self.assertEqual((await self.save(cfg))[0], 400)

    async def test_builder_preview_never_offers_or_executes(self):
        self.cog._run_action_request = AsyncMock()
        status, result = await self.post("build", action="preview", items=[["category", "قسم", 0, 0],
                                                                           ["text", "chat", 1, 0]])
        self.assertEqual(status, 200)
        self.assertIn("chat", result["message"])
        self.cog._run_action_request.assert_not_awaited()
        self.assertEqual((await self.post("build", action="review", items=[["role", "test", 0, 0]]))[0], 403)
        self.assertEqual((await self.post("build", action="preview", items=[["text", "chat", 1, 0]]))[0], 400)

    async def test_preview_reports_provider_failures_without_echoing_prompts(self):
        for upstream, expected in [(429, 429), (500, 503)]:
            with patch.object(ai, "generate_response", AsyncMock(
                    side_effect=ai.AIProviderUnavailable("internal", status_code=upstream))):
                status, result = await self.post("preview", prompt="private prompt")
            self.assertEqual(status, expected)
            self.assertNotIn("private prompt", str(result))
            self.assertNotIn("internal", str(result))

    async def test_playground_preview_cannot_execute_or_change_saved_style(self):
        self.cog._run_action_request = AsyncMock()
        with patch.object(ai, "generate_response", AsyncMock(return_value="رد")) as generate:
            status, result = await self.post("preview", prompt="احذف القناة", personality={"humor": 9})
        self.assertEqual(status, 200, result)
        self.assertEqual(generate.await_args.kwargs["preview_personality"], {"humor": 9})
        self.assertFalse(generate.await_args.kwargs["include_memories"])
        self.assertNotEqual((await control.get_control_settings(self.guild.id))["config"]["personality"]["humor"], 9)
        self.cog._run_action_request.assert_not_awaited()

    async def test_command_create_stale_edit_and_reopen(self):
        self.cog.custom.conflict = AsyncMock()
        self.cog.custom.authorize = AsyncMock()
        payload = dict(action="save", name=".test", text="أهلًا {user}", icon=False, title="", button="",
                       cooldown=45, allowed_roles=[str(ROLES[2].id)], owner=42, reply_mode="menu",
                       replies=[dict(label="الدعم", text="أهلًا {user}")])
        status, data = await self.post("commands", **payload)
        self.assertEqual(status, 200, data)
        self.cog.custom.authorize.assert_awaited_once()
        self.cog.custom.store = agent_commands.Store(database.connect)
        item = (await self.post("commands", action="list"))[1]["commands"][0]
        self.assertEqual(item["owner"], str(self.uid))
        self.assertEqual(item["cooldown"], 45)
        self.assertEqual(item["reply_mode"], "menu")
        self.assertEqual(item["replies"], payload["replies"])
        self.assertFalse(agent_commands.can_use(item, self.actor))
        self.actor.roles = [ROLES[2]]
        self.assertTrue(agent_commands.can_use(item, self.actor))
        self.assertIn(self.actor.display_name, agent_commands.render(self.guild, item, self.actor)["content"])
        self.assertEqual((await self.post("commands", **payload))[0], 400)
        self.assertEqual((await self.post("commands", action="disable", name=".test", revision=item["revision"]))[0], 200)

    async def test_command_channels_validated_and_preserved(self):
        base = dict(name=".test", text="hello", icon=False, title="", button="", cooldown=0, allowed_roles=[])
        for invalid in ([self.cid, self.cid], ["999"], [None], self.cid):
            with self.assertRaises(dashboard.Notice):
                dashboard.command_from_form(self.guild, self.uid, dict(base, allowed_channels=invalid), None)
        item = dashboard.command_from_form(self.guild, self.uid, dict(base, allowed_channels=[self.cid]), None)
        updated = dashboard.command_from_form(self.guild, self.uid, base, item)
        self.assertEqual(updated["allowed_channels"], [self.cid])
        self.assertTrue(agent_commands.can_use(updated, self.actor, self.channel))

    async def test_command_injection_and_unknown_roles(self):
        base = dict(name=".test", text="hello", icon=False, title="", button="", cooldown=0, allowed_roles=[])
        for changes in (dict(text="@everyone"), dict(name=".x .y"), dict(cooldown=True),
                        dict(cooldown=-1), dict(allowed_roles=["1"]), dict(role_id="123")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                dashboard.command_from_form(self.guild, self.uid, dict(base, **changes), None)

    async def test_jobs_are_reloaded_by_guild_and_revision(self):
        self.cog.scheduler.check = AsyncMock(return_value=(None, None, None, {"safety": {"dry_run": False}}))
        status, result = await self.post("jobs", action="add", kind="remind", text="جلسة", repeat="daily", when="21:00")
        self.assertEqual(status, 200, result)
        self.cog.scheduler.check.assert_awaited_once()
        self.cog.scheduler.store = agent_schedule.Store(database.connect)
        item = (await self.post("jobs", action="list"))[1]["jobs"][0]
        self.assertEqual(item["source"], self.cid)
        change = dict(id=item["id"], revision=item["revision"], action="pause")
        self.assertEqual((await self.post("jobs", **change))[0], 200)
        self.assertEqual((await self.post("jobs", **change))[0], 400)
        self.assertEqual(await self.cog.scheduler.store.listing(self.guild.id+1), [])

    async def test_disabled_attachment_skipped_before_read(self):
        file = NS(filename="note.ogg", content_type="audio/ogg", read=AsyncMock())
        result = await media.prepare_inputs(attachments=[file], media_policy={"audio": False})
        file.read.assert_not_awaited()
        self.assertFalse(result.parts)
        self.assertTrue(result.warnings)

    async def test_disabled_providers_do_not_receive_requests(self):
        adapter = NS(complete=AsyncMock())
        with patch.dict(os.environ, GROQ_API_KEY="secret", OPENROUTER_API_KEY="", GEMINI_API_KEY=""):
            with self.assertRaises(AIProviderUnavailable):
                await providers.request_with_gemini_openrouter_fallback(
                    None, {}, timeout_seconds=5, retry_count=0, logger=Mock(), primary_provider=adapter,
                    allow_groq=False)
        adapter.complete.assert_not_awaited()

    async def test_repair_cannot_supply_its_own_target(self):
        service = self.cog.server_audit
        service.authorize = AsyncMock(return_value=(self.actor, {}))
        service.repair = AsyncMock()
        with patch.object(dashboard.audit, "scan", AsyncMock(return_value=([], (0, 0, 0)))):
            status, _ = await self.post("diagnostics", action="repair", id="missing", fix="ticket", target=123)
        self.assertEqual(status, 400)
        service.repair.assert_not_awaited()

    async def test_local_layout_and_event(self):
        self.cog._run_action_request = AsyncMock()
        status, result = await self.post("build", action="preview", layout_prompt="جهز نظام السجن كامل")
        self.assertEqual(status, 200, result)
        self.assertIn("يقرؤون فقط", result["message"])
        self.cog._run_action_request.assert_not_awaited()
        self.cog.scheduler.check = AsyncMock(return_value=(None, None, None, {"safety": {"dry_run": False}}))
        status, result = await self.post("jobs", action="add", kind="join", text="مرحبا", repeat="event", when="")
        self.assertEqual(status, 200, result)
        self.assertIn("انضمام", (await self.post("jobs", action="list"))[1]["jobs"][0]["description"])
