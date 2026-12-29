"""Regression tests for capability awareness, routing and safe styling context."""
import asyncio
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from prime_ai import agent_brain, agent_capabilities, agent_tools, bulk_rename, category_preview


def tool(key, label, *, enabled=True, skill=""):
    return agent_tools.Tool(key, label, "READ" if skill else "MEDIUM",
                            ("manage_channels",), (), enabled, skill)


def actor(admin=True, roles=(1,), owner=False):
    guild = NS(id=100, owner_id=5 if owner else 99)
    return NS(id=5, guild=guild, guild_permissions=NS(administrator=admin),
              roles=[NS(id=r) for r in roles])


def config(**safety):
    return {"actions": {"rename_channel": {"enabled": True},
                        "summon_member": {"enabled": True},
                        "timeout_member": {"enabled": True}},
            "safety": {"enabled": True, "prompt_injection_protection": True,
                       "mass_action_protection": True, **safety}}


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "rename_channel": tool("rename_channel", "تغيير اسم قناة"),
            "fetch_channels": tool("fetch_channels", "قراءة القنوات", skill="server"),
            "summon_member": tool("summon_member", "استدعاء عضو"),
            "timeout_member": tool("timeout_member", "تايم أوت", enabled=False),
        }

    def test_catalog_and_local_routes_are_visible_but_not_executable(self):
        facts = agent_capabilities.snapshot(self.catalog, config(), actor())
        self.assertEqual(facts["tools"]["bulk_channel_style"]["status"], "enabled")
        self.assertEqual(facts["tools"]["category_style_preview"]["kind"], "read")
        self.assertIn("summon_member", facts["tools"])
        writes, reads = agent_tools.offers(self.catalog, config(), actor())
        self.assertIn("rename_channel", writes)
        self.assertNotIn("summon_member", writes)
        self.assertNotIn("bulk_channel_style", writes)
        self.assertNotIn("timeout_member", writes)
        self.assertIn("fetch_channels", reads)

    def test_roles_and_paused_are_not_absence(self):
        cfg = config()
        cfg["actions"]["rename_channel"]["allowed_roles"] = ["9"]
        facts = agent_capabilities.snapshot(self.catalog, cfg, actor())
        self.assertEqual(facts["tools"]["bulk_channel_style"]["status"], "role_restricted")
        self.assertNotIn("rename_channel", agent_tools.offers(self.catalog, cfg, actor())[0])
        facts = agent_capabilities.snapshot(self.catalog, config(p1_paused=True), actor())
        self.assertEqual(facts["tools"]["rename_channel"]["status"], "safety_paused")
        self.assertEqual(facts["tools"]["fetch_channels"]["status"], "enabled")
        self.assertIn("موجودة", agent_capabilities.answer(facts, "bulk_channel_style"))

    def test_non_admin_and_owner(self):
        facts = agent_capabilities.snapshot(self.catalog, config(), actor(admin=False))
        self.assertEqual(facts["tools"]["bulk_channel_style"]["status"], "admin_required")
        self.assertNotIn("rename_channel", agent_tools.offers(self.catalog, config(), actor(admin=False))[0])
        facts = agent_capabilities.snapshot(self.catalog, config(), actor(admin=False, owner=True))
        self.assertEqual(facts["tools"]["rename_channel"]["status"], "enabled")

    def test_future_registry_entry_is_visible_without_becoming_executable(self):
        facts = agent_capabilities.snapshot(self.catalog, config(), actor(),
                                             registered_actions={"new_action": {"name": "ميزة جديدة"}})
        self.assertEqual(facts["tools"]["new_action"]["status"], "unlinked")
        self.assertIn("مسجّلة", agent_capabilities.answer(facts, "new_action"))
        self.assertNotIn("new_action", agent_tools.offers(self.catalog, config(), actor())[0])

    def test_disabled_and_unknown_are_distinct(self):
        facts = agent_capabilities.snapshot(self.catalog, config(), actor())
        self.assertIn("معطلة", agent_capabilities.answer(facts, "timeout_member"))
        self.assertIn("تعذّر التحقق", agent_capabilities.answer(agent_capabilities.unavailable(), "all"))
        self.assertNotIn("غير موجودة", agent_capabilities.answer(facts, "timeout_member"))

    def test_specific_and_general_capability_questions(self):
        for prompt in ("وش تقدر تسوي", "طيب وش تقدر تسوي بشكل عام", "what can you do", "اعرض ادواتك"):
            # The optional word 'طيب' is a conversational preface, not a write.
            with self.subTest(prompt=prompt):
                self.assertEqual(agent_capabilities.query(prompt), "all")
        self.assertEqual(agent_capabilities.query("هل تقدر تغير كل أسماء الكاتورجي؟"), "bulk_channel_style")
        self.assertEqual(agent_capabilities.query("تقدر تعطي تايم أوت للناس؟"), "timeout_member")
        self.assertIsNone(agent_capabilities.query("غير كل الأقسام لهذا الخط 𝑬𝑵𝑻𝑹𝒀"))
        self.assertIsNone(agent_capabilities.query("تقدر تعطي تايم اوت <@123456789012345678>"))

    def test_projection_drops_unknown_fields_and_invalid_state(self):
        facts = {"state": "known", "tools": {
            "rename_channel": {"kind": "write", "name": "تغيير", "status": "enabled", "id": 123},
            "invalid": {"kind": ["read"], "status": {"bad": True}},
            "bad key": {"kind": "write", "status": "enabled"}}}
        visible = agent_capabilities.visible_snapshot(facts)
        self.assertEqual(set(visible["tools"]), {"rename_channel"})
        self.assertNotIn("id", visible["tools"]["rename_channel"])


class LocalRoutingTests(unittest.TestCase):
    def test_explicit_dialect_and_question(self):
        self.assertTrue(agent_brain.explicit_admin_intent("غير كل اسماء الكاتورجي لهذا الخط"))
        self.assertTrue(agent_brain.explicit_admin_intent("بدي تغير كل الأقسام بهذا الخط"))
        self.assertFalse(agent_brain.explicit_admin_intent("هل تقدر تغير كل الأقسام؟"))
        self.assertFalse(agent_brain.explicit_admin_intent("لا تغير اسم القسم"))
        self.assertFalse(agent_brain.explicit_admin_intent("غير خط الكلام"))
        self.assertFalse(agent_brain.ordinary_chat("كيف حالك وبعدين عط العضو رتبة"))
        self.assertTrue(agent_brain.ordinary_chat("كيف حالك"))

    def test_bulk_style_preserves_approved_scope(self):
        for prompt in ("غير كل اسماء الكاتورجي لهذا الخط 𝑬𝑵𝑻𝑹𝒀",
                       "بدي تغير كل الاقسام بهالخط 𝐄𝐍𝐓𝐑𝐘",
                       "ابي عدل كل القنوات بالخط الجديد 𝐄𝐍𝐓𝐑𝐘"):
            scope, style = bulk_rename.parse(prompt)
            self.assertIn(scope, {"categories", "channels"})
            self.assertIsNotNone(style)
        self.assertIsNone(bulk_rename.parse("هل تقدر تغير كل الاقسام لهذا الخط؟"))
        self.assertIsNone(bulk_rename.parse("غير كلهم بهذا الخط 𝐀"))

    def test_contextual_followup_is_not_standalone_action(self):
        text = "بدي تغير شكلهم كلهم لهذا الخط 𝑬𝑵𝑻𝑹𝒀"
        self.assertIsNone(bulk_rename.parse(text))
        scope, style = bulk_rename.followup(text)
        self.assertEqual(scope, "categories")
        self.assertIsNotNone(style)
        self.assertEqual(bulk_rename.followup("قصدي عدل عالقائمه بنفس الاسماء بس بالخط الجديد"),
                         ("categories", None))
        self.assertIsNone(bulk_rename.followup("لا تغير شكلهم كلهم بهذا الخط 𝐀"))
        self.assertIsNone(bulk_rename.followup("غير شكلهم ثم احذف القنوات"))

    def test_reference_scope_expiry_and_one_shot(self):
        now = [10]
        refs = category_preview.CategoryReferences(ttl=10, limit=2, clock=lambda: now[0])
        refs.remember(1, 2, 3)
        self.assertFalse(refs.consume(1, 2, 4))
        self.assertFalse(refs.consume(1, 9, 3))
        self.assertFalse(refs.consume(9, 2, 3))
        self.assertTrue(refs.consume(1, 2, 3))
        self.assertFalse(refs.consume(1, 2, 3))
        refs.remember(1, 2, 3)
        now[0] = 20
        self.assertFalse(refs.consume(1, 2, 3))
        refs.remember(1, 2, 1)
        refs.remember(1, 2, 2)
        refs.remember(1, 2, 3)
        self.assertFalse(refs.consume(1, 2, 1))

    def test_route_rejects_unoffered_tools_and_model_arguments(self):
        self.assertEqual(agent_brain.parse_decision('{"route":"ACTION","tool":"rename_channel"}', {}),
                         agent_brain.INVALID)
        self.assertEqual(agent_brain.parse_decision('{"route":"ACTION","tool":"rename_channel","arguments":{}}',
                                                    {"rename_channel": {}}), agent_brain.INVALID)

    def test_router_context_is_bounded(self):
        generate = AsyncMock(return_value='{"route":"CHAT"}')
        m = NS(guild=NS(id=1), author=actor(), channel=NS(id=2))
        history = [{"role": "user", "content": str(i) + "x" * 800} for i in range(15)]
        asyncio.run(agent_brain.decide(generate, None, m, "وش رأيك في هالفكرة؟",
                                       pending=None, history=history, tools={}))
        payload = json.loads(generate.call_args.args[4])
        self.assertEqual(len(payload["recent"]), 8)
        self.assertTrue(all(len(item[1]) <= 600 for item in payload["recent"]))
        self.assertTrue(payload["recent"][0][1].startswith("7"))


if __name__ == "__main__":
    unittest.main()
