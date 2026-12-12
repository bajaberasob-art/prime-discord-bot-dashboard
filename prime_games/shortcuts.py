"""Exact, allowlisted Arabic and English Arcade shortcuts.

A fixed dot prefix is reserved for these game names only; unknown messages
and normal chat are never consumed.
"""
import unicodedata
from prime_games.registry import registry
from prime_games.legacy_library import LEGACY_GAMES
from prime_games.party_data import GAMES

GROUPS={
    "live":{
        "mafia":("مافيا","المافيا","mafia"),
        "roulette_royale":("روليت","روليت_الملوك","roulette","roulette_royale"),
        "musical_chairs":("كراسي","الكراسي","musical_chairs"),
        "uno_visual":("اونو","أونو","uno","uno_visual"),
        "buckshot":("باكشوت","buckshot"),
        "bank_heist":("سرقة","البنك","heist","bank_heist"),
        "blind_vaults":("مزاد","خزائن","vaults","blind_vaults"),
        "connect4_power":("قدرات","كونكت_باور","connect4_power"),
    },
    "room":{
        "xo":("اكس_او","xo"),
        "connect4":("كونكت","توصيل4","connect4"),
        "rps":("حجر","حجر_ورقة_مقص","rps"),
        "quiz":("مبارزة_اسئلة","quiz"),
        "memory":("ذاكرة_ثنائية","memory_duel"),
        "dice":("نرد","dice"),
        "word":("خمن_الكلمة","word"),
        "crystal":("كريستال","crystal"),
        "math":("مبارزة_حساب","math_duel"),
        "sequence":("مبارزة_متتاليات","sequence_duel"),
        "color":("الوان","شفرة_الالوان","color"),
    },
    "party":{
        "geo":("خمن","دول","موقع","خمن_الدولة","geo","geohunt"),
        "flag":("اعلام","علم","flags","flag"),
        "type":("اسرع","سرعة","fast","type"),
        "split":("فكك","فصل","split"),
        "scramble":("رتب","ترتيب","scramble","unscramble"),
        "trivia":("اسئلة","سؤال","ثقافة","trivia"),
        "reverse":("اعكس","عكس","reverse"),
        "math":("حساب","math"),
        "odd":("مختلف","odd"),
        "cipher":("شفرة","cipher"),
        "sequence":("متتالية","اكمل","sequence"),
        "memory":("ذاكرة","memory"),
        "spot":("اختلاف","فرق","spot"),
        "count":("عد","count"),
        "hidden":("رمز","hidden"),
    },
    "utility":{
        "help":("العاب","اختصارات","games","arcade"),
        "stop":("ايقاف_اللعبة","وقف_اللعبة","stopgame"),
    },
}


def normalize_alias(value):
    value=unicodedata.normalize("NFKC",value).casefold()
    value="".join(c for c in value if unicodedata.category(c)!="Mn" and c!="ـ")
    return value.translate(str.maketrans("أإآٱى","ااااي"))


ALIASES={}
for group,games in GROUPS.items():
    for key,names in games.items():
        for alias in names:
            normalized=normalize_alias(alias)
            target=(group,key)
            if normalized in ALIASES and ALIASES[normalized]!=target:
                raise RuntimeError("duplicate_game_shortcut")
            ALIASES[normalized]=target


def resolve_shortcut(content):
    if not isinstance(content,str) or len(content)>100:
        return None
    content=content.strip()
    if not content.startswith("."):
        return None
    alias=content[1:]
    if not alias or any(c.isspace() for c in alias):
        return None
    return ALIASES.get(normalize_alias(alias))


def shortcut_sections():
    labels={"live":"الألعاب الجماعية","room":"غرف المنافسات","party":"ألعاب الروم","utility":"التحكم"}
    return [(labels[group],"\n".join(
        f"`.{names[0]}` · `.{names[-1]}` — "+(
            LEGACY_GAMES[key][0] if group=="live" else registry.get(key).name if group=="room" else GAMES[key] if group=="party" else "قائمة الاختصارات" if key=="help" else "إيقاف فعالية الروم")
        for key,names in games.items())) for group,games in GROUPS.items()]
