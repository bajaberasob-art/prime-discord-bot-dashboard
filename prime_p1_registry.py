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
    "lock_help": "كيف اقفل الشات", "channels": "قنوات السيرفر", "voice": "القنوات الصوتية",
}
_ACTIONS = frozenset(_MEMBER) | frozenset(_CHANNEL) | _ROLE
_ENTRY = {"arcade": "افتح قائمة الالعاب", "profile": "اعرض بروفايلي",
          "rank": "اعرض بطاقة مستواي", "apply": "افتح مركز الخدمات",
          "shop": "افتح متجر الالعاب", "party": "افتح العاب الروم",
          "practice": "افتح التدريب", "history": "سجل مبارياتي",
          "world": "افتح المواجهات العالمية"}


def catalog():
    """Single reviewed semantic capability registry, independent of user wording."""
    return {"actions": sorted(_ACTIONS), "reads": dict(_READ), "entries": dict(_ENTRY)}


def prompt_catalog():
    return ("Allowed actions: " + ",".join(sorted(_ACTIONS)) + ". "
            "Allowed reads: " + ",".join(_READ) + ". "
            "Allowed entries: " + ",".join(_ENTRY) + ". ")
