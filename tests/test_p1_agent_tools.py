import unittest
from types import SimpleNamespace as NS

from prime_ai import agent_tools as t
from prime_ai.agent_brain import parse_decision


class TestAgentTools(unittest.TestCase):
    def setUp(self):
        self.member = NS(id=10, guild=NS(owner_id=7), roles=[NS(id=9)], guild_permissions=NS(administrator=True))
        self.config = dict(safety={"enabled": True}, actions={"ban_member": {"enabled": True}})
        self.actions = {"ban_member": dict(name="حظر", risk="CRITICAL", handler="ban_member",
                                          discord_permission="ban_members")}
        self.schemas = {"ban_member": {"user_id": "id"}, "fetch_member": {"user_id": "id"}}
        self.skills = [dict(actions=["fetch_member"], key="members", required_permission="manage_guild",
                            action_permissions={"fetch_member": "view_channel"},
                            enabled=True, allowed_actions=["fetch_member"])]

    def catalog(self):
        return t.catalog(self.actions, self.schemas, self.skills, self.config)

    def offers(self):
        return t.offers(self.catalog(), self.config, self.member)

    def test_schema_and_permissions(self):
        writes, reads = self.offers()
        self.assertEqual(writes["ban_member"]["inputs"], {"user_id": "id"})
        self.assertEqual(writes["ban_member"]["permissions"], ["ban_members"])
        self.assertIn("fetch_member", reads)
        self.assertNotIn("fetch_member", writes)

    def test_unreviewed_and_mismatched_handlers_excluded(self):
        self.actions["unknown"] = dict(self.actions["ban_member"], handler="unknown")
        self.schemas["unknown"] = {}
        self.actions["ban_member"]["handler"] = "kick_member"
        self.assertEqual(set(self.catalog()), {"fetch_member"})

    def test_disabled_skill_and_disabled_action(self):
        self.skills[0]["enabled"] = False
        self.config["actions"]["ban_member"]["enabled"] = False
        self.assertEqual(self.offers(), ({}, {}))

    def test_role_and_safety(self):
        policy = self.config["actions"]["ban_member"]
        policy["allowed_roles"] = ["8"]
        self.assertFalse(self.offers()[0])
        policy["allowed_roles"] = ["9"]
        self.assertTrue(self.offers()[0])
        self.member.guild_permissions.administrator = False
        self.assertFalse(self.offers()[0])
        self.member.guild_permissions.administrator = True
        self.config["safety"]["enabled"] = False
        self.assertFalse(self.offers()[0])

    def test_routes_separate_and_no_model_arguments(self):
        writes, reads = self.offers()
        for raw in ('{"route":"READ","tool":"ban_member"}',
                    '{"route":"ACTION","tool":"fetch_member"}',
                    '{"route":"READ","tool":"fetch_member","arguments":{}}'):
            self.assertEqual(parse_decision(raw, writes, read_tools=reads).route, "STOP")
        raw = '{"route":"READ","tool":"fetch_member"}'
        self.assertEqual(parse_decision(raw, writes, read_tools=reads).route, "READ")

    def test_entity_resolution(self):
        tool = self.catalog()["fetch_member"]
        mention = "<@123456789012345678>"
        self.assertIsNone(t.read_request(tool, "عضو", None))
        request = t.read_request(tool, mention, None)
        self.assertEqual(request["arguments"], {"entity_id": "123456789012345678"})
        self.assertIsNone(t.read_request(tool, mention + " <@987654321098765432>", request))

    def test_read_reply_and_conflicting_mention(self):
        tool = self.catalog()["fetch_member"]
        request = t.read_request(tool, "من هذا؟", None, reply_id=123456789012345678)
        self.assertEqual(request["arguments"]["entity_id"], "123456789012345678")
        self.assertIsNone(t.read_request(tool, "<@987654321098765432>", None,
                                         reply_id=123456789012345678))

    def test_inventory_is_descriptive(self):
        bot = NS(tree=NS(walk_commands=lambda guild: [NS(qualified_name="ban")]),
                 walk_commands=lambda: [NS(qualified_name="profile", aliases=["p"])])
        rows = t.inventory(bot, NS(id=1), [{"command_name": "ban", "tool": "ban_member"}])
        self.assertEqual(rows, ["global /ban → ban_member", "guild /ban", "text profile (p)"])
        self.assertLess(len(t.page(["a" * 450] * 31, 3)), 2000)

    def test_every_write_has_a_receipt(self):
        args = dict(user_id="1", channel_id="2", role_id="3", message_id="4", mode="open")
        receipts = {
            "ban_member": "banned_user=1", "unban_member": "unbanned_user=1",
            "kick_member": "kicked_user=1", "timeout_member": "timeout_user=1_until=2027-01-01",
            "set_member_nickname": "changed_member_nickname=1",
            "edit_message": "edited_message_id=4", "delete_message": "deleted_message_id=4",
            "add_reaction": "reacted_message_id=4", "send_message": "sent_message_id=5",
            "reply_message": "replied_message_id=5", "create_role": "created_role_id=5",
            "delete_role": "deleted_role_id=3", "edit_role": "edited_role_id=3",
            "assign_role": "assign_role_user=1_role=3", "remove_role": "remove_role_user=1_role=3",
            "set_channel_mode": "set_channel_mode=open_channel_id=2",
            "delete_channel": "deleted_channel_id=2", "rename_channel": "renamed_channel_id=2",
            "create_channel": "created_channel_id=5",
            "summon_member": "summoned_message_id=5", "summon_everyone": "summoned_message_id=5",
            "set_channel_topic": "updated_topic_channel_id=2",
        }
        self.assertEqual(receipts.keys(), t.WRITES)
        for key, receipt in receipts.items():
            step = {"tool": key, "arguments": args}
            self.assertTrue(t.matches_result(step, receipt))
            self.assertFalse(t.matches_result(step, None))
            self.assertFalse(t.matches_result(step, "banned_user=999"))
