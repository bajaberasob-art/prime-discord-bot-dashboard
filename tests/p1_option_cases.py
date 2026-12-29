"""Offline examples for every non-default parameter and every native choice."""
from prime_ai import agent_services, slash_edits, slash_phrases
from tests.test_p1_agent_extended import EXISTING, resolve

UID = "123456789012345678"
USER, CHANNEL, ROLE = f"<@{UID}>", f"<#{UID}>", f"<@&{UID}>"
SOURCE = "<@&123456789012345679>"
DIRECT = {
    "event_create": ("سوي فعالية حضور «مسابقة» «2032-01-02 15:30» المكان «قاعة» الوصف «تجربة» السعة ١٠",
                     "أنشئ فعالية حضور «نقاش» «2032-01-02T12:30:00Z»"),
    "event_reward": ("كافئ حضور الفعالية ١٢ ٣٠٠", "وزع مكافأة الفعالية 12 300"),
    "admin setnick": (f"حدد لقب العضو {USER} «نجم»", f"امسح لقب {USER}"),
}
MORE = {
    "admin event_points": [f"عدل نقاط الفعاليات {USER} -٥"],
    "admin massrole": [f"اسحب رتبة {ROLE} من حاملي رتبة {SOURCE}", f"وزع رتبة {ROLE} للجميع"],
    "admin role_icon": [f"غير ايقونة رتبة {ROLE} بالمرفق"],
    "announce": [f"انشر اعلان للجميع «تنبيه» «موعد الصيانة» في {CHANNEL}"],
    "ask_ai": ["اسال الذكاء «اشرح» بالمرفق"],
    "channels create_voice": [f"انشئ روم صوتي «نقاش» تحت {CHANNEL}"],
    "clear": [f"امسح رسائل ٥ {USER} البوتات"],
    "game party_ai": [f"شغل سرعة الحساب ضد الكمبيوتر عدد ٣ مستوى {level}"
                      for level in ("سهل", "متوسط", "صعب", "مختلط")],
    "game ranked": [f"تحدي تنافسي ضد {USER} لعبة {name}"
                    for name in ("اكس او", "كونكت فور", "حجر ورقة مقص", "ذاكرة", "نرد", "أسئلة", "خمن الكلمة")],
    "game tournament_match": ["انشر مباراة البطولة 5 لعبة نرد"],
    "game xo": [f"اكس او ضد {USER} نمط {name}" for name in ("تكتيكي", "كلاسيك", "كبير", "السيرفر")],
    "game claim_mission": ["استلم مكافاة المهمة win"],
    "help": ["دليل الاوامر «الإدارة»"],
    "imagine": [f"ارسم صورة «بحر» عدد ٢ ابعاد {ratio} بالمرفق" for ratio in ("1:1", "16:9", "9:16", "3:2", "2:3")],
    "memory save": [f"احفظ في ذاكرة السيرفر «تحدي» نوع {kind} اهمية ٤ ايام ٣٠ قناة {CHANNEL} عضو {USER}"
                    for kind in ("حقيقة", "تفضيل", "قرار", "قاعدة", "سياق")] + [f"احفظ في ذاكرة السيرفر «نص» رتبة {ROLE}"],
    "rank": [f"بطاقة مستوى {USER}"],
    "report_member": [f"بلغ عن عضو {USER} «مخالفة» دليل https://discord.com/channels/{UID}/{UID}/{UID}"],
    "scrim_open": ["افتح سكريم «لقاء» «كرة» الفريق ٤ المقاعد ٣٢"],
    "services application_form_create": [f"انشئ نموذج تقديم «إدارة» «وصف» {CHANNEL} رتبة {ROLE} انتظار ٤٨"],
    "services applications_export": [f"صدر التقديمات {status}" for status in
                                     ("الكل", "المعلقة", "المراجعة", "المقبولة", "المرفوضة")],
    "services service_rate": ["قيم الخدمة 5 5 تعليق «ممتاز»"],
    "subscription grant": [f"امنح اشتراك {USER} 5 خطة VIP"],
    "subscription settings": ["عدل اعدادات الاشتراك الخبرة تفعيل الاشعارات تعطيل الجديد ١٠ التجديد ٢٠"],
    "subscription template": [f"عدل قالب الاشتراك {event} «نص»" for event in
                              ("الجديد", "التجديد", "قرب_الانتهاء", "الانتهاء")],
    "tools steal_emoji": [f"انسخ ايموجي <:test:{UID}> باسم icon"],
    "top": ["توب الصوتي"],
    "tournament_open": ["افتح بطولة «الربيع» السعة ٤٨"],
}


def direct_values(path, examples):
    phrases = list(DIRECT.get(path, examples)) + MORE.get(path, [])
    if path in slash_phrases.WITH_REASON:
        phrases.append(examples[0] + " بسبب «سبب»")
    for phrase in phrases:
        if phrase.endswith(" بالمرفق"):
            result = slash_edits.attached(phrase, agent_services.norm, agent_services.PHRASES)
            assert result and result[0] == path, (path, phrase)
            values = dict(result[1])
            values[slash_edits.ATTACHMENTS[path]] = object()  # supplied by the attachment handler
        else:
            request = agent_services.parse(phrase)
            assert request and agent_services.SLASH.get(request.kind) == path, (path, phrase, request)
            values = dict(request.args)
            if path == "services service_coupon":
                values["coupon"] = "private-input"  # supplied by the modal
        yield values


# Service adapters have distinct names/argument order. These checks describe
# the input boundary only. Confirmation belongs to the review, never chat text.
POSITIONAL = {
    "admin dossier": ("member",), "admin role_members": ("role",), "event_cancel": ("event_id",),
    "services application_form_toggle": ("form_id", "enabled"),
    "services application_view": ("application_id",), "tools userinfo": ("member",),
    "tournament bracket": ("tournament_id",), "warnings": ("member",),
}
EXTRA_SERVICE = {
    "channels create_channel": f"سوي قناة باسم «الدعم» تحت قسم {CHANNEL}",
    "channels summon": "منشن الجميع",
    "ban": f"احظر {USER} مع حذف رسائله آخر ٣ أيام بسبب «مخالفة»",
    "timeout": f"عط {USER} تايم اوت عشر دقايق بسبب «مخالفة»",
    "kick": f"اطرد {USER} بسبب «مخالفة»",
    "unban": f"فك الحظر عن {UID} بسبب «مراجعة»",
    "profile": f"بطاقة بروفايل {USER}", "wallet": f"محفظة {USER}",
}


def service_values(path, examples):
    for phrase in (*examples, *([EXTRA_SERVICE[path]] if path in EXTRA_SERVICE else [])):
        request = resolve(phrase)
        kind = request["tool"] if isinstance(request, dict) else request.kind
        expected = EXISTING[path]
        if phrase == EXTRA_SERVICE.get(path):
            expected = {"profile": "profile_card", "wallet": "member_wallet",
                        "channels summon": "summon_everyone"}.get(path, expected)
        assert kind == expected, (path, phrase, request)
        if not isinstance(request, dict):
            fields = ("member",) if kind in {"profile_card", "member_wallet"} else POSITIONAL.get(path, ())
            yield dict(zip(fields, request.args, strict=True))
            continue
        args = request["arguments"]
        names = {"user_id": "target" if path == "unban" else "member", "role_id": "role",
                 "category_id": "category", "channel_id": "channel"}
        values = {names.get(key, key): value for key, value in args.items() if key != "mode"}
        if path in {"channels summon", "chat lock", "chat unlock"}:
            values.pop("channel")
        if path == "channels summon":
            values["everyone"] = kind == "summon_everyone"
        if kind in {"delete_channel", "summon_everyone"}:
            import prime_ai_control as control
            assert kind in control.DANGEROUS_CONFIRMATION_TOOLS
            assert control.ACTION_REGISTRY[kind]["confirmation_required"] is True
            assert "confirm" not in args
        if "delete_days" in request:
            values["delete_days"] = request["delete_days"]
        yield values
