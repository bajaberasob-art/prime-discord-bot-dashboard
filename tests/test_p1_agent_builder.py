import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, Mock

import discord

from prime_ai import agent_brain, agent_builder as b
from prime_ai.agent_security import binding, dedup_key
from prime_ai.errors import AccessDenied, InvalidToolPlan

CUP = [["role", "المنظمين", 0, 0], ["category", "البطولات", 0, 0],
       ["text", "تسجيل", 2, 0], ["text", "النتائج", 2, 1],
       ["voice", "المباراة 1", 2, 0], ["voice", "المباراة 2", 2, 0],
       ["voice", "المباراة 3", 2, 1]]


class LayoutTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.guild = g = NS(id=1, owner_id=2, roles=[], categories=[], voice_channels=[], text_channels=[])
        self.actor = NS(id=2, roles=[], guild_permissions=discord.Permissions.none())
        g.me = Mock(guild_permissions=discord.Permissions.all(), top_role=5)
        g.default_role = Mock()
        self.role = MagicMock(spec=discord.Role)
        self.role.id = 111
        self.role.name = "المنظمين"
        self.role.guild = g
        self.role.permissions = discord.Permissions.none()
        self.role.managed = False
        self.role.is_default.return_value = False
        self.role.__lt__.return_value = True
        self.cat = Mock(spec=discord.CategoryChannel)
        self.cat.guild = g
        self.cat.overwrites = {}
        self.cat.id = 222
        self.cat.name = "البطولات"
        self.cat.permissions_for.return_value = discord.Permissions.all()
        g.fetch_channel = AsyncMock(return_value=self.cat)
        g.fetch_roles = AsyncMock(return_value=[self.role])
        g.create_category = AsyncMock(return_value=self.cat)
        g.create_role = AsyncMock(return_value=self.role)

        def room(name, **kw):
            return NS(id=333, guild=g, name=name, category_id=kw["category"].id,
                      overwrites_for=lambda target: kw["overwrites"][target])

        g.create_voice_channel = AsyncMock(side_effect=room)
        g.create_text_channel = AsyncMock(side_effect=room)
        self.config = {"safety": {"enabled": True, "dry_run": False}}
        self.steps = b.compile_layout(CUP)

    def test_build_route(self):
        tools = {"create_channel"}
        raw = '{"route":"BUILD"}'
        self.assertIs(agent_brain.parse_decision(raw, {}), agent_brain.INVALID)
        self.assertEqual(agent_brain.parse_decision(raw, tools).tool, "build_layout")
        raw = '{"route":"CONTINUE_BUILD"}'
        self.assertIs(agent_brain.parse_decision(raw, tools), agent_brain.INVALID)
        decision = agent_brain.parse_decision(raw, tools, pending=True)
        self.assertIn("البطولات", agent_brain.action_text(decision, "غرفتين", "قسم البطولات", None, 200))

    async def test_proposal(self):
        provider = AsyncMock(return_value=json.dumps({"items": CUP}))
        result = await b.propose(provider, None, self.guild, self.actor, NS(id=5), "ابن قسم البطولات")
        self.assertEqual(result["steps"], self.steps)
        for raw in ('{"items":[],"items":[]}', '{"items":[],"id":1}', '[]', 'bad'):
            provider.return_value = raw
            with self.assertRaises(InvalidToolPlan):
                await b.propose(provider, None, self.guild, self.actor, NS(id=5), "test")

    def test_reject_unsafe(self):
        for item in (["delete", "A", 0, 0], ["voice", "A", True, 0], ["role", "A", 0, 1],
                     ["voice", "A", 1, 0], ["text", "A", 2, 2], ["category", "A", 2, 0],
                     ["text", "A", 99999999999999999, 0], ["role", "@everyone", 0, 0],
                     ["role", "A", 0, 0, "administrator"], CUP[0]):
            with self.subTest(item=item), self.assertRaises(InvalidToolPlan):
                b.compile_layout(CUP + [item])
        with self.assertRaises(InvalidToolPlan):
            b.compile_layout([["voice", str(i), 0, 0] for i in range(13)])

    def test_private_parent(self):
        steps = b.compile_layout([CUP[0], ["category", "Staff", 0, 1], CUP[2]])
        self.assertEqual(steps[2]["layout"]["role"], 1)
        with self.assertRaises(InvalidToolPlan):
            b.compile_layout([CUP[0], ["category", "Staff", 0, 1],
                              ["role", "Other", 0, 0], ["text", "test", 2, 3]])

    def test_preview_and_binding(self):
        page = b.page(self.steps, [], self.config)
        self.assertEqual(len(page), 3)
        self.assertIn("خاص بالرتبة 1", b.preview(page))
        self.assertIn("المباراة 3", b.preview(page))
        original = binding({"steps": page})
        page[0]["build_state"]["remaining"][-1]["layout"]["role"] = 0
        self.assertNotEqual(original, binding({"steps": page}))

    def test_limits(self):
        self.config["safety"]["max_action_count"] = 2
        self.assertEqual(len(b.page(self.steps, [], self.config)), 2)
        self.config["rate_limits"] = {"action": {"limit": 1, "window_seconds": 30}}
        self.assertEqual(len(b.page(self.steps, [], self.config)), 1)

    def test_same_name_different_types(self):
        a, v = b.compile_layout([["text", "game", 0, 0], ["voice", "game", 0, 0]])
        self.assertNotEqual(dedup_key([a]), dedup_key([v]))
        self.assertEqual(dedup_key([a]), dedup_key([{"tool": "create_channel", "arguments": {"name": "Game"}}]))

    def test_admin_existing(self):
        with self.assertRaises(AccessDenied):
            b.guard(self.guild, NS(id=9, guild_permissions=discord.Permissions.none()), self.steps[0])
        self.guild.roles.append(self.role)
        with self.assertRaises(InvalidToolPlan):
            b.guard(self.guild, self.actor, self.steps[0])

    async def test_three_confirmations(self):
        todo, done, sizes = self.steps, [], []
        while todo:
            batch = json.loads(json.dumps(b.page(todo, done, self.config)))
            self.assertEqual(bool(done), b.wait_seconds(batch) > 0)
            sizes.append(len(batch))
            state = batch[0]["build_state"]
            done = list(state["done"])
            for step in batch:
                await b.create(self.guild, self.actor, step, done, self.config)
            todo = state["remaining"]
        self.assertEqual(sizes, [3, 3, 1])
        self.assertEqual(len(done), 7)
        self.guild.fetch_channel.assert_awaited_with(222)
        kwargs = self.guild.create_voice_channel.call_args.kwargs
        self.assertEqual(kwargs["category"], self.cat)
        self.assertFalse(kwargs["overwrites"][self.guild.default_role].view_channel)
        self.assertTrue(kwargs["overwrites"][self.role].view_channel)
        self.assertEqual(self.guild.create_role.call_args.kwargs["permissions"].value, 0)

    async def test_command_policy(self):
        with unittest.mock.patch.object(b, "ensure_command_policy_binding", side_effect=AccessDenied("off")):
            with self.assertRaises(AccessDenied):
                await b.check_policy(self.guild, self.actor, NS(id=1), self.steps[1])
        self.guild.create_category.assert_not_awaited()

    async def test_changed_dependency(self):
        done = []
        for step in self.steps[:2]:
            await b.create(self.guild, self.actor, step, done, self.config)
        self.role.permissions = discord.Permissions.all()
        with self.assertRaises(AccessDenied):
            await b.create(self.guild, self.actor, self.steps[3], done, self.config)
        self.config["safety"]["protected_channel_ids"] = ["222"]
        with self.assertRaises(AccessDenied):
            await b.create(self.guild, self.actor, self.steps[2], done, self.config)
        self.guild.create_text_channel.assert_not_awaited()
