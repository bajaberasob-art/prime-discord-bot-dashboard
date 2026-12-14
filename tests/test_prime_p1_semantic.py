"""Regression tests for the untrusted local model interpretation boundary."""
import json
import unittest

from prime_p1_semantic import decode

A = "123456789012345678"
B = "223456789012345678"
R = "323456789012345678"


def proposal(name, value=None):
    return json.dumps({"kind": "action", "name": name, "value": value})


class SemanticTests(unittest.TestCase):
    def test_flexible_phrases_only_propose_confirmed_actions(self):
        for prompt, name, value, command, args in (
            (f"ريحنا من <@{A}> ربع ساعة", "timeout", 15, "timeout", A + " 15"),
            ("شيل اخر عشرين من الكلام", "clear", 20, "clear", "20"),
            ("خل الروم للقراءة بس", "lock", None, "lockdown", "true"),
            ("رجع الكلام للروم", "unlock", None, "lockdown", "false"),
            (f"خله يرجع يتكلم <@{A}>", "untimeout", None, "untimeout", A),
            (f"خل <@{A}> معه <@&{R}>", "give_role", None, "give_role", A + " " + R),
            ("خل كل واحد ينتظر عشر ثواني", "slowmode", 10, "slowmode", "10"),
        ):
            with self.subTest(prompt=prompt):
                plan = decode(proposal(name, value), prompt).plan
                self.assertEqual((plan.status, plan.command, plan.arguments, plan.confirm),
                                 ("ready", command, args, True))

    def test_no_invented_ids_or_multiple_targets(self):
        for prompt, reply in (("ريحنا من فلان", None), (f"ريحنا من <@{A}> <@{B}>", None),
                              (f"ريحنا من <@{A}>", B)):
            with self.subTest(prompt=prompt):
                self.assertNotEqual(decode(proposal("timeout", 15), prompt, reply_id=reply).plan.status, "ready")
        self.assertEqual(decode(proposal("timeout", 15), "ريحه شوي", reply_id=A).plan.status, "clarify")
        plan = decode(proposal("timeout", 15), "ريحه ربع ساعة", reply_id=A).plan
        self.assertEqual(plan.arguments, A + " 15")
        self.assertIsNone(decode(json.dumps({"kind":"action", "name":"timeout", "value":15, "user_id":A}), "ريحه شوي"))

    def test_no_questions_negation_composites_or_channel_guess(self):
        for prompt in (f"كيف اكتم <@{A}>", f"لا تعاقب <@{A}>",
                       f"اكتم <@{A}>؟", f"اكتم <@{A}> ثم اطرده",
                       "قفل <#123456789012345678>", "@everyone", '"قفل الشات"'):
            with self.subTest(prompt=prompt):
                self.assertNotEqual(decode(proposal("lock"), prompt).plan.status, "ready")

    def test_invalid_values_and_no_unknown_tools(self):
        for raw in (proposal("delete_channel"), proposal("exec"), proposal("timeout", True),
                    proposal("timeout", "15"), proposal("clear", -1), proposal("clear", 40321),
                    '{"kind":"action","name":"lock","name":"unlock","value":null}',
                    '{"kind":"action","name":"lock","value":null} trailing'):
            self.assertIsNone(decode(raw, "نفذ الامر"))
        self.assertEqual(decode(proposal("clear", 101), "امسح 101 رسالة").plan.status, "blocked")
        self.assertEqual(decode(proposal("timeout"), f"هجد <@{A}>").plan.status, "clarify")

    def test_information_is_retrieved_not_generated(self):
        result = decode('{"kind":"read","name":"my_level"}', "كيف تقدمي باللفل")
        self.assertEqual(result.query, "مستواي")
        self.assertIsNone(result.plan)
        other = decode('{"kind":"read","name":"my_level"}', f"كم مستوى <@{A}>")
        self.assertEqual(other.plan.status, "clarify")
        chat = decode('{"kind":"chat","text":"هلا والله"}', "هلا")
        self.assertEqual(chat.text, "هلا والله")
        self.assertIsNone(chat.plan)


    def test_model_cannot_invent_or_change_amount(self):
        self.assertEqual(decode(proposal("clear", 50), "شيل عشرين رسالة").plan.status, "clarify")
        self.assertEqual(decode(proposal("clear", 20), "شيل شوي").plan.status, "clarify")
        self.assertEqual(decode(proposal("timeout", 60), f"ريح <@{A}> ربع ساعة").plan.status, "clarify")
        self.assertEqual(decode(proposal("timeout", 10), f"ريح <@{A}> 10 أو 20 دقيقة").plan.status, "clarify")

    def test_bounded_composite_steps(self):
        raw = json.dumps({"kind":"batch", "steps":[{"name":"lock","value":None},{"name":"clear","value":20}]})
        result = decode(raw, "خل الروم للقراءة بس وبعدها شيل عشرين رسالة")
        self.assertEqual([p.command for p in result.batch], ["lockdown", "clear"])
        self.assertTrue(all(p.confirm for p in result.batch))
        self.assertEqual(decode(raw, "خل الروم للقراءة بس وبعدها شيل عشر رسالة").plan.status, "clarify")
        self.assertEqual(decode(raw, "لا تقفل الروم وبعدها شيل عشرين رسالة").plan.status, "clarify")
