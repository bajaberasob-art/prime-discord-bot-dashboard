import unittest
from prime_p1_local import parse_local_intent as parse

A = '123456789012345678'
B = '223456789012345678'


class TestP1Local(unittest.TestCase):
    def test_timeout(self):
        for text in (f'عط <@{A}> تايم أوت ١٠ دقايق', f'اعطيني تايم أوت <@{A}> 10m', f'تايم <@!{A}> عشر دقايق'):
            with self.subTest(text=text):
                self.assertEqual(parse(text, addressed=True).arguments, f'{A} 10')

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


if __name__ == '__main__':
    unittest.main()
