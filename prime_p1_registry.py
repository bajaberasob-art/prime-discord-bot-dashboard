"""Reviewed P1 capabilities; all execution remains in native checked routes."""
_MEMBER = {"timeout": "تايم", "untimeout": "عيش", "warn": "حذر",
           "kick": "اطرد", "ban": "احظر", "jail": "اسجن", "unjail": "فك السجن",
           "vmute": "اكتم مايك", "vunmute": "فك كتم المايك", "vkick": "افصل صوتيا",
           "deafen": "امنع السماع", "undeafen": "استعد السماع"}
_CHANNEL = {"lock": "قفل الشات", "unlock": "افتح الشات", "clear": "نظف", "slowmode": "تمهل"}
_ROLE = {"give_role", "take_role"}
_READ = {
    "my_level": "مستواي", "my_roles": "رتبي", "my_tickets": "تذاكري",
    "my_wallet": "رصيدي", "my_application": "حالة طلبي", "games": "الالعاب المتاحة",
    "rules": "القوانين", "events": "الفعاليات", "applications": "التقديم",
    "support": "الدعم", "store": "وين المتجر", "members": "عدد الاعضاء",
    "server": "اسم السيرفر", "permissions": "وش صلاحياتك", "help": "وش تقدر تسوي",
    "timeout_help": "كيف اعطي تايم", "clear_help": "كيف انظف الشات",
    "lock_help": "كيف اقفل الشات", "channels": "قنوات السيرفر", "voice": "القنوات الصوتية", "access_graph": "خريطة صلاحياتي",
}
_ACTIONS = frozenset(_MEMBER) | frozenset(_CHANNEL) | _ROLE
_ENTRY = {"arcade": "افتح قائمة الالعاب", "profile": "اعرض بروفايلي",
          "rank": "اعرض بطاقة مستواي", "apply": "افتح مركز الخدمات",
          "shop": "افتح متجر الالعاب", "party": "افتح العاب الروم",
          "practice": "افتح التدريب", "history": "سجل مبارياتي",
          "world": "افتح المواجهات العالمية"}


def entry_catalog():
    """Derive extra menu capabilities from the existing reviewed native adapters.

    Only entries with an explicit P1 adapter qualify; arbitrary Slash callbacks
    are never made executable by discovering them.
    """
    from prime_p1_services import _ENTRY as native_entries, entry_command
    result = dict(_ENTRY)
    seen = {entry_command(phrase) for phrase in result.values()}
    for phrase, native in native_entries.items():
        key = native.replace(" ", "_").replace("-", "_")
        if native not in seen and key not in result:
            result[key] = phrase
            seen.add(native)
    return result


def catalog():
    """Single reviewed semantic capability registry, independent of user wording."""
    return {"actions": sorted(_ACTIONS), "reads": dict(_READ), "entries": entry_catalog()}


def prompt_catalog():
    return ("Allowed actions: " + ",".join(sorted(_ACTIONS)) + ". "
            "Allowed reads: " + ",".join(_READ) + ". "
            "Allowed entries: " + ",".join(entry_catalog()) + ". ")


def validate_read_aliases(raw):
    from prime_p1_local import normalize, parse_local_intent
    from prime_p1_conversation import safe_text
    if not isinstance(raw, str) or len(raw) > 2000:
        raise ValueError("invalid_p1_read_aliases")
    aliases = {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        if line.count("=") != 1:
            raise ValueError("invalid_p1_read_aliases")
        phrase, name = line.split("=", 1)
        phrase, name = normalize(phrase), name.strip()
        if (not safe_text(phrase, 120) or name not in _READ or phrase in aliases
                or parse_local_intent(phrase, addressed=True).status != "unmatched"):
            raise ValueError("invalid_p1_read_aliases")
        aliases[phrase] = _READ[name]
        if len(aliases) > 30:
            raise ValueError("invalid_p1_read_aliases")
    return aliases


def approved_query(prompt, raw):
    from prime_p1_local import normalize
    try:
        return validate_read_aliases(raw).get(normalize(prompt))
    except ValueError:
        return None
