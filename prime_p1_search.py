"""Lightweight lexical retrieval for Arabic paraphrases, no embedding model.

Metadata only narrows candidate IDs. The caller checks live Discord access
before using or ranking any source text. Scores are not proof of accuracy.
"""
import re
from prime_p1_local import normalize

_STOP = {"ما", "هو", "هي", "هل", "كيف", "ليش", "لماذا", "وين", "اين", "متى",
         "كم", "وش", "ايش", "عن", "في", "من", "الى", "على", "ابي", "ابغى",
         "ابغي", "اريد", "اعرف", "اعطني", "ممكن", "لي", "لك", "هذا", "هذه",
         "ذلك", "السيرفر", "إيجوس", "ايجوس", "aiges", "a1", "برايم", "p1", "prime", "يا", "لو", "سمحت"}
_SYNONYMS = {"تكت": "تذكرة", "تذاكر": "تذكرة", "دعم": "تذكرة",
             "تقديم": "طلب", "طلبات": "طلب", "التسجيل": "طلب",
             "قوانين": "قواعد", "قانون": "قواعد", "اللوائح": "قواعد",
             "لفل": "مستوى", "ليفيل": "مستوى", "مستويات": "مستوى",
             "بروفايل": "ملف", "بروف": "ملف", "متجر": "متجر", "شوب": "متجر",
             "قيمز": "العاب", "لعبة": "العاب", "قيم": "العاب"}


def terms(text):
    words = re.findall(r"[a-z0-9\u0621-\u064a]+", normalize(str(text)[:4000]))
    result = set()
    for word in words[:160]:
        if word in _STOP or len(word) < 3:
            continue
        if word.startswith("ال") and len(word) >= 5:
            word = word[2:]
        if word in _STOP:
            continue
        result.add(_SYNONYMS.get(word, word))
    return result


def _grams(word):
    return {word[i:i+3] for i in range(len(word)-2)}


def score(query_terms, candidate_terms):
    matched = 0.0
    for word in query_terms:
        if word in candidate_terms:
            matched += 1.0
        elif len(word) >= 5:
            grams = _grams(word)
            best = max((len(grams & _grams(other)) / len(grams | _grams(other))
                        for other in candidate_terms if len(other) >= 5), default=0.0)
            if best >= 0.65:
                matched += 0.75
    return matched / max(1, len(query_terms)), matched


def title_candidates(prompt, sources):
    query = terms(prompt)
    if not query:
        return []
    ranked = []
    for item in sources:
        if not item.get("enabled"):
            continue
        coverage, matched = score(query, terms(item.get("title", "")))
        if coverage >= 0.5 and matched >= 1.0:
            ranked.append((coverage, item))
    ranked.sort(key=lambda pair: (-pair[0], int(pair[1]["source_id"])))
    return [item for _, item in ranked[:6]]


def rank_live(prompt, authorized_sources):
    query = terms(prompt)
    if not query:
        return []
    ranked = []
    for item in authorized_sources:
        coverage, matched = score(query, terms(item.get("content", "")))
        if coverage >= 0.5 and matched >= 1.0:
            ranked.append((coverage, item))
    ranked.sort(key=lambda pair: (-pair[0], int(pair[1]["source_id"])))
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.15:
        return []  # ambiguity is not permission to guess
    return [item for _, item in ranked[:1]]
