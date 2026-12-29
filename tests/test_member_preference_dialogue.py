import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from prime_ai import dialogue


class MemberNameDialogueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.profiles = {}
        self.guild = SimpleNamespace(id=10)
        self.channel = SimpleNamespace(id=20)
        self.store = SimpleNamespace(
            user_epoch=lambda g, u: 0,
            mutation_lock_for=lambda g, u: asyncio.Lock(),
        )
        async def load(g, u):
            return {"preferences": dict(self.profiles.get((g, u), {}))}
        async def update(g, u, **kwargs):
            self.profiles.setdefault((g, u), {}).update(kwargs["preferences"])
        self.load = AsyncMock(side_effect=load)
        self.update = AsyncMock(side_effect=update)
        for name, mock in [("load_user_profile", self.load), ("update_user_profile", self.update)]:
            patcher = patch.object(dialogue.intelligence, name, mock)
            patcher.start()
            self.addCleanup(patcher.stop)

    async def ask(self, user_id, text, config=None, guild=None):
        return await dialogue.handle_preferred_name(
            guild or self.guild, SimpleNamespace(id=user_id), self.channel, text,
            store=self.store, config=config or {},
        )

    async def test_member_and_guild_isolation_and_update(self):
        self.assertIn("ماريسال", await self.ask(1, "ناديني ماريسال"))
        self.assertIn("ليون", await self.ask(2, "نادني ليون"))
        self.assertIn("ماريسال", await self.ask(1, "وش اسمي؟"))
        self.assertIn("ليون", await self.ask(2, "وش اسمي؟"))
        self.assertIn("ما عندي", await self.ask(1, "وش اسمي؟", guild=SimpleNamespace(id=11)))
        self.assertIn("مريم", await self.ask(1, "ناديني مريم"))
        self.assertIn("مريم", await self.ask(1, "وش اسمي؟"))
        self.assertIn("مسحت", await self.ask(1, "امسح اسمي"))
        self.assertIn("ما عندي", await self.ask(1, "وش اسمي؟"))
        self.assertIn("ليون", await self.ask(2, "وش اسمي؟"))

    async def test_policy_and_failures(self):
        self.assertIn("متوقف", await self.ask(1, "نادني ليون", {"memory": {"creation_enabled": False}}))
        self.update.assert_not_awaited()
        self.assertIn("متوقف", await self.ask(1, "وش اسمي؟", {"memory": {"retrieval_enabled": False}}))
        self.load.assert_not_awaited()
        self.update.side_effect = RuntimeError("storage unavailable")
        self.assertIn("ما قدرت", await self.ask(1, "نادني ليون"))
        self.assertIsNone(await self.ask(1, "وش اسمها؟"))
