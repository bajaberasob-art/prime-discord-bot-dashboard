import unittest
from prime_ai import voice_drafts, category_preview

A = "1581429698984939692"
B = "1581429698984939693"


class VoiceDraftTests(unittest.TestCase):
    def test_full_visible_request(self):
        draft, question = voice_drafts.turn(
            f"قم بإنشاء فويس جديد وسميه عهد الأصدقاء\n"
            f"الاعضاء تراه لكن لايمكنها الاتصال به\n"
            f"ضيف رتبة <@&{A}> <@&{B}>\nالتي يمكنها الاتصال به"
        )
        self.assertIsNone(question)
        self.assertEqual(draft, {"name": "عهد الأصدقاء", "category": None, "access": "visible", "roles": [A, B]})

    def test_followup_new_section_and_hidden(self):
        draft, question = voice_drafts.turn("روم صوتي اسمه عهد الأصدقاء")
        self.assertTrue(question)
        draft, question = voice_drafts.turn("قسم جديد انشاء لها", voice_drafts.pack(draft))
        self.assertEqual(draft["category"], "عهد الأصدقاء")
        draft, question = voice_drafts.turn(
            f"كل الاعضاء ما يمكنهم يشوفونه ولا يتصلون به الا رتبت &{A} يمكنها الاتصال", voice_drafts.pack(draft)
        )
        self.assertIsNone(question)
        self.assertEqual(draft["access"], "hidden")
        self.assertEqual(draft["roles"], [A])

    def test_visible_followup_missing_roles_and_cancel(self):
        draft, _ = voice_drafts.turn("روم صوتي اسمه الأصدقاء")
        draft, question = voice_drafts.turn("كل الاعضاء تراه بس لايمكنهم الاتصال به", voice_drafts.pack(draft))
        self.assertTrue(question)
        draft, question = voice_drafts.turn(f"<@&{A}> و <@&{B}>", voice_drafts.pack(draft))
        self.assertIsNone(question)
        self.assertEqual(draft["roles"], [A, B])
        self.assertIsNone(voice_drafts.turn("إلغاء", voice_drafts.pack(draft))[0])

    def test_no_cross_actor_or_unrelated_action(self):
        self.assertIsNone(voice_drafts.turn(f"كل الاعضاء تراه بس لايمكنهم الاتصال به باستثناء رتبت <@&{A}>"))
        self.assertIsNone(voice_drafts.turn("لا تنشئ روم صوتي اسمه الأصدقاء"))
        self.assertIsNone(voice_drafts.turn("هل تقدر تنشئ روم صوتي اسمه الأصدقاء؟"))
        draft, question = voice_drafts.turn(f"روم صوتي اسمه الأصدقاء الاعضاء تراه لكن لايمكنها الاتصال به ضيف رتبة <@&{A}> واحذف قناة")
        self.assertTrue(question)
        self.assertEqual(draft["roles"], [])


class CategoryPreviewTests(unittest.TestCase):
    def test_category_questions(self):
        self.assertEqual(category_preview.request("اعطيني كل اسماء الكاتيقوريات الموجودة بالسيرفر"), "list")
        self.assertEqual(category_preview.request("سأقوم بإعطائك خط معين واكتب لي كل الكاتيقوريات بذاك الخط"), "style")
        self.assertIsNone(category_preview.request("احذف كل الكاتيقوريات"))

    def test_font_sample_preview(self):
        style = category_preview.sample_style("◇ 𝑬𝑵𝑻𝑹𝒀\nلا تقم بتطبيقها على السيرفر")
        self.assertEqual(category_preview.styled("ENTRY", style), "◇ 𝑬𝑵𝑻𝑹𝒀")
        self.assertIsNone(category_preview.sample_style("احذف الأقسام"))
