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


class TestRecovery(unittest.TestCase):
    def test_only_known_unstarted_steps_are_resumed(self):
        from prime_ai.agent_recovery import recovery_steps, parse
        from prime_ai.agent_services import Notice
        request = parse("استأنف الخطة " + "a"*24)
        self.assertEqual(request.kind, "plan_resume")
        first = {"tool":"rename_channel", "arguments":{"channel_id":"123", "name":"new"}, "status":"SUCCESS"}
        later = {"tool":"send_message","arguments":{"content":"hello"}, "status":"FAILED","retryable":True}
        operation = {"request":"p1_agent:plan","status":"FAILED","steps":[first,later]}
        self.assertEqual([s["tool"] for s in recovery_steps(operation, False)], ["send_message"])
        later["retryable"] = False
        with self.assertRaises(Notice):
            recovery_steps(operation, False)

    def test_reverse_order_and_refuse_incomplete_undo(self):
        from prime_ai.agent_recovery import recovery_steps
        from prime_ai.agent_services import Notice
        steps = [{"status":"SUCCESS","undo_step":{"arguments":{"name":name}}} for name in ("a","b")]
        operation = {"request":"p1_agent:plan","status":"SUCCESS","steps":steps}
        self.assertEqual([s["arguments"]["name"] for s in recovery_steps(operation, True)], ["b","a"])
        steps[-1].pop("undo_step")
        with self.assertRaises(Notice):
            recovery_steps(operation, True)


class TestRecoveryScope(unittest.IsolatedAsyncioTestCase):
    async def test_recovery_from_integer_database_scope(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from prime_ai.agent_recovery import snapshot
        from prime_ai.agent_services import Request
        from prime_ai.errors import AccessDenied
        from prime_ai_control import timestamp
        steps = [{"tool":"rename_channel","status":"SUCCESS"}, {
            "tool":"send_message","status":"FAILED","retryable":True,"arguments":{"content":"continue"}
        }]
        record = dict(guild_id=1, channel_id=2, user_id=3, request="p1_agent:plan",
                      steps=steps, updated_at=timestamp(), status="FAILED")
        request = Request("plan_resume", ("a"*24,))
        with patch("prime_ai_control.get_operation", AsyncMock(return_value=record)):
            result = await snapshot(SimpleNamespace(id=1),SimpleNamespace(id=2),SimpleNamespace(id=3),request)
            self.assertEqual(result[0]["status"], "PENDING")
            with self.assertRaises(AccessDenied):
                await snapshot(SimpleNamespace(id=1),SimpleNamespace(id=9),SimpleNamespace(id=3),request)
