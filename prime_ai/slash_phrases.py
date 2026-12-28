"""Typed, local routes. Each row names a specific Cog and a bounded slash invocation."""
import re
from dataclasses import dataclass, replace
from functools import lru_cache

# Identifiers and message contents must not be case-folded with the verb.
@dataclass(frozen=True)
class Spec:
    cog: str
    labels: tuple
    fields: tuple
    mode: str
    service: str

    @property
    def title(self):
        return self.labels[0]

    @property
    def write(self):
        return self.mode in {"write", "admin", "owner"}

    @property
    def public_game(self):
        return self.cog == "Games"

    @property
    def parameters(self):
        return {f.split("=")[0].split(":")[0] for f in self.fields}


# Explicit scope. No lookup of arbitrary callbacks based on model or user input.
ROUTES = {
    "event_create": Spec("CommunityEvents", ("أنشئ فعالية حضور", "سوي فعالية حضور"), ("title", "starts_at"), "owner", "events"),
    "event_reward": Spec("CommunityEvents", ("كافئ حضور الفعالية", "وزع مكافأة الفعالية"), ("event_id", "amount:reward"), "owner", "events"),
    "admin setnick": Spec("AdminAdvancedCog", ("امسح لقب", "استرجع لقب"), ("member",), "admin", ""),
    "rank": Spec("RankCommands", ("بطاقة مستواي", "ورني رانكي"), (), "read", ""),
    "top": Spec("RankCommands", ("متصدري الشات", "توب الكتابة"), ("mode=text",), "read", ""),
    "tools channelinfo": Spec("ToolsChannelsCog", ("تفاصيل القناة", "معلومات الروم"), ("channel",), "read", ""),
    "tools roleinfo": Spec("ToolsChannelsCog", ("تفاصيل الرتبة", "معلومات الرول"), ("role",), "read", ""),
    "tools serverinfo": Spec("ToolsChannelsCog", ("معلومات السيرفر", "تفاصيل السيرفر"), (), "read", ""),
    "admin clearwarns": Spec("AdminAdvancedCog", ("امسح انذارات", "صفر تحذيرات"), ('member',), "write", ""),
    "admin delnote": Spec("AdminAdvancedCog", ("احذف ملاحظة", "امسح الملاحظة"), ('note_id',), "admin", ""),
    "admin delwarn": Spec("AdminAdvancedCog", ("احذف تحذير", "امسح التحذير"), ('warning_id',), "admin", ""),
    "admin event_points": Spec("AdminAdvancedCog", ("نقاط الفعاليات", "رصيد الفعاليات"), ('member',), "read", ""),
    "admin massrole": Spec("AdminAdvancedCog", ("وزع رتبة للبوتات", "اعط البوتات رتبة"), ('role', 'action=add', 'scope=bots'), "owner", ""),
    "admin note": Spec("AdminAdvancedCog", ("اضف ملاحظة", "سجل ملاحظة"), ('member', 'text'), "write", ""),
    "admin notes": Spec("AdminAdvancedCog", ("ملاحظات العضو", "اعرض ملاحظات"), ('member',), "read", ""),
    "admin removeroleall": Spec("AdminAdvancedCog", ("اسحب من الجميع رتبة", "شيل من الكل رتبة"), ('role',), "owner", ""),
    "admin reset_nicks": Spec("AdminAdvancedCog", ("صفر القاب الجميع", "استرجع اسماء الكل"), (), "owner", ""),
    "admin reset_points": Spec("AdminAdvancedCog", ("صفر نقاط الفعاليات", "امسح نقاط الفعاليات للجميع"), (), "owner", ""),
    "admin role_color": Spec("AdminAdvancedCog", ("غير لون رتبة", "لون الرتبة"), ('role', 'hex_code'), "write", ""),
    "admin role_icon": Spec("AdminAdvancedCog", ("غير ايقونة رتبة", "عدل رمز الرتبة"), ('role', 'emoji:icon'), "write", ""),
    "admin roleall": Spec("AdminAdvancedCog", ("اعط الجميع رتبة", "وزع على الكل رتبة"), ('role',), "owner", ""),
    "admin strip_roles": Spec("AdminAdvancedCog", ("اسحب كل رتب", "جرد من الرتب"), ('member',), "admin", ""),
    "admin summon": Spec("AdminAdvancedCog", ("استدع برسالة", "نادي مع سبب"), ('member', 'message'), "write", ""),
    "admin sync_perms": Spec("AdminAdvancedCog", ("زامن صلاحيات القناة", "طابق صلاحيات القسم"), (), "admin", ""),
    "admin temprole": Spec("AdminAdvancedCog", ("اعط رتبة مؤقتة", "امنح رول مؤقت"), ('member', 'role', 'duration'), "admin", ""),
    "announce": Spec("AdminAdvancedCog", ("انشر اعلان", "سوي اعلان"), ('title', 'content'), "write", ""),
    "ask": Spec("Utilities", ("اسال المساعد", "سؤال للمساعد"), ('question',), "provider", ""),
    "ask_ai": Spec("AITools", ("اسال الذكاء", "سؤال للذكاء"), ('question',), "provider", ""),
    "backup_structure": Spec("AITools", ("انسخ هيكل السيرفر", "نسخة احتياطية للهيكل"), (), "read", ""),
    "channels clone_channel": Spec("ToolsChannelsCog", ("انسخ قناة", "كرر الروم"), ('channel',), "write", ""),
    "channels create_voice": Spec("ToolsChannelsCog", ("انشئ روم صوتي", "سوي قناة صوتية"), ('name',), "write", ""),
    "channels delete_voice": Spec("ToolsChannelsCog", ("احذف الروم الصوتي", "امسح قناة صوتية"), ('channel', 'confirm=true'), "admin", ""),
    "channels move_channel": Spec("ToolsChannelsCog", ("رتب القناة", "غير ترتيب الروم"), ('channel', 'position'), "write", ""),
    "channels move_voice": Spec("ToolsChannelsCog", ("غير ترتيب الصوتي", "رتب الروم الصوتي"), ('channel', 'position'), "write", ""),
    "channels steal_sticker": Spec("ToolsChannelsCog", ("انسخ ملصق", "اضف ستيكر"), ('url:sticker', 'name'), "write", ""),
    "channels undo_action": Spec("ToolsChannelsCog", ("تراجع عن اخر عقوبة", "اعكس اخر اجراء للعضو"), ('member',), "admin", ""),
    "chat block_write": Spec("ChatJailCog", ("امنع الكتابة عن", "احجب الكتابة عن"), ('member',), "write", ""),
    "chat clean_bots": Spec("ChatJailCog", ("نظف رسائل البوتات", "امسح رسائل البوتات"), ('limit',), "write", ""),
    "chat clean_commands": Spec("ChatJailCog", ("نظف الاوامر", "امسح رسائل الاوامر"), ('limit',), "write", ""),
    "chat cleanup": Spec("ChatJailCog", ("نظف الشات", "نظف القناة"), ('limit',), "admin", ""),
    "chat clear_user": Spec("ChatJailCog", ("نظف رسائل العضو", "احذف رسائل العضو"), ('member', 'limit'), "write", ""),
    "chat delete_after": Spec("ChatJailCog", ("احذف بعد الرسالة", "امسح ما بعد الرسالة"), ('message:snow',), "admin", ""),
    "chat delete_before": Spec("ChatJailCog", ("احذف قبل الرسالة", "امسح ما قبل الرسالة"), ('message:snow',), "admin", ""),
    "chat emergency": Spec("ChatJailCog", ("فعل طوارئ السيرفر", "شغل وضع الطوارئ"), (), "owner", ""),
    "chat hide": Spec("ChatJailCog", ("اخف القناة", "خفي الروم"), (), "write", ""),
    "chat hide_member": Spec("ChatJailCog", ("اخف القناة عن", "خفي الروم عن"), ('member',), "write", ""),
    "chat hideall": Spec("ChatJailCog", ("اخف كل القنوات", "خفي جميع الرومات"), (), "owner", ""),
    "chat lockall": Spec("ChatJailCog", ("اقفل كل القنوات", "قفل جميع الرومات"), (), "owner", ""),
    "chat nuke": Spec("ChatJailCog", ("احذف واعد انشاء القناة", "طهر القناة باعادة انشائها"), (), "owner", ""),
    "chat open_chat_member": Spec("ChatJailCog", ("افتح الشات للعضو", "اسمح بالشات للعضو"), ('member',), "write", ""),
    "chat remove_chat_member": Spec("ChatJailCog", ("امنع الشات عن العضو", "شيل العضو من الشات"), ('member',), "write", ""),
    "chat show": Spec("ChatJailCog", ("اظهر القناة", "رجع ظهور الروم"), (), "write", ""),
    "chat show_member": Spec("ChatJailCog", ("اظهر القناة للعضو", "بين الروم للعضو"), ('member',), "write", ""),
    "chat showall": Spec("ChatJailCog", ("اظهر كل القنوات", "بين جميع الرومات", "رجع القنوات زي ما كانت", "استعد صلاحيات القنوات"), (), "owner", ""),
    "chat thread_lock": Spec("ChatJailCog", ("اقفل الثريد", "اغلق الموضوع"), (), "write", ""),
    "chat thread_unlock": Spec("ChatJailCog", ("افتح الثريد", "فك قفل الموضوع"), (), "write", ""),
    "chat unblock_write": Spec("ChatJailCog", ("فك منع الكتابة عن", "الغ حجب الكتابة عن"), ('member',), "write", ""),
    "chat unlockall": Spec("ChatJailCog", ("افتح كل القنوات", "فك قفل جميع الرومات"), (), "owner", ""),
    "clear": Spec("Moderation", ("امسح رسائل", "احذف رسائل"), ('amount:limit',), "admin", ""),
    "deafen": Spec("SanctionsVoiceCog", ("امنع سماع الصوت عن", "اكتم السمع عن"), ('member',), "write", ""),
    "game party_ai": Spec("Games", ("شغل اعلام ضد الكمبيوتر", "جولة اعلام مع البوت"), ('game_key=flag',), "write", "games"),
    "game tournament_match": Spec("Games", ("انشر مباراة البطولة", "شغل مباراة البطولة"), ('match_id',), "write", "games"),
    "give_level": Spec("RankCommands", ("اضف مستويات", "ارفع مستوى العضو"), ('member', 'levels'), "admin", ""),
    "give_points": Spec("Economy", ("اعط نقاط", "زود نقاط"), ('member', 'amount'), "admin", "economy"),
    "giveaway": Spec("Economy", ("سوي قيف اوي", "اعمل سحب بالدقائق"), ('minutes', 'prize'), "write", "economy"),
    "imagine": Spec("AITools", ("ولد صورة", "ارسم صورة"), ('prompt',), "provider", ""),
    "jail jail": Spec("ChatJailCog", ("اسجن", "سجن"), ('member',), "admin", ""),
    "jail solo_jail": Spec("ChatJailCog", ("اسجن انفرادي", "سجن فردي"), ('member',), "admin", ""),
    "jail unjail": Spec("ChatJailCog", ("فك سجن", "حرر من السجن"), ('member',), "admin", ""),
    "lockdown": Spec("Moderation", ("وضع قفل الشات", "اضبط قفل المحادثة"), ('lock',), "write", ""),
    "match_record": Spec("Tournaments", ("سجل نتيجة مواجهة", "وثق نتيجة مباراة"), ('winner_team', 'loser_team', 'score', 'match_ref'), "write", "games"),
    "memory delete": Spec("AITools", ("احذف ذكرى", "امسح ذاكرة رقم"), ('memory_id',), "admin", ""),
    "memory edit": Spec("AITools", ("عدل ذكرى", "غير ذاكرة رقم"), ('memory_id', 'content'), "write", ""),
    "memory save": Spec("AITools", ("احفظ في ذاكرة السيرفر", "سجل ذكرى للسيرفر"), ('content', 'scope=SERVER'), "write", ""),
    "mute": Spec("SanctionsVoiceCog", ("ميوت كتابي", "اكتم كتابيا"), ('member',), "write", ""),
    "pay": Spec("Economy", ("حول عملات", "ادفع للعضو"), ('target', 'amount'), "write", "economy"),
    "poll": Spec("Community", ("انشئ تصويت", "سو استطلاع"), ('question', 'opt_a', 'opt_b'), "write", ""),
    "radio": Spec("Utilities", ("شغل الراديو", "ابدا البث الصوتي"), (), "write", ""),
    "report_member": Spec("CommunityReports", ("بلغ عن عضو", "ارفع بلاغ على"), ('member', 'reason'), "write", ""),
    "rob": Spec("Economy", ("محاولة سرقة", "العب سرقة ضد"), ('target',), "write", "economy"),
    "sanctions clearbans": Spec("SanctionsVoiceCog", ("امسح قائمة الحظر", "صفّر الباندات"), (), "owner", ""),
    "sanctions disconnectall": Spec("SanctionsVoiceCog", ("افصل الجميع صوتيا", "طلع الكل من الصوتيات"), (), "owner", ""),
    "sanctions massban": Spec("SanctionsVoiceCog", ("حظر جماعي", "بند المجموعة"), ('members',), "admin", ""),
    "sanctions masskick": Spec("SanctionsVoiceCog", ("طرد جماعي", "اطرد المجموعة"), ('members',), "admin", ""),
    "sanctions massmute": Spec("SanctionsVoiceCog", ("كتم جماعي", "تايم اوت للمجموعة"), ('members', 'duration'), "admin", ""),
    "sanctions moveall": Spec("SanctionsVoiceCog", ("انقل الجميع صوتيا", "انقل كل المتصلين"), ('source', 'destination'), "owner", ""),
    "sanctions softban": Spec("SanctionsVoiceCog", ("حظر وفك فوري", "سوفت بان"), ('member',), "write", ""),
    "sanctions tempban": Spec("SanctionsVoiceCog", ("حظر مؤقت", "باند مؤقت"), ('member', 'duration'), "write", ""),
    "sanctions unbanall": Spec("SanctionsVoiceCog", ("فك حظر الجميع", "الغ الباند عن الكل"), (), "owner", ""),
    "sanctions vban": Spec("SanctionsVoiceCog", ("حظر صوتي", "امنع دخول الصوتيات"), ('member',), "write", ""),
    "sanctions vlock": Spec("SanctionsVoiceCog", ("اقفل الروم الصوتي", "قفل الصوتي الحالي"), (), "write", ""),
    "sanctions vmove": Spec("SanctionsVoiceCog", ("انقل العضو صوتيا", "حول العضو الى صوتي"), ('member', 'channel'), "write", ""),
    "sanctions vunban": Spec("SanctionsVoiceCog", ("فك الحظر الصوتي", "الغ المنع الصوتي"), ('member',), "write", ""),
    "sanctions vunlock": Spec("SanctionsVoiceCog", ("افتح الروم الصوتي", "فك قفل الصوتي الحالي"), (), "write", ""),
    "say": Spec("Utilities", ("قل في الشات", "ارسل هنا"), ('text',), "write", ""),
    "scrim_open": Spec("Gaming", ("افتح سكريم", "انشئ مواجهة ودية"), ('title', 'game_type'), "write", "games"),
    "scrim_split": Spec("Tournaments", ("قسم الروم الصوتي", "قسم لاعبين الروم"), ('target_voice',), "write", "games"),
    "scrim_teams": Spec("Tournaments", ("شكل فرق السكريم", "قسم فرق المواجهة"), ('size',), "read", "games"),
    "services application_form_create": Spec("Applications", ("انشئ نموذج تقديم", "سوي استمارة تقديم"), ('name', 'description', 'review_channel'), "write", "applications"),
    "services application_panel": Spec("Applications", ("انشر لوحة الخدمات", "نزل لوحة التقديمات"), ('channel',), "write", "applications"),
    "services application_reply": Spec("Applications", ("رد على طلبي", "ارسل رد للتقديم"), ('application_id', 'message'), "write", "applications"),
    "services applications_export": Spec("Applications", ("صدر التقديمات", "حمل طلبات التقديم"), ('status',), "read", "applications"),
    "services service_appeal": Spec("Applications", ("اعترض على الطلب", "قدم استئناف للطلب"), ('application_id', 'reason'), "write", "applications"),
    "services service_cancel": Spec("Applications", ("الغ طلبي", "اسحب طلب الخدمة"), ('application_id',), "write", "applications"),
    "services service_coupon": Spec("Applications", ("استخدم كوبون للخدمة", "طبق خصم الخدمة"), ('service_id', 'coupon:private'), "write", "applications"),
    "services service_rate": Spec("Applications", ("قيم الخدمة", "قيم الطلب"), ('application_id', 'stars'), "write", "applications"),
    "set_leaderboard_channel": Spec("Economy", ("حدد قناة المتصدرين", "عين روم الترتيب"), ('channel',), "admin", "economy"),
    "setup_captcha": Spec("Security", ("جهز الكابتشا", "اعد تحقق الاعضاء"), ('verified_role',), "owner", ""),
    "setup_counters": Spec("Community", ("جهز العدادات", "ركب عدادات السيرفر"), (), "owner", ""),
    "setup_roles": Spec("Engagement", ("جهز لوحة الرتب", "ركب رتب الاختيار"), (), "owner", ""),
    "setup_rules": Spec("Engagement", ("جهز لوحة القوانين", "انشر قوانين السيرفر"), (), "owner", ""),
    "setup_tickets": Spec("Engagement", ("جهز لوحة التذاكر", "ركب نظام التذاكر"), (), "owner", "tickets"),
    "setup_voice": Spec("Utilities", ("جهز الصوتيات المؤقتة", "ركب نظام الرومات المؤقتة"), (), "owner", ""),
    "slowmode": Spec("Moderation", ("اضبط التمهل", "فعل السلو مود"), ('seconds',), "write", ""),
    "stop_radio": Spec("Utilities", ("وقف الراديو", "اوقف البث الصوتي"), (), "write", ""),
    "subscription cancel": Spec("SubscriptionCommands", ("الغ الاشتراك", "اوقف اشتراك رقم"), ('subscription_id',), "admin", ""),
    "subscription grant": Spec("SubscriptionCommands", ("امنح اشتراك", "اعط اشتراك بالايام"), ('member', 'duration_days'), "admin", ""),
    "subscription renew": Spec("SubscriptionCommands", ("جدد اشتراك", "مدد الاشتراك"), ('subscription_id', 'duration_days'), "admin", ""),
    "subscription settings": Spec("SubscriptionCommands", ("اعدادات الاشتراك", "اعرض اعدادات الاشتراكات"), (), "read", ""),
    "subscription template": Spec("SubscriptionCommands", ("قالب الاشتراك", "اعرض قالب الاشتراكات"), ('event',), "read", ""),
    "suggest": Spec("Community", ("اقترح فكرة", "ارسل اقتراح"), ('idea',), "write", ""),
    "summarize": Spec("AITools", ("لخص الشات", "لخص المحادثة"), ('limit:summary',), "provider", ""),
    "take_level": Spec("RankCommands", ("اسحب مستويات", "نقص مستوى العضو"), ('member', 'levels'), "admin", ""),
    "take_points": Spec("Economy", ("اسحب نقاط", "خصم نقاط"), ('member', 'amount'), "admin", "economy"),
    "ticket_reply": Spec("Community", ("رد على التذكرة", "ارسل رد للتكت"), ('response',), "write", "tickets"),
    "tools editsnipe": Spec("ToolsChannelsCog", ("اخر تعديل رسالة", "اعرض اخر تعديل"), (), "read", ""),
    "tools firstmsg": Spec("ToolsChannelsCog", ("اول رسالة بالقناة", "ورني اول رسالة"), (), "read", ""),
    "tools mutual": Spec("ToolsChannelsCog", ("السيرفرات المشتركة مع", "سيرفرات مشتركة مع"), ('member',), "read", ""),
    "tools quote": Spec("ToolsChannelsCog", ("اقتبس رسالة", "اقتباس من رابط"), ('url:quote',), "read", ""),
    "tools remind": Spec("ToolsChannelsCog", ("ذكرني بعد", "حط تذكير بعد"), ('delay', 'text'), "write", ""),
    "tools snipe": Spec("ToolsChannelsCog", ("اخر رسالة محذوفة", "ورني اخر محذوف"), (), "read", ""),
    "tools steal_emoji": Spec("ToolsChannelsCog", ("انسخ ايموجي", "اضف رمز تعبيري"), ('emoji',), "write", ""),
    "tournament result": Spec("Tournaments", ("سجل نتيجة البطولة", "اعتمد نتيجة البطولة"), ('tournament_id', 'round_number', 'match_number', 'winner', 'score'), "write", "games"),
    "tournament_open": Spec("Tournaments", ("افتح بطولة", "انشئ بطولة"), ('title',), "write", "games"),
    "transcript": Spec("AITools", ("صدر سجل المحادثة", "حمل سجل الشات"), ("limit:transcript_limit",), "read", ""),
    "undeafen": Spec("SanctionsVoiceCog", ("فك منع السماع", "رجع السمع للعضو"), ('member',), "write", ""),
    "unmute": Spec("SanctionsVoiceCog", ("فك الميوت الكتابي", "الغ الكتم الكتابي"), ('member',), "write", ""),
    "untimeout": Spec("Moderation", ("فك التايم اوت", "الغ التايم اوت"), ('member',), "write", ""),
    "unwarn": Spec("Moderation", ("احذف انذار", "الغ الانذار"), ('warning_id',), "admin", ""),
    "vkick": Spec("SanctionsVoiceCog", ("افصل من الصوتي", "اطرد من الروم الصوتي"), ('member',), "write", ""),
    "vmute": Spec("SanctionsVoiceCog", ("ميوت صوتي", "اكتم المايك"), ('member',), "write", ""),
    "vunmute": Spec("SanctionsVoiceCog", ("فك الميوت الصوتي", "افتح المايك للعضو"), ('member',), "write", ""),
    "warn": Spec("Moderation", ("حذر العضو", "اعط انذار"), ('member', 'reason'), "write", ""),
}

MEMBERS = {"related_member", "member", "target", "winner"}
CHANNELS = {"category", "channel", "source", "destination", "target_voice", "review_channel"}
ROLES = {"source_role", "accepted_role", "role", "verified_role"}
BOUNDS = {
    "event_id": (1, 2147483647), "capacity": (0, 10000), "reward": (1, 1000000),
    "transcript_limit": (1, 200),
    "cooldown_hours": (0, 720), "team_size": (1, 16), "max_slots": (1, 128),
    "max_players": (2, 100), "expires_in_days": (0, 3650), "importance": (1, 5),
    "bots": (1, 7), "images": (1, 2),
    "limit": (1, 100), "summary": (20, 100), "seconds": (0, 21600), "position": (0, 500),
    "size": (2, 100), "minutes": (1, 10080), "stars": (1, 5), "levels": (1, 100),
    "amount": (1, 99999999), "duration_days": (1, 36500), "round_number": (1, 16),
    "match_number": (1, 64), "delta": (-100000, 100000),
    **{name: (1, 2147483647) for name in ("memory_id", "note_id", "warning_id",
                                        "service_id", "application_id", "tournament_id")},
}
FORMATS = {
    "memory_type": r"FACT|PREFERENCE|DECISION|RULE|CONTEXT",
    "game_key": r"xo|connect4|rps|quiz|memory|dice|word",
    "level": r"easy|medium|hard|mixed", "aspect_ratio": r"1:1|16:9|9:16|3:2|2:3",
    "plan_id": r"[A-Za-z0-9_-]{1,64}", "emoji_name": r"[A-Za-z0-9_]{2,32}",
    "evidence_url": r"https://(?:cdn\.discordapp\.com/attachments/[0-9]+/[0-9]+/[^\s<>]+|discord\.com/channels/[0-9]+/[0-9]+/[0-9]+)",
    "subscription_id": r"[A-Za-z0-9_-]{1,64}", "snow": r"[0-9]{15,22}",
    "match_id": r"[1-9][0-9]{0,17}", "hex_code": r"#[a-fA-F0-9]{6}",
    "sticker": r"https://cdn\.discordapp\.com/stickers/[0-9]{15,22}\.png",
    "quote": r"https://discord\.com/channels/[0-9]{15,22}/[0-9]{15,22}/[0-9]{15,22}",
    "icon": r"[^\w\s<>@]{1,8}", "emoji": r"<a?:[a-zA-Z0-9_]+:[0-9]{15,22}>",
    "status": r"all|pending|reviewing|approved|rejected",
    "event": r"created|renewal|expiring|expired",
}
TOKEN = re.compile(r'«[^«»\r\n]+»|"[^"\r\n]+"|[^\s"«»]+')
USER = re.compile(r"<@!?([0-9]{15,22})>")
UNITS = {"ثانية": "s", "ثواني": "s", "ثوان": "s", "دقيقة": "m", "دقايق": "m", "دقائق": "m",
         "ساعة": "h", "ساعات": "h", "يوم": "d", "ايام": "d"}


CHOICE_NAMES = {
    "status": {"الكل": "all", "المعلقة": "pending", "المراجعة": "reviewing",
               "المقبولة": "approved", "المرفوضة": "rejected"},
    "event": {"الجديد": "created", "التجديد": "renewal", "قرب_الانتهاء": "expiring", "الانتهاء": "expired"},
    "game_key": {"اكس_او": "xo", "كونكت": "connect4", "حجر_ورقة_مقص": "rps",
                 "أسئلة": "quiz", "اسئلة": "quiz", "ذاكرة": "memory", "نرد": "dice", "كلمة": "word"},
}


def _value(kind, token):
    token = CHOICE_NAMES.get(kind, {}).get(token, token)
    if kind in BOUNDS:
        low, high = BOUNDS[kind]
        if re.fullmatch(r"-?[0-9٠-٩]{1,10}", token) and low <= int(token) <= high:
            return int(token)
    elif kind in MEMBERS or kind in CHANNELS or kind in ROLES:
        pattern = USER if kind in MEMBERS else r"<#([0-9]{15,22})>" if kind in CHANNELS else r"<@&([0-9]{15,22})>"
        if hit := re.fullmatch(pattern, token):
            return hit[1]
    elif kind in FORMATS:
        if re.fullmatch(FORMATS[kind], token):
            return token
    elif kind == "lock":
        if token in ("فتح", "قفل"):
            return token == "قفل"
    elif kind in ("duration", "delay"):
        if re.fullmatch(r"[1-9][0-9]{0,3}[smhd]", token):
            return token
    elif token.startswith(('«', '"')):
        literal = token[1:-1].strip()
        if kind == "starts_at":
            from datetime import datetime, timedelta, timezone
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|[+-][0-9]{2}:[0-5][0-9])?", literal):
                raise ValueError(kind)
            when = datetime.fromisoformat(literal.replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone(timedelta(hours=3)))
            return when.isoformat()
        if kind == "location" and len(literal) > 200:
            raise ValueError(kind)
        if (literal and len(literal) <= (64 if kind == "match_ref" else 400)
                and not re.search(r"@everyone|@here|<@|[\u202a-\u202e\u2066-\u2069]", literal, re.I)):
            return literal
    raise ValueError(kind)


def arguments(route, tokens, normalize):
    values = []
    tokens = list(tokens)
    for field in route.fields:
        if "=" in field:
            key, fixed = field.split("=")
            values.append((key, True if fixed == "true" else fixed))
            continue
        key, _, kind = field.partition(":")
        kind = kind or key
        if kind == "private":
            continue
        if kind == "members":
            targets = []
            while tokens and USER.fullmatch(tokens[0]):
                targets.append(USER.fullmatch(tokens.pop(0))[1])
            if not 2 <= len(targets) <= 10 or len(set(targets)) != len(targets):
                raise ValueError("members")
            values.append((key, tuple(targets)))
            continue
        if not tokens:
            raise ValueError(key)
        token = tokens.pop(0)
        if kind in {"duration", "delay"} and tokens and normalize(tokens[0]) in UNITS:
            if not re.fullmatch(r"[0-9٠-٩]{1,4}", token):
                raise ValueError(key)
            token = str(int(token)) + UNITS[normalize(tokens.pop(0))]
        values.append((key, _value(kind, token)))
    if tokens:
        raise ValueError("trailing")
    return tuple(values)


# Optional fields are opt-in per reviewed path; never forward arbitrary kwargs.
WITH_REASON = {"chat emergency", "chat nuke", "subscription cancel", "jail jail", "jail solo_jail", "mute", "vmute", "sanctions vban",
               "sanctions softban", "sanctions tempban", "sanctions masskick",
               "sanctions massban", "sanctions massmute"}
EXTRA_FIELDS = {**{path: {"reason"} for path in WITH_REASON},
                "admin setnick": {"new_nick"}, "announce": {"channel"}, "rank": {"member"}, "clear": {"member", "bots_only"}}


# Suffixes are consumed only outside quoted literals. Keys are bound to one path.
OPTIONS = {
    "event_create": {"الوصف": "description", "المكان": "location", "السعة": "capacity"},
    "services application_form_create": {"رتبة": "accepted_role", "انتظار": "cooldown_hours"},
    "services service_rate": {"تعليق": "feedback"},
    "channels create_voice": {"تحت": "category"},
    "game tournament_match": {"لعبة": "game_key"},
    "game party_ai": {"عدد": "count:bots", "مستوى": "level"},
    "imagine": {"عدد": "count:images", "ابعاد": "aspect_ratio"},
    "scrim_open": {"الفريق": "team_size", "المقاعد": "max_slots"},
    "tournament_open": {"السعة": "max_players"},
    "memory save": {"ايام": "expires_in_days", "اهمية": "importance", "نوع": "memory_type",
                    "قناة": "channel", "رتبة": "role", "عضو": "related_member"},
    "report_member": {"دليل": "evidence_url"},
    "subscription grant": {"خطة": "plan_id"},
    "tools steal_emoji": {"باسم": "name:emoji_name"},
}
for _path, _options in OPTIONS.items():
    EXTRA_FIELDS[_path] = {field.split(":")[0] for field in _options.values()}


def named_options(path, route, tokens, normalize):
    fields = {normalize(label): field for label, field in OPTIONS[path].items()}
    extras = {}
    while len(tokens) >= 2 and (field := fields.get(normalize(tokens[-2]))):
        key, _, kind = field.partition(":")
        if key in extras:
            raise ValueError(key)
        value = tokens[-1]
        if key == "level":
            value = {"سهل": "easy", "متوسط": "medium", "صعب": "hard", "مختلط": "mixed"}.get(value, value)
        if key == "memory_type":
            value = {"حقيقة": "FACT", "تفضيل": "PREFERENCE", "قرار": "DECISION",
                     "قاعدة": "RULE", "سياق": "CONTEXT"}.get(value, value)
        extras[key] = _value(kind or key, value)
        tokens = tokens[:-2]
    base = dict(arguments(route, tokens, normalize))
    if path == "event_create" and not 3 <= len(base["title"]) <= 100:
        raise ValueError("title")
    if path == "memory save":
        if "channel" in extras and "role" in extras:
            raise ValueError("scope")
        base["scope"] = "CHANNEL" if "channel" in extras else "ROLE" if "role" in extras else "SERVER"
    return tuple(base.items()) + tuple(sorted(extras.items()))


DEFAULT_LIMITS = {"chat clean_commands": 100, "chat clean_bots": 100, "chat cleanup": 100,
                  "chat clear_user": 50, "summarize": 50, "transcript": 100}


def extended_arguments(path, route, tokens, normalize):
    if path in DEFAULT_LIMITS and len(tokens) == len(route.fields) - 1:
        tokens = [*tokens, str(DEFAULT_LIMITS[path])]
    if path in OPTIONS:
        return named_options(path, route, tokens, normalize)
    if path in WITH_REASON and len(tokens) >= 2 and normalize(tokens[-2]) in {"بسبب", "السبب", "reason"}:
        return arguments(route, tokens[:-2], normalize) + (("reason", _value("reason", tokens[-1])),)
    if path == "announce" and len(tokens) == 4 and normalize(tokens[2]) == "في":
        return arguments(route, tokens[:2], normalize) + (("channel", _value("channel", tokens[3])),)
    if path == "rank" and len(tokens) == 1:
        return (("member", _value("member", tokens[0])),)
    if path == "clear" and len(tokens) == 3 and normalize(tokens[2]) in {"البوتات", "bots"}:
        return arguments(route, tokens[:1], normalize) + (("member", _value("member", tokens[1])), ("bots_only", True))
    if path == "clear" and len(tokens) == 2:
        count = arguments(route, tokens[:1], normalize)
        if normalize(tokens[1]) in {"البوتات", "bots"}:
            return count + (("bots_only", True),)
        return count + (("member", _value("member", tokens[1])),)
    return arguments(route, tokens, normalize)


def aliases(normalize):
    index = {}
    for path, route in ROUTES.items():
        for alias in (*route.labels, path):
            key = normalize(alias)
            if index.setdefault(key, path) != path:
                raise ValueError("ambiguous local slash phrase")
    return index


@lru_cache(maxsize=2)
def party_aliases(normalize):
    from prime_games.party_data import GAMES
    return {normalize(name): key for key, label in GAMES.items() for name in (key, *label.split(" · "))}


def party_arguments(tokens, normalize):
    # Only the registered game names are valid. Parse suffixes separately so
    # a quoted literal or unmatched trailing text cannot change the game.
    names = party_aliases(normalize)
    for end in range(2, len(tokens) - 1):
        if normalize(" ".join(tokens[end:end + 2])) == "ضد الكمبيوتر":
            key = names.get(normalize(" ".join(tokens[1:end])))
            if key:
                route = replace(ROUTES["game party_ai"], fields=("game_key=" + key,))
                return named_options("game party_ai", route, tokens[end + 2:], normalize)
            break
    raise ValueError("game_key")


def parse(prompt, normalize, index, *, explain=False):
    if len(prompt) > 1200 or "\n" in prompt or "\r" in prompt:
        return None
    raw = prompt.strip()
    tokens = TOKEN.findall(raw)
    if not tokens or (" ".join(tokens) != re.sub(r"\s+", " ", raw) and " ".join(tokens) != raw):
        return None
    if normalize(tokens[0]) == "ممكن":
        tokens = tokens[1:]
    elif normalize(" ".join(tokens[:2])) == "لو سمحت":
        tokens = tokens[2:]
    phrase = normalize(" ".join(tokens))
    try:
        if phrase.startswith("شغل ") and " ضد الكمبيوتر" in phrase and not phrase.startswith("شغل اعلام "):
            return "game party_ai", party_arguments(tokens, normalize)
        if normalize(" ".join(tokens[:3])) in {"حدد لقب العضو", "اضبط لقب العضو"}:
            if len(tokens) != 5 or len(nick := _value("new_nick", tokens[4])) > 32:
                raise ValueError("new_nick")
            return "admin setnick", (("member", _value("member", tokens[3])), ("new_nick", nick))
        if phrase == "نقاط فعالياتي":
            return "admin event_points", (("member", "self"),)
        if phrase in {"تفاصيل هذه القناة", "معلومات هذا الروم"}:
            return "tools channelinfo", (("channel", "here"),)
        if phrase in {"انسخ هذه القناة", "كرر هذا الروم"}:
            return "channels clone_channel", (("channel", "here"),)
        if normalize(" ".join(tokens[:-1])) in {"رتب هذه القناة", "رتب صوتي الحالي"}:
            voice = phrase.startswith("رتب صوتي")
            return ("channels move_voice" if voice else "channels move_channel",
                    (("channel", "voice" if voice else "here"), ("position", _value("position", tokens[-1]))))
        if normalize(" ".join(tokens[:-1])) == "انقل الي صوتي":
            return "sanctions vmove", (("member", _value("member", tokens[-1])), ("channel", "voice"))
    except ValueError:
        if explain:
            raise ValueError("راجع اسم اللعبة أو الهدف والخيارات في الطلب.") from None
        return None
    if phrase in {"توب الصوت", "توب الصوتي", "متصدري الصوت", "top voice"}:
        return "top", (("mode", "voice"),)
    if tokens and normalize(" ".join(tokens[:-1])) in {"رانك", "رتبة المستوى", "بطاقة مستوي", "مستوي العضو"}:
        tokens = ["rank", tokens[-1]]
    for count in range(min(len(tokens), 7), 0, -1):
        path = index.get(normalize(" ".join(tokens[:count])))
        if path:
            route = ROUTES[path]
            try:
                return path, extended_arguments(path, route, tokens[count:], normalize)
            except ValueError:
                if explain:
                    if path == "services service_coupon":
                        raise ValueError("اكتب رقم الخدمة وحده. أدخل الكوبون في النموذج الخاص.")
                    fields = []
                    for field in route.fields:
                        if "=" in field or ":private" in field:
                            continue
                        kind = field.split(":")[-1]
                        if kind in MEMBERS:
                            label = "@عضو"
                        elif kind in CHANNELS:
                            label = "#قناة"
                        elif kind in ROLES:
                            label = "@رتبة"
                        elif kind in BOUNDS:
                            label = f"{kind} ({BOUNDS[kind][0]}–{BOUNDS[kind][1]})"
                        elif kind in FORMATS or kind in {"delay", "duration", "lock", "members"}:
                            label = kind
                        else:
                            label = "«" + field + "»"
                        fields.append(label)
                    raise ValueError("راجع الصيغة واكتب طلبًا واحدًا · " + " ".join([route.title, *fields]))
                continue
    return None


def preview(path, args, channel_id):
    import discord
    route = ROUTES[path]
    title = route.title
    if path == "admin massrole":
        title = "إضافة رتبة" if dict(args)["action"] == "add" else "سحب رتبة"
        title += " · " + {"all": "الجميع", "bots": "البوتات", "role": "حاملو رتبة المصدر"}[dict(args)["scope"]]
    if path == "admin setnick" and "new_nick" in dict(args):
        title = "تغيير لقب العضو"
    if path == "game party_ai":
        from prime_games.party_data import GAMES
        title = GAMES[dict(args)["game_key"]] + " ضد الكمبيوتر"
    if path == "announce" and dict(args).get("mention"):
        title += " · تنبيه للجميع"
    lines = [f"**{title}** · `/{path}` · <#{channel_id}>"]
    for key, value in args:
        if key in MEMBERS:
            lines.append(f"<@{value}>")
        elif key in ROLES:
            lines.append(("المصدر · " if key == "source_role" else "") + f"<@&{value}>")
        elif key in CHANNELS:
            lines.append(f"{key} · <#{value}>")
        elif key == "members":
            lines.append(" ".join(f"<@{uid}>" for uid in value))
        elif key not in {"question", "prompt", "text", "content", "reason", "description",
                         "idea", "message", "response", "coupon", "confirm"}:
            lines.append(f"{key} · " + discord.utils.escape_markdown(str(value))[:120])
    if path in {"chat delete_after", "chat delete_before"}:
        lines.append("قد يُحذف حتى ١٠ آلاف رسالة. الحذف نهائي.")
    if path == "chat nuke":
        lines.append("سيُحذف سجل هذه القناة بالكامل ويتغيّر معرّفها.")
    from .slash_edits import FIELDS
    if path in FIELDS and (set(dict(args)) - route.parameters) & (FIELDS[path] - {"channel"}):
        lines.append("تعديل للمالك فقط. راجع القيم ثم اكتب اسم الأمر للتأكيد.")
    elif route.mode == "provider":
        lines.append("قد يستهلك هذا الطلب رصيد مزوّد الذكاء. اضغط للمتابعة.")
    elif path == "services service_coupon":
        lines.append("أدخل الكوبون في النموذج الخاص بعد الضغط.")
    elif route.mode in {"owner", "admin"}:
        lines.append("إجراء حساس. راجع الرسالة الأصلية والأهداف ثم اكتب اسم الأمر في نافذة التأكيد.")
    elif route.write:
        lines.append("راجع الرسالة الأصلية والهدف قبل التأكيد.")
    else:
        lines.append("اضغط للعرض.")
    return "\n".join(lines)


def incomplete_target(prompt, normalize, index):
    """Only store the canonical path for single-target commands, never raw content."""
    path = index.get(normalize(prompt))
    if not path:
        return None
    fields = [name.split(":")[-1] for name in ROUTES[path].fields if "=" not in name]
    if len(fields) != 1:
        return None
    kind = fields[0]
    hint = ("العضو" if kind in MEMBERS else "القناة" if kind in CHANNELS else
            "الرتبة" if kind in ROLES else None)
    if hint:
        return path, f"منشن {hint} المطلوبة لأمر `/{path}` أو اكتب إلغاء." if kind not in MEMBERS else (
            f"منشن العضو المطلوب لأمر `/{path}` أو اكتب إلغاء.")
