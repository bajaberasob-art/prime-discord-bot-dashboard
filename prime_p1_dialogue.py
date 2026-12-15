"""Small, bounded conversational replies, independent of tools or a model."""
import re
from decimal import Decimal, localcontext

from prime_p1_local import normalize, _NUMBERS

_NUM = {**_NUMBERS, "واحدة": 1, "اثنان": 2, "اثنتين": 2, "ثلاثة": 3,
        "اربعة": 4, "خمسة": 5, "ستة": 6, "سبعة": 7, "ثمانية": 8, "تسعة": 9,
        "عشرة": 10, "عشره": 10}
_OP = {"زائد": "+", "زايد": "+", "ناقص": "-", "ضرب": "*",
       "في": "*", "قسمة": "/", "قسمه": "/", "علي": "/", "×": "*", "÷": "/", "−": "-"}
_OPERAND = r"(?:[0-9]{1,12}(?:[.٫][0-9]{1,6})?|" + "|".join(_NUM) + ")"
_EXPRESSION = re.compile(
    r"(?:(?:كم(?: يساوي| ناتج)?|احسب(?: لي)?|وش ناتج|ايش ناتج) )?"
    rf"({_OPERAND})\s*([+*/×÷−-]|{'|'.join(_OP)})\s*({_OPERAND})"
    r"(?:\s*(?:=|يساوي|تساوي|بكم|كم)(?:\s*كم)?)?"
)
_INTRO = re.compile(r"(?:(?:اقلك|اقولك|بقولك|ممكن اسالك) )?(?:عندي )?سؤال(?: مهم)?(?: جدا)?")
_GENTLE = "تفضّل، وش سؤالك؟"


def conversation_reply(prompt):
    if not isinstance(prompt, str) or len(prompt) > 300:
        return None
    text = normalize(prompt)
    if prompt.lstrip().startswith((".", "٫")):
        return None
    if text in {"امزح معك", "امزح", "قاعد امزح", "كنت امزح"}:
        return "أخذتها بجدية شوي 😄"
    if text in {"السلام عليكم", "السلام عليكم ورحمة الله", "السلام عليكم ورحمة الله وبركاته"}:
        return "وعليكم السلام ورحمة الله وبركاته، حيّاك!"
    if _INTRO.fullmatch(text):
        return _GENTLE
    if re.fullmatch(r"(?:ما تحس انك |انت )?(?:قليل الادب|قليل ادب|وقح|اسلوبك سيئ)", text):
        return "حقك عليّ إذا ضايقك ردي. خلّني أحاول مرة ثانية."
    intro = _INTRO.match(text)
    if intro:
        text = text[intro.end():].lstrip(" ،:؟?!")
    text = re.sub(r"[؟?]\s*ما تحس انك قليل الادب$", "", text)
    match = _EXPRESSION.fullmatch(text)
    if not match:
        return None
    left, op, right = match.groups()
    a, b = (Decimal(str(_NUM.get(v, v)).replace("٫", ".")) for v in (left, right))
    op = _OP.get(op, op)
    if op == "/" and not b:
        return "القسمة على صفر غير معرّفة."
    with localcontext() as ctx:
        ctx.prec = 40
        if op == "+":
            result = a + b
        elif op == "-":
            result = a - b
        elif op == "*":
            result = a * b
        else:
            result = a / b
        shown = round(result, 12)
        sign = "=" if shown == result else "≈"
        return f"\u2066{a} {op} {b} {sign} {shown.normalize():f}\u2069"


# Apply to generated chat only. Verified receipts come from the action engine.
_UNSAFE = re.compile(
    r"(?:غبي|احمق|يا حمار|يا كلب|انقلع|اسكت|طفشت|ازعجت|غثيت|تزعج|تطفش|"
    r"قليل (?:ال)?ادب|كم مره قلت|كم مرة قلت|تكرر نفس|(?:ثاني|ثالث|رابع|خامس) مر[هة]|"
    r"المر[هة] (?:الثاني|الثالث|الرابع|الخامس)|سبق (?:وقلت|ان قلت)|قلت لك قبل|"
    r"(?:تم|تمت) (?:العملية|العمليه|بنجاح|ما طلبت)|"
    r"(?:تم|تمت|جري|لقد|نجح|قمت ب|سويت|نفذت)\s*(?:ال|ب|بـ)?"
    r"(?:تنفيذ|حظر|كتم|فك|حذف|طرد|اسكات|تحذير|منح|سحب|اعطاء|تعديل|تغيير|قفل|فتح|مسح|تنظيف|بن|باند|تايم|ارسال|تطبيق|تحديث)|"
    r"(?:حظرت|كتمت|فكيت|حذفت|طردت|قفلت|فتحت|منحت|مسحت|نظفت|بندت|اعطيت|عاقبت)|"
    r"\b(?:idiot|stupid|shut up|banned|muted|kicked|deleted)\b)"
)


def checked_chat(text):
    if not isinstance(text, str) or not text.strip():
        return None
    clean = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f*_~" + chr(96) + "]", "", normalize(text))
    if _UNSAFE.search(clean):
        return "خلّني أتأكد إني فهمتك. ممكن توضّح قصدك؟"
    return text.strip()[:900]
