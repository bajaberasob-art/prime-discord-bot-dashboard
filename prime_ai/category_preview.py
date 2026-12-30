"""Read-only category name previews. Never rename Discord objects."""
import re
import unicodedata
from collections import OrderedDict
from time import monotonic

PENDING = "p1:category-preview"
_CATEGORY = r"(?:ال)?(?:كات[ي]?قوري|كات[ي]?جوري|كات[ي]?غوري|كات[ي]?جور|كات[ي]?قور)(?:ات|يات)?|الكاتورجي|الاقسام|categories"
_CATEGORY_RE = re.compile(_CATEGORY, re.I)

def request(text):
    value = " ".join(str(text).translate(str.maketrans("أإآى", "اااي")).split())
    if not _CATEGORY_RE.search(value):
        return None
    if "خط" in value and re.search(r"(?:اكتب|اعط|عط|ارسل|اعرض)", value):
        return "style"
    if re.match(r"^(?:اعطيني|اعطني|عطني|جيب|اكتب|اعرض|ارسل|ورني|list)\s", value, re.I) and not re.search(r"(?:غير|عدل|احذف|طبق|انشئ|سوي)", value):
        return "list"
    return None

# Unicode letterlike symbols which belong to the mathematical alphabets but
# predate the mathematical block. Small caps have no compatibility mapping.
_LEGACY = {
    "ℬ": ("SCRIPT", "B"), "ℰ": ("SCRIPT", "E"), "ℱ": ("SCRIPT", "F"),
    "ℋ": ("SCRIPT", "H"), "ℐ": ("SCRIPT", "I"), "ℒ": ("SCRIPT", "L"),
    "ℳ": ("SCRIPT", "M"), "ℛ": ("SCRIPT", "R"), "ℯ": ("SCRIPT", "e"),
    "ℊ": ("SCRIPT", "g"), "ℴ": ("SCRIPT", "o"), "ℎ": ("ITALIC", "h"),
    "ℭ": ("FRAKTUR", "C"), "ℌ": ("FRAKTUR", "H"), "ℑ": ("FRAKTUR", "I"),
    "ℜ": ("FRAKTUR", "R"), "ℨ": ("FRAKTUR", "Z"),
    "ℂ": ("DOUBLE-STRUCK", "C"), "ℍ": ("DOUBLE-STRUCK", "H"),
    "ℕ": ("DOUBLE-STRUCK", "N"), "ℙ": ("DOUBLE-STRUCK", "P"),
    "ℚ": ("DOUBLE-STRUCK", "Q"), "ℝ": ("DOUBLE-STRUCK", "R"), "ℤ": ("DOUBLE-STRUCK", "Z"),
}
_SMALL = dict(zip("abcdefghijklmnopqrstuvwyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘꞯʀꜱᴛᴜᴠᴡʏᴢ"))
_SMALL_REVERSE = {v: k for k, v in _SMALL.items()}

def _letter(char):
    if char in _LEGACY:
        return _LEGACY[char]
    if char in _SMALL_REVERSE:
        return "SMALL CAPS", _SMALL_REVERSE[char]
    name = unicodedata.name(char, "")
    match = re.fullmatch(r"MATHEMATICAL (.+) (CAPITAL|SMALL) ([A-Z])", name)
    if match:
        return match[1], match[3] if match[2] == "CAPITAL" else match[3].lower()
    match = re.fullmatch(r"(FULLWIDTH|CIRCLED|NEGATIVE CIRCLED|SQUARED|NEGATIVE SQUARED|PARENTHESIZED) LATIN (CAPITAL|SMALL) LETTER ([A-Z])", name)
    if match:
        return match[1], match[3] if match[2] == "CAPITAL" else match[3].lower()
    # These alphabets only provide a subset of ordinary Latin letters.
    match = re.fullmatch(r"MODIFIER LETTER (CAPITAL|SMALL) ([A-Z])", name)
    if match:
        return "SUPERSCRIPT", match[2] if match[1] == "CAPITAL" else match[2].lower()
    return None

def plain_text(value):
    """Decode decorative Latin and Unicode compatibility letters; never
    transliterate genuine Greek, Cyrillic, Arabic or other writing systems."""
    chars = []
    for char in str(value):
        decoded = _letter(char)
        if decoded:
            chars.append(decoded[1])
        elif unicodedata.category(char).startswith(("L", "N")):
            normalized = unicodedata.normalize("NFKC", char)
            chars.append(normalized if all(c.isalnum() or unicodedata.category(c).startswith("M") for c in normalized) else char)
        else:
            chars.append(char)
    return "".join(chars)

def name_key(value):
    text = plain_text(value).casefold()
    return " ".join("".join(ch if ch.isalnum() or unicodedata.category(ch).startswith("M") else " " for ch in text).split())


def sample_style(text):
    line = str(text).splitlines()[0].strip() if text else ""
    if not line or len(line) > 100:
        return None
    if line.casefold() in {"plain", "normal", "عادي", "طبيعي", "بدون زخرفة", "بدون زخرفه"}:
        return "PLAIN", ""
    if line[0:1] in ('"', '«') and line[-1:] in ('"', '»'):
        line = line[1:-1]
    hits = [(i, decoded[0]) for i, ch in enumerate(line) if (decoded := _letter(ch))]
    if not hits or len({family for _, family in hits}) != 1:
        return None
    first, family = hits[0]
    prefix = line[:first]
    if len(prefix) > 8 or any(ch.isalnum() or ch in "<>@\x60" for ch in prefix):
        prefix = ""
    return family, prefix

def styled(name, style):
    family, prefix = style
    chars = []
    for char in plain_text(name):
        if char.isascii() and char.isalpha():
            case = "CAPITAL" if char.isupper() else "SMALL"
            legacy = next((key for key, value in _LEGACY.items() if value == (family, char)), None)
            if family == "PLAIN":
                pass
            elif family == "SMALL CAPS":
                char = _SMALL.get(char.lower(), char)
            elif legacy:
                char = legacy
            else:
                if family == "SUPERSCRIPT":
                    pattern = f"MODIFIER LETTER {case} {char.upper()}"
                elif family in {"NEGATIVE CIRCLED", "SQUARED", "NEGATIVE SQUARED"}:
                    pattern = f"{family} LATIN CAPITAL LETTER {char.upper()}"
                elif family == "PARENTHESIZED":
                    pattern = f"{family} LATIN SMALL LETTER {char.upper()}"
                elif family in {"FULLWIDTH", "CIRCLED"}:
                    pattern = f"{family} LATIN {case} LETTER {char.upper()}"
                else:
                    pattern = f"MATHEMATICAL {family} {case} {char.upper()}"
                try:
                    char = unicodedata.lookup(pattern)
                except KeyError:
                    pass
        chars.append(char)
    return prefix + "".join(chars)

class CategoryReferences:
    """One-shot, bounded, non-authorizing reference to a delivered list.

    Keep it separate from the stored pending-action row so a read cannot
    replace a concurrent draft. A restart simply requires a fresh list.
    """
    def __init__(self, *, ttl=180, limit=1024, clock=monotonic):
        self._ttl = ttl
        self._limit = limit
        self._clock = clock
        self._items = OrderedDict()

    def remember(self, guild_id, channel_id, actor_id):
        key = (guild_id, channel_id, actor_id)
        self._items.pop(key, None)
        self._items[key] = self._clock() + self._ttl
        while len(self._items) > self._limit:
            self._items.popitem(last=False)

    def consume(self, guild_id, channel_id, actor_id):
        expires = self._items.pop((guild_id, channel_id, actor_id), None)
        return expires is not None and expires > self._clock()
