import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from prime_ai import agent_builder
from prime_ai.errors import AccessDenied

A = "1581429698984939692"
B = "1581429698984939693"


@dataclass(frozen=True)
class Role:
    id: int
    position: int = 1
    managed: bool = False
    def is_default(self):
        return self.position == 0
    def __lt__(self, other):
        return self.position < other.position


class VoiceBuilderTests(unittest.IsolatedAsyncioTestCase):
    def draft(self, mode):
        return {"name": "عهد الأصدقاء", "category": "الأصدقاء", "access": mode, "roles": [A, B]}

    def test_compile_with_existing_roles(self):
        steps = agent_builder.compile_voice_draft(self.draft("visible"))
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[1]["layout"]["parent"], 1)
        self.assertEqual(steps[1]["layout"]["voice_access"]["role_ids"], [A, B])
        self.assertEqual(steps[1]["layout"]["kind"], "voice")

    def test_overwrites_visible_and_hidden(self):
        everyone, bot, a, b = Role(1, 0), Role(2, 4), Role(int(A)), Role(int(B))
        guild = SimpleNamespace(default_role=everyone, me=bot)
        for mode in ("visible", "hidden"):
            overrides = agent_builder._voice_overwrites(guild, mode, [a, b])
            self.assertIs(overrides[everyone].view_channel, mode == "visible")
            self.assertFalse(overrides[everyone].connect)
            for role in (a, b, bot):
                self.assertTrue(overrides[role].view_channel)
                self.assertTrue(overrides[role].connect)
            self.assertTrue(agent_builder._voice_verified(SimpleNamespace(overwrites=overrides), overrides))
            changed = dict(overrides)
            changed[everyone] = discord.PermissionOverwrite(view_channel=True, connect=True)
            self.assertFalse(agent_builder._voice_verified(SimpleNamespace(overwrites=changed), overrides))

    async def test_protected_and_missing_roles_are_rejected(self):
        a, b = Role(int(A)), Role(int(B))
        perms = SimpleNamespace(manage_roles=True, view_channel=True, connect=True)
        guild = SimpleNamespace(me=SimpleNamespace(guild_permissions=perms, top_role=Role(3, 5)),
                                fetch_roles=AsyncMock(return_value=[a, b]))
        step = agent_builder.compile_voice_draft(self.draft("hidden"))[1]
        self.assertEqual(await agent_builder._voice_roles(guild, step, {}), [a, b])
        with self.assertRaises(AccessDenied):
            await agent_builder._voice_roles(guild, step, {"safety": {"protected_role_ids": [A]}})
        guild.fetch_roles.return_value = [a]
        with self.assertRaises(AccessDenied):
            await agent_builder._voice_roles(guild, step, {})
