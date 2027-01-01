"""Bounded, deterministic recall for already-authorized conversation rows.

No embedding API, extra model request or separate undeletable memory store.
"""
from __future__ import annotations

import re
import unicodedata

_STOP = set(("كيف ليش وش ايش ماذا هذي هذا ذاك ذلك كانت كان يكون انا انت انتي هو هي نحن هم من في عن على الى إلى مع او أو و ثم عند عندي عندك عنده لي لك عليه عليها بعد قبل مرة الحين طيب تمام كمل تذكر تتذكر قولي قول قل "
             "the a an is are of to for in on it that this these you your me my we our what how when why please remember about and or was were do did can could would").split())


def terms(value):
    text = unicodedata.normalize("NFKC", str(value or "")[:4000]).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c) and c != "ـ")
    text = text.translate(str.maketrans("أإآٱىة", "اااايه"))
    out = set()
    for word in re.findall(r"[a-z0-9\u0621-\u064a]{3,}", text):
        if word in _STOP:
            continue
        if len(word) > 5 and word.startswith(("وال", "بال", "فال")):
            word = word[3:]
        elif len(word) > 4 and word.startswith("ال"):
            word = word[2:]
        if word not in _STOP and len(word) >= 3:
            out.add(word)
    return out


def relevance(query, value):
    query = query if isinstance(query, set) else terms(query)
    return len(query & terms(value))


def select_turns(newest_first, count, query="", *, recent_turns=None):
    """Retain the latest turns and prioritize relevant older user messages.

    Return the original newest-first ordering, never fabricate or summarize facts.
    """
    rows = list(newest_first)
    count = min(max(int(count), 0), 20)
    if not count:
        return []
    keys = terms(query)
    if len(rows) <= count or not keys:
        return rows[:count]
    recent = max(1, min(count, int(recent_turns) if recent_turns is not None else max(1, (count * 2) // 3)))
    remaining = count - recent
    scored = []
    for index, row in enumerate(rows[recent:], start=recent):
        score = relevance(keys, row["user_content"]) * 2 + relevance(keys, row["assistant_content"])
        scored.append((score, index))
    chosen = [idx for _, idx in sorted(scored, key=lambda pair: (-pair[0], pair[1]))[:remaining]]
    return [rows[idx] for idx in sorted([*range(recent), *chosen])]


def select_excerpts(older, query, *, limit=6):
    """Retain relevant older excerpts first, in original conversational order."""
    keys = terms(query)
    indexed = list(enumerate(older))
    if keys:
        indexed.sort(key=lambda pair: (-relevance(keys, pair[1].get("content")) *
                                       (2 if pair[1].get("role") == "user" else 1), -pair[0]))
    else:
        indexed.reverse()
    return [row for _, row in sorted(indexed[:limit], key=lambda pair: pair[0])]
