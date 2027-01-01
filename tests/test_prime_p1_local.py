import unittest
from prime_p1_local import parse_local_intent as parse

A = '123456789012345678'
B = '223456789012345678'


class TestP1Local(unittest.TestCase):
    def test_timeout(self):
        for text in (f'عط <@{A}> تايم أوت ١٠ دقايق', f'اعطيني تايم أوت <@{A}> 10m', f'تايم <@!{A}> عشر دقايق'):
            with self.subTest(text=text):
                self.assertEqual(parse(text, addressed=True).arguments, f'{A} 10')

    def test_real_discord_dialect_spellings(self):
        for phrase in ("نظف الشات عشرين رساله", "نظف الروم عشرون رسايل", "امسح المحادثه 20 رساله"):
            with self.subTest(phrase=phrase):
                plan = parse(phrase, addressed=True)
                self.assertEqual((plan.command, plan.arguments, plan.confirm), ("clear", "20", True))
        self.assertEqual(parse(f"اعطي <@{A}> تايم اوت 1m", addressed=True).arguments, A + " 1")
        self.assertEqual(parse("سكر الشات", addressed=True).arguments, "true")
        for phrase in ("لا تنظف الشات عشرين رساله", "كيف اعطي تايم", "نظف الشات عشرين رساله ثم احظر عضو"):
            self.assertNotEqual(parse(phrase, addressed=True).status, "ready")

    def test_missing(self):
        self.assertEqual(parse(f'اعطيني تايم أوت <@{A}>', addressed=True).status, 'clarify')
        self.assertEqual(parse('نظف المحادثة', addressed=True).status, 'clarify')
        self.assertEqual(parse('عيش', addressed=True).status, 'clarify')

    def test_reply(self):
        self.assertEqual(parse('عيش', addressed=True, reply_id=A).arguments, A)
        self.assertEqual(parse(f'عيش <@{B}>', addressed=True, reply_id=A).status, 'clarify')

    def test_clear(self):
        plan = parse('نظّف آخر ٢٠ رسالة', addressed=True)
        self.assertEqual((plan.command, plan.arguments, plan.confirm), ('clear', '20', True))
        self.assertEqual(parse('نظف 101 رسالة', addressed=True).status, 'blocked')

    def test_lock(self):
        self.assertEqual(parse('قفل الشات', addressed=True).arguments, 'true')
        self.assertEqual(parse('افتح الشات', addressed=True).arguments, 'false')

    def test_no_activation(self):
        self.assertEqual(parse('قفل الشات', addressed=False).status, 'unmatched')
        self.assertEqual(parse('يا هلا', addressed=True).status, 'unmatched')
        self.assertEqual(parse('كيف افتح تكت', addressed=True).status, 'unmatched')

    def test_no_unsafe_ready(self):
        for text in (f'لا تكتم <@{A}>', 'كيف قفل الشات؟', 'قفل الشات وافتح الشات', f'تايم <@{A}> <@{B}> 10m', 'نظف -20 رسالة', f'تايم <@{A}> 29 يوم', '«قفل الشات»', 'قفل الشات؟'):
            with self.subTest(text=text):
                self.assertNotEqual(parse(text, addressed=True).status, 'ready')


    def test_single_member_sanctions(self):
        for phrase, command, args in (
            (f'حذر <@{A}> بسبب السب', 'warn', A + ' السب'),
            (f'اطرد <@{A}>', 'kick', A),
            (f'باند <@{A}>', 'ban', A + ' 0'),
            (f'اسجن <@{A}>', 'jail', A),
            (f'فك السجن <@{A}>', 'unjail', A),
        ):
            with self.subTest(phrase=phrase):
                result = parse(phrase, addressed=True)
                self.assertEqual((result.status, result.command, result.arguments, result.confirm),
                                 ('ready', command, args, True))

    def test_sanctions_require_one_target_and_warning_reason(self):
        for phrase in (f'حذر <@{A}>', f'اطرد <@{A}> <@{B}>',
                       f'لا تحظر <@{A}>', f'اسجن <@{A}> وافتح الشات',
                       f'فك السجن <@{A}> بسبب اختبار'):
            with self.subTest(phrase=phrase):
                self.assertNotEqual(parse(phrase, addressed=True).status, 'ready')
        self.assertEqual(parse(f'اسجن <@{A}>', addressed=True, reply_id=B).status, 'clarify')


    def test_taught_alias_is_bounded(self):
        from prime_p1_local import parse_taught_intent, validate_local_aliases
        result = parse_taught_intent(f'هجد <@{A}> عشر دقايق', addressed=True, aliases='هجد=timeout')
        self.assertEqual((result.command, result.arguments), ('timeout', A + ' 10'))
        self.assertEqual(parse_taught_intent(f'هجد <@{A}> 10m', addressed=False, aliases='هجد=timeout').status, 'unmatched')
        self.assertNotEqual(parse_taught_intent(f'هجد <@{A}> 10m؟', addressed=True, aliases='هجد=timeout').status, 'ready')
        for raw in ('لا=timeout', 'قفل=ban', 'هجد=unknown', 'هجد=timeout\nهجد=ban', 'هجد=timeout\nهجد شوي=ban'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                validate_local_aliases(raw)

    def test_named_target_requires_unique_exact_match(self):
        from types import SimpleNamespace as NS
        from prime_p1_local import parse_named_intent
        a = NS(id=A, name='أحمد', display_name='أحمد')
        b = NS(id=B, name='خالد', display_name='خالد')
        result = parse_named_intent('عط أحمد تايم أوت ١٠ دقايق', [a, b])
        self.assertEqual((result.command, result.arguments), ('timeout', A + ' 10'))
        self.assertEqual(parse_named_intent('اطرد أحمد', [a, b], reply_id=B).status, 'clarify')
        duplicate = NS(id=B, name='خالد', display_name='أحمد')
        self.assertEqual(parse_named_intent('اطرد أحمد', [a, duplicate]).status, 'clarify')
        self.assertNotEqual(parse_named_intent('لا تطرد أحمد', [a]).status, 'ready')


    def test_all_wake_names_share_the_same_parser(self):
        from prime_p1_local import strip_p1_wake
        for name in ("A1", "a1", "AIGES", "aiges", "إيجوس", "اي ون",
                     "يا إيجوس", "يا A1", "Hey AIGES", "A1:"):
            with self.subTest(name=name):
                called, prompt = strip_p1_wake(name + " نظف آخر ٢٠ رسالة")
                self.assertTrue(called)
                self.assertEqual(parse(prompt, addressed=called).arguments, "20")
        self.assertEqual(strip_p1_wake("إيجوس"), (True, ""))
        for text in ("P10 نظف 20", "primer نظف 20", "برايمات", "قلت برايم نظف 20",
                     "P1 نظف 20", "يا برايم نظف 20", "بي ون", "يا إبراهيم"):
            self.assertEqual(strip_p1_wake(text), (False, text))


if __name__ == '__main__':
    unittest.main()
