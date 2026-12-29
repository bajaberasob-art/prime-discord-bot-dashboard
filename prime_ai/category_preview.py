"""Read-only category name previews. Never rename Discord objects."""
import re
import unicodedata

PENDING = "p1:category-preview"
_CATEGORY = r"(?:ال)?(?:كات[ي]?قوري|كات[ي]?جوري|كات[ي]?غوري|كات[ي]?جور|كات[ي]?قور)(?:ات|يات)?|الاقسام|categories"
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

def sample_style(text):
    line = str(text).splitlines()[0].strip() if text else ""
    if not line or len(line) > 100:
        return None
    styles = []
    first = None
    for i, char in enumerate(line):
        match = re.fullmatch(r"MATHEMATICAL (.+) (?:CAPITAL|SMALL) [A-Z]", unicodedata.name(char, ""))
        if match:
            styles.append(match[1])
            if first is None:
                first = i
    if not styles or len(set(styles)) != 1:
        return None
    prefix = line[:first]
    if len(prefix) > 8 or any(ch.isalnum() or ch in "<>@\x60" for ch in prefix):
        prefix = ""
    return styles[0], prefix

def styled(name, style):
    family, prefix = style
    chars = []
    for char in name:
        # Normalize mathematical Latin letters only; Arabic and other scripts stay intact.
        if re.fullmatch(r"MATHEMATICAL .+ (?:CAPITAL|SMALL) [A-Z]", unicodedata.name(char, "")):
            char = unicodedata.normalize("NFKC", char)
        if "a" <= char <= "z" or "A" <= char <= "Z":
            case = "CAPITAL" if char.isupper() else "SMALL"
            try:
                char = unicodedata.lookup(f"MATHEMATICAL {family} {case} {char.upper()}")
            except KeyError:
                pass
        chars.append(char)
    return prefix + "".join(chars)
