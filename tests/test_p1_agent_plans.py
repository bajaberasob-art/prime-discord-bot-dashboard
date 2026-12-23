import json
import unittest

from prime_ai import agent_brain as brain, agent_plans as plans


class TestPlans(unittest.TestCase):
    tools = ("create_role", "create_channel", "assign_role")

    def route(self, names, route="PLAN", pending=False, **extra):
        return brain.parse_decision(json.dumps(dict(route=route, tools=names, **extra)),
                                    self.tools, pending=pending)

    def test_routes(self):
        self.assertEqual(self.route(self.tools).tools, self.tools)
        for names in ([], ["create_role"], self.tools * 2, ["create_role", {}],
                      ["create_channel", "ban_member"], "create_role"):
            self.assertIs(self.route(names), brain.INVALID)
        self.assertIs(self.route(self.tools, arguments={}), brain.INVALID)

    def test_continue_and_reply(self):
        self.assertIs(self.route(self.tools, "CONTINUE_PLAN"), brain.INVALID)
        d = self.route(self.tools, "CONTINUE_PLAN", True)
        self.assertIn("<@12>", brain.action_text(d, "له", "أعطه رتبة", 12, 100))
        self.assertIsNone(brain.action_text(d, "له", "أعط <@34>", 12, 100))

    def test_repeated_tool_and_order(self):
        a, b, c = [{"tool": tool, "arguments": {"name": name}} for tool, name in
                   [("create_role", "A"), ("create_channel", "B"), ("create_role", "C")]]
        order = ("create_role", "create_channel", "create_role")
        self.assertFalse(plans.problem([a, b, c], order, {}))
        for steps in ([a, b], [a, c, b], [a, b, a], [a, b, c, b]):
            self.assertTrue(plans.problem(steps, order, {}))
        self.assertTrue(plans.problem([a, b, c], order, {"safety": {"max_action_count": 2}}))

    def test_conflicts(self):
        for pair, args in [(("assign_role", "remove_role"), {"role_id": "1", "user_id": "2"}),
                           (("delete_channel", "send_message"), {"channel_id": "1"})]:
            for order in (pair, pair[::-1]):
                steps = [{"tool": tool, "arguments": args} for tool in order]
                self.assertTrue(plans.problem(steps, order, {}))

    def test_report(self):
        steps = [dict(tool=n, status=s) for n, s in zip(self.tools, ("SUCCESS", "FAILED", "SKIPPED"))]
        lines = plans.progress(steps, {n: {"name": n} for n in self.tools}).splitlines()
        for line, marker in zip(lines, ("✅", "⚠️", "⏭️")):
            self.assertIn(marker, line)
