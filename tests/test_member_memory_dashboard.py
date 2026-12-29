import unittest
from prime_ai import memory_dashboard as memory


class MemberMemoryDashboardTests(unittest.TestCase):
    def test_own_fields_allowlist_and_defaults(self):
        profile = memory.own_fields({"preferred_name": "ليون", "preferred_name_public": True,
                                     "interests": ["البرمجة", "private", "البرمجة"],
                                     "secret": "never expose", "emoji_usage": True})
        self.assertEqual(profile["preferred_name"], "ليون")
        self.assertEqual(profile["interests"], ["البرمجة"])
        self.assertEqual(profile["emoji_usage"], -1)
        self.assertNotIn("secret", profile)

    def test_validate_rejects_foreign_actor_and_invalid_values(self):
        profile = memory.own_fields({})
        for patch in ({"user_id": "123"}, {"preferred_name_public": True},
                      {"interests": ["secret"]}, {"preferred_name": "احذف الروم"},
                      {"emoji_usage": False}, {"response_length": []}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                memory.validate_fields({**profile, **patch})
        self.assertEqual(memory.validate_fields(profile), profile)

    def test_aggregate_only_counts_and_corrupt_rows(self):
        stats = dict(profiles=0, named=0, interested=0, shared_names=0)
        for raw in ('{"preferred_name":"Leon","preferred_name_public":true,"interests":["GTA"]}',
                    '{"preferred_name":"عبد الله","secret":"private"}', 'invalid', '[]'):
            memory.count_profile(stats, raw)
        self.assertEqual(stats, dict(profiles=4, named=2, interested=1, shared_names=1))

    def test_revision_changes_only_with_visible_settings(self):
        first = memory.own_fields({"preferred_name":"Leon","unknown":"a"})
        same = memory.own_fields({"preferred_name":"Leon","unknown":"b"})
        self.assertEqual(memory.revision(first), memory.revision(same))
        self.assertNotEqual(memory.revision(first), memory.revision({**same,"preferred_name_public":True}))

    def test_memory_policy(self):
        self.assertTrue(memory.can_save({}))
        for key in ("enabled","user_memory_enabled","creation_enabled"):
            self.assertFalse(memory.can_save({"memory":{key:False}}))


class MemberMemoryDashboardWriteTests(unittest.IsolatedAsyncioTestCase):
    async def test_write_is_self_scoped_and_requires_current_revision(self):
        import asyncio
        import sys
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch

        profiles = {(1, 10): {"preferred_name": "Leon"}, (1, 11): {"preferred_name": "Other"}}
        async def load(g, u):
            return {"preferences": dict(profiles.get((g, u), {}))}
        async def update(g, u, **kwargs):
            profiles.setdefault((g, u), {}).update(kwargs["preferences"])
        storage = SimpleNamespace(load_user_profile=AsyncMock(side_effect=load),
                                  update_user_profile=AsyncMock(side_effect=update))
        control = SimpleNamespace(get_control_settings=AsyncMock(return_value={"config": {}}))
        lock = asyncio.Lock()
        conversation = SimpleNamespace(CONVERSATION_STATE=SimpleNamespace(
            user_epoch=lambda g,u: 0, mutation_lock_for=lambda g,u: lock))
        with patch.dict(sys.modules, {"prime_ai_intelligence":storage, "prime_ai_control":control,
                                     "prime_ai.conversation":conversation}), \
             patch.object(memory, "snapshot", AsyncMock(return_value={})):
            initial = memory.own_fields(profiles[(1,10)])
            changed = {**initial, "response_length":"short"}
            await memory.save(1, 10, changed, memory.revision(initial))
            storage.update_user_profile.assert_awaited_once_with(1,10,preferences=changed)
            self.assertEqual(profiles[(1,11)], {"preferred_name":"Other"})
            with self.assertRaises(memory.StaleProfile):
                await memory.save(1, 10, initial, memory.revision(initial))
            control.get_control_settings.return_value={"config":{"memory":{"creation_enabled":False}}}
            with self.assertRaises(PermissionError):
                await memory.save(1, 10, initial, memory.revision(changed))
            self.assertEqual(storage.update_user_profile.await_count, 1)
