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
