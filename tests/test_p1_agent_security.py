import asyncio
import importlib.util
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import aiosqlite
import discord

from prime_ai.agent_security import binding, guard_targets
from prime_ai.agent_tools import offers, Tool
from prime_ai.errors import AccessDenied


class TestProtection(unittest.TestCase):
    def setUp(self):
        self.guild = NS(owner_id=1)
        self.actor = NS(id=2, guild_permissions=discord.Permissions.none())
        self.bot = NS(id=3, guild_permissions=discord.Permissions.all())
        self.channel = NS(id=11, category_id=12)

    def guard(self, targets, **safety):
        guard_targets(self.guild, self.actor, self.bot, "assign_role", targets, self.channel, safety)

    def test_critical_targets(self):
        for mid in (1, 2, 3):
            with self.assertRaises(AccessDenied):
                self.guard({"member": NS(id=mid)})
        with self.assertRaises(AccessDenied):
            self.guard({"member": NS(id=5, guild_permissions=discord.Permissions.all())})

    def test_protected_role_and_holder(self):
        with self.assertRaises(AccessDenied):
            self.guard({"role": NS(id=5)}, protected_role_ids=["5"])
        with self.assertRaises(AccessDenied):
            self.guard({"member": NS(id=8, roles=[NS(id=5)])}, protected_role_ids=["5"])

    def test_privilege_escalation(self):
        for permission in ("administrator", "manage_guild", "attach_files"):
            with self.assertRaises(AccessDenied):
                self.guard({"role": NS(id=9, permissions=discord.Permissions(**{permission: True}))})
        self.guard({"role": NS(id=9, permissions=discord.Permissions.none())})

    def test_protected_channel_and_parent(self):
        for target in ("11", "12"):
            with self.assertRaises(AccessDenied):
                self.guard({}, protected_channel_ids=[target])
        self.guard({}, protected_channel_ids=["15"])

    def test_pause_allows_only_reads(self):
        with self.assertRaises(AccessDenied):
            self.guard({}, p1_paused=True)
        tools = {"ban_member": Tool("ban_member", "ban", "HIGH", (), (), True),
                 "fetch_role": Tool("fetch_role", "role", "READ", (), (), True, "roles")}
        writes, reads = offers(tools, {"actions": {"ban_member": {}}, "safety": {
            "enabled": True, "p1_paused": True}}, NS(roles=[]))
        self.assertFalse(writes)
        self.assertIn("fetch_role", reads)


class TestApproval(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self, factory=None):
        async with aiosqlite.connect(self.file) as db:
            db.row_factory = factory
            yield db

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "guards.db"
        spec = importlib.util.spec_from_file_location(
            "control_for_test", Path(__file__).resolve().parents[1] / "prime_ai_control.py"
        )
        self.c = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"database": NS(connect=self.connect)}):
            spec.loader.exec_module(self.c)
        async with self.connect() as db:
            await db.executescript("""
                CREATE TABLE prime_ai_operations (
                    operation_id TEXT PRIMARY KEY, guild_id INTEGER, user_id INTEGER,
                    channel_id INTEGER, request TEXT, detected_intent TEXT, skill TEXT,
                    tools_json TEXT, target_json TEXT, permissions_json TEXT, confirmation TEXT,
                    status TEXT, steps_json TEXT, expires_at TEXT, created_at TEXT, updated_at TEXT,
                    message_id INTEGER, error TEXT, execution_result TEXT);
                CREATE TABLE prime_ai_pending_actions (guild_id INTEGER);
                CREATE TABLE prime_ai_control_settings (guild_id INTEGER PRIMARY KEY,
                    settings_json TEXT, revision INTEGER, updated_by INTEGER, updated_at TEXT);
                CREATE TABLE prime_ai_settings (guild_id INTEGER PRIMARY KEY, allowed_channel_ids TEXT,
                    allowed_channels_migrated INTEGER, revision INTEGER);
            """)
            await db.commit()

    async def operation(self, guild=1, target="123456789012345678", actor=2, steps=None):
        step = {"tool": "timeout_member", "arguments": {"user_id": target, "minutes": 10}}
        op = await self.c.create_operation(guild_id=guild, user_id=actor, channel_id=3,
            request="p1_agent:timeout_member", intent="SERVER_ACTION", skill="actions",
            steps=steps or [step], permissions={})
        await self.c.attach_operation_message(op["operation_id"], 55)
        return await self.c.get_operation(op["operation_id"])

    async def test_overlapping_plan_rolls_back_earlier_claims(self):
        a = {"tool": "create_role", "arguments": {"name": "A"}}
        b = {"tool": "create_channel", "arguments": {"name": "B"}}
        self.assertTrue(await self.c.claim_agent_operation(await self.operation(steps=[b])))
        overlap = await self.operation(steps=[a, b])
        self.assertFalse(await self.c.claim_agent_operation(overlap))
        self.assertEqual((await self.c.get_operation(overlap["operation_id"]))["status"], "PENDING")
        self.assertTrue(await self.c.claim_agent_operation(await self.operation(steps=[a])))

    async def test_racing_confirmations(self):
        op = await self.operation()
        self.assertFalse(await self.c.claim_operation(op["operation_id"], 2))
        results = await asyncio.gather(*(self.c.claim_agent_operation(op) for _ in range(5)))
        self.assertEqual(sum(results), 1)

    async def test_distinct_requests_same_target(self):
        a, b = await self.operation(), await self.operation(actor=7)
        results = await asyncio.gather(*(self.c.claim_agent_operation(op) for op in (a, b)))
        self.assertEqual(sum(results), 1)
        self.assertTrue(await self.c.claim_agent_operation(await self.operation(guild=9)))
        self.assertTrue(await self.c.claim_agent_operation(await self.operation(target="123456789012345679")))

    async def test_review_does_not_transfer(self):
        op = await self.operation()
        original = binding(op)
        for k in ("message_id", "channel_id", "guild_id", "user_id"):
            altered = dict(op, **{k: 999})
            self.assertNotEqual(original, binding(altered))
            self.assertFalse(await self.c.claim_agent_operation(altered))
        op["steps"][0]["arguments"]["minutes"] = 60
        self.assertNotEqual(original, binding(op))
        self.assertFalse(await self.c.claim_agent_operation(op))

    async def test_stop_survives_reload_and_stale_dashboard(self):
        op = await self.operation()
        cfg = self.c.normalize_control_settings({})
        cfg["safety"]["p1_paused"] = True
        cfg["safety"]["protected_role_ids"] = ["123456789012345678"]
        await self.c.save_control_settings(1, 2, cfg, 0, security_change=True)
        self.assertFalse(await self.c.claim_agent_operation(op))
        self.assertEqual((await self.c.get_operation(op["operation_id"]))["status"], "CANCELLED")
        await self.c.save_control_settings(1, 2, {}, 1)
        saved = (await self.c.get_control_settings(1))["config"]["safety"]
        self.assertTrue(saved["p1_paused"])
        self.assertEqual(saved["protected_role_ids"], ["123456789012345678"])

    async def test_expired_confirmation_rejected(self):
        op = await self.operation()
        async with self.connect() as db:
            await db.execute("UPDATE prime_ai_operations SET expires_at='2001-01-01'")
            await db.commit()
        op["expires_at"] = "2001-01-01"
        self.assertFalse(await self.c.claim_agent_operation(op))

    async def test_resume_and_reversal_are_one_choice_for_a_prior_plan(self):
        parent = await self.operation()
        async def followup(mode, name):
            op = await self.c.create_operation(guild_id=1,user_id=2,channel_id=3,
                request=f"p1_agent:{mode}:{parent['operation_id']}", intent="SERVER_ACTION",
                skill="actions", steps=[{"tool":"rename_channel","arguments":{"name":name}}], permissions={})
            await self.c.attach_operation_message(op["operation_id"], 55)
            return await self.c.get_operation(op["operation_id"])
        resume, undo = await followup("resume","first"), await followup("undo","second")
        results = await asyncio.gather(self.c.claim_agent_operation(resume), self.c.claim_agent_operation(undo))
        self.assertEqual(sum(results), 1)
