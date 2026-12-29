import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from command_response_service import (
    CommandOutcome, render_command_template, response_presentation, set_command_outcome,
)


class CommandResponseServiceTests(unittest.TestCase):
    def test_success_template_cannot_hide_error(self):
        plan = response_presentation(
            {"response_template": "تم بنجاح", "response_style": "compact"},
            "تعذر التنفيذ", "صلاحية البوت غير كافية", failed=True,
        )
        self.assertEqual(plan["description"], "صلاحية البوت غير كافية")
        self.assertTrue(plan["ephemeral"])
        self.assertTrue(plan["compact"])
        self.assertEqual(plan["content"], "⚠️ صلاحية البوت غير كافية")

    def test_template_only_replaces_literal_variables(self):
        self.assertEqual(
            render_command_template("{member} {missing} {member.__class__}", {"member": "@Hana"}, ""),
            "@Hana {missing} {member.__class__}",
        )

    def test_compact_response_keeps_fields_and_media(self):
        policy = {"response_style": "compact"}
        self.assertFalse(response_presentation(policy, "title", "text", fields=[("x", "y", True)])["compact"])
        self.assertFalse(response_presentation(policy, "title", "text", has_media=True)["compact"])
        self.assertTrue(response_presentation(policy, "title", "text")["compact"])

    def test_private_mode_never_auto_deletes(self):
        plan = response_presentation({"response_style": "silent", "auto_delete_seconds": 60}, "title", "text")
        self.assertTrue(plan["ephemeral"])
        self.assertEqual(plan["auto_delete_seconds"], 0)

    def test_explicit_outcome_traverses_proxy(self):
        target = SimpleNamespace(set_command_outcome=Mock())
        set_command_outcome(SimpleNamespace(_interaction=target), CommandOutcome.FAILURE)
        target.set_command_outcome.assert_called_once_with(CommandOutcome.FAILURE)


    def test_factory_action_reply_is_compact_without_custom_configuration(self):
        plan = response_presentation({}, "حظر عضو", "تم حظر @Hana.", command_key="sanctions ban", fields=[("السبب", "إزعاج", False)])
        self.assertTrue(plan["compact"])
        self.assertEqual(plan["content"], "تم حظر @Hana.\nالسبب: إزعاج")
        self.assertFalse(response_presentation({}, "معلومات", "عضو", command_key="userinfo")["compact"])
        self.assertFalse(response_presentation({"response_style": "embed"}, "حظر", "تم الحظر", command_key="ban")["compact"])

    def test_action_receipts_are_public_even_with_legacy_silent_policy(self):
        for key in ("timeout", "sanctions ban", "clear"):
            plan = response_presentation({"response_style": "silent"}, "title", "done", command_key=key)
            self.assertFalse(plan["ephemeral"])
            error = response_presentation({}, "error", "failed", failed=True, command_key=key)
            self.assertFalse(error["ephemeral"])

    def test_protected_data_is_not_public(self):
        plan = response_presentation({}, "title", "secret", ephemeral=True, command_key="dossier")
        self.assertTrue(plan["ephemeral"])
        plan = response_presentation({}, "title", "confirmation", ephemeral=True, command_key="delete_channel")
        self.assertTrue(plan["ephemeral"])
