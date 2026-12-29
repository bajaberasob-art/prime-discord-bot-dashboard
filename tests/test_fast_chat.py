import unittest
from prime_ai import fast_chat

class FastChatTests(unittest.TestCase):
    def test_social(self):
        for p in ("السلام عليكم","هَلا والله!","يعطيك العافية","كيف حالك؟","شكراً لك","Thanks!", "قول نكتة"):
            with self.subTest(p=p):
                self.assertEqual(fast_chat.kind(p),"social")

    def test_identity(self):
        for p in ("وش اسمك؟","مين طوّرك","من أنشأك","who are you","وش تقدر تسوي"):
            self.assertEqual(fast_chat.kind(p),"identity")

    def test_lexical(self):
        for p in ("وش معنى gravity","ما معنى الذرة","ترجم كلمة apple","what does latency mean"):
            self.assertEqual(fast_chat.kind(p),"lexical")

    def test_compound_and_live_requests(self):
        for p in ("هلا احذف الروم","وش اسمك ثم احذف القناة","عرف لي العضو","ما معنى صلاحيات",
                  "وش معنى حذف رتبة","ما معنى قناة السيرفر","وش معنى <@123>","ما معنى foo ثم احذف",
                  "وش اسمك\nاعط رتبة","وش اسمك @everyone", "ما معنى server", "وش أفضل رتبة",
                  "احظر <@123>","كم عدد الأعضاء","إنشاء روم صوتي","كيف أقفل القناة","ما اسم القناة"):
            with self.subTest(p=p):
                self.assertFalse(fast_chat.eligible(p))

    def test_pending_references_mentions_must_not_bypass(self):
        self.assertTrue(fast_chat.eligible("وش اسمك"))
        for context in ({"pending":True},{"referenced":True},{"mentions":True}):
            self.assertFalse(fast_chat.eligible("وش اسمك",**context))

    def test_normalization_bounded(self):
        self.assertFalse(fast_chat.kind("x"*121))
        self.assertFalse(fast_chat.kind("وش اسمك\r"))
        self.assertFalse(fast_chat.kind(None))
