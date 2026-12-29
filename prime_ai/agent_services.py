"""Local, requester-bound PRIME integrations. No provider sees operational records."""
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace

import discord

from interaction_runtime import mark_manual_response
from . import agent_aigon, agent_recovery, agent_applications, slash_edits, provision, local_drafts, agent_member, agent_operations, agent_tickets, local_slash, slash_phrases, slash_targets
from .agent_security import guard_targets
from .errors import AccessDenied
from server_command_access import administrator

LOG = logging.getLogger(__name__)
NONE = discord.AllowedMentions.none()
HELP = "اكتب مثل «سوي فعالية تحدي إيجوس | 2030-04-25 20:00 | منتج 12». التوقيت بتوقيت اليمن."
ADMIN_READS = {
    "bot_list": "بوتات السيرفر",
    "member_stats": "إحصائيات الأعضاء",
    "no_role": "الأعضاء بلا رتب",
    "role_members": "أعضاء الرتبة",
}
SERVICE_LINKS = {
    **{path: route.title for path, route in local_slash.ALL_ROUTES.items()},
    **{"admin " + key: title for key, title in ADMIN_READS.items()},
    "warnings": "عدد التحذيرات للمشرف المخوّل",
    "admin dossier": "ملخص العقوبات دون الملاحظات الخاصة",
    "tournament bracket": "شجرة مواجهات بطولة حسب رقمها",
    "leaderboard": "متصدرو الاقتصاد",
    "standings": "ترتيب فرق البطولات",
    "wallet": "عرض رصيد صاحب الطلب",
    "profile": "بطاقة العضو ومنتجات المتجر",
    "game list": "الألعاب المفعلة",
    "game season": "ترتيب الموسم",
    "game history": "آخر مباريات صاحب الطلب",
    "events": "الفعاليات القادمة",
    "event_create": "فعالية حضور أو فعالية مرتبطة بمنتج",
    "event_reward": "مكافأة الحضور أو جائزة منتج لفائز مسجل",
    "event_cancel": "إلغاء من قناة الإعلان",
    "services applications_pending": "التقديمات المعلقة المصرح بها",
    "services application_view": "عرض للمراجع فقط",
    "services application_forms": "النماذج وحالتها",
    "services application_form_toggle": "تفعيل أو إيقاف بعد التأكيد",
}

REPORTS = {"wealth": "متصدرو الاقتصاد", "standings": "ترتيب فرق البطولات",
           "wallet": "محفظتك في السيرفر", "upcoming": "الفعاليات القادمة",
           "tickets": "التذاكر غير المستلمة", "applications": "التقديمات المعلقة",
           "sales": "أكثر منتجات متجر البروفايل مبيعًا", "games": "الألعاب المفعلة",
           "matches": "آخر مبارياتك المكتملة", "season": "ترتيب الموسم التنافسي",
           "forms": "نماذج التقديم وحالتها", "products": "منتجات متجر البروفايل"}
LOCAL_READS = {
    **{key: ("fetch_server_data", title) for key, title in ADMIN_READS.items()},
    "member_profile": ("fetch_member", "ملف العضو"),
    "channel_list": ("fetch_channels", "القنوات المتاحة لك"),
    "roles": ("fetch_roles", "رتب السيرفر"),
    "member_count": ("fetch_server_data", "عدد أعضاء السيرفر"),
}
SLASH = {"slash:" + path: path for path in local_slash.ALL_ROUTES} | slash_edits.WRITES
READS = {*agent_recovery.READS, *agent_aigon.READS, "product_info", "member_wallet", "profile_card", "ticket_digest", *(kind for kind, path in SLASH.items() if kind not in slash_edits.WRITES and not local_slash.ALL_ROUTES[path].write),
         *LOCAL_READS, *REPORTS, "review_application", "bracket"}


class Notice(Exception):
    pass


@dataclass(frozen=True)
class Request:
    kind: str
    args: tuple = ()


def norm(value):
    text = unicodedata.normalize("NFKC", value).casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Mn" and c != "ـ")
    return " ".join(text.translate(str.maketrans("أإآى٠١٢٣٤٥٦٧٨٩", "اااي0123456789")).split())


PHRASES = slash_phrases.aliases(norm)
SLASH_SKILLS = {"rank": "query_leveling", "top": "query_leveling", "tools roleinfo": "fetch_role",
                "tools channelinfo": "fetch_channel", "tools serverinfo": "fetch_server_data"}


def clean(value):
    return discord.utils.escape_mentions(discord.utils.escape_markdown(" ".join(str(value).split())[:45]))


def local_read(prompt):
    """Exact list/count requests only. Never consume a compound or negated request."""
    text = norm(prompt).strip(" ؟?!،.")
    text = re.sub(r"^(?:ممكن |لو سمحت )?(?:طلع|اعرض|وريني|ورني|هات|جيب|عطني|اعطيني|ابي|ابغي|show|list)(?: لي|لي)? ", "", text)
    text = re.sub(r"^(?:كل |جميع |قائمة |قائمه |اسماء )", "", text)
    text = re.sub(r" (?:في |حق )?(?:السيرفر|السرفر|السيرفر هذا|السيرفر عندنا|السيرفر ذا)$", "", text)
    if re.fullmatch(r"(?:ال)?(?:قنوات|رومات)|(?:server )?channels", text):
        return "channel_list"
    if re.fullmatch(r"(?:ال)?(?:رتب|رولات)|(?:server )?roles", text):
        return "roles"
    if re.fullmatch(r"(?:(?:كم )?عدد (?:ال)?اعضاء|كم (?:عضو|اعضاء|الاعضاء)(?: عندنا)?|member count)", text):
        return "member_count"
    if text in {"بوتات", "البوتات", "bots", "bot list"}:
        return "bot_list"
    if text in {"احصائيات الاعضاء", "احصاءات الاعضاء", "احصائيات اعضاء", "member stats"}:
        return "member_stats"
    if re.fullmatch(r"(?:(?:ال)?اعضاء|مين|من)(?: اللي)? (?:بلا|بدون|ما عندهم) (?:رتب|رتبه|رتبة)|no role", text):
        return "no_role"
    if re.fullmatch(r"(?:اعضاء (?:رتب[هة] )?|مين (?:عنده|معه) (?:رتب[هة] )?|role members )<@&[0-9]{15,22}>", text):
        return "role_members"
    return None


def profile_target(prompt):
    return agent_member.target(norm(prompt).strip(" ؟?!،."))


def parse(prompt):
    try:
        edit = slash_edits.parse(prompt, norm)
    except ValueError as exc:
        raise Notice("راجع خيارات التعديل. لم يتم تنفيذ أي تغيير.") from exc
    if edit:
        return Request("edit:" + edit[0], edit[1])
    if setup := agent_aigon.parse(prompt) or agent_applications.parse(prompt) or provision.parse(prompt):
        return setup
    if norm(prompt) in {"بروفايلي", "بطاقة بروفايلي", "بطاقتي الشخصية"}:
        return Request("profile_card", ("self",))
    if target := re.fullmatch(r"(محفظة|رصيد|بطاقة بروفايل) <@!?([0-9]{15,22})>", norm(prompt)):
        return Request("profile_card" if target[1] == "بطاقة بروفايل" else "member_wallet", (int(target[2]),))
    if target := profile_target(prompt):
        return Request("member_profile", (target,))
    if kind := local_read(prompt):
        if kind == "role_members":
            return Request(kind, (int(re.search(r"<@&([0-9]+)>", norm(prompt))[1]),))
        return Request(kind)
    text = norm(prompt).strip(" ؟?!،.")
    if slash := slash_phrases.parse(prompt, norm, PHRASES) or local_slash.parse(prompt, norm):
        path, args = slash
        return Request("slash:" + path, args)
    if operation := agent_operations.parse(text):
        return operation
    if ticket := agent_tickets.parse(text):
        if ticket.kind != "ticket_digest" and prompt.rstrip().endswith(("?", "؟")):
            return None
        return ticket
    text = re.sub(r"^(?:ممكن |لو سمحت )?(?:طلع|اعرض|وريني|ورني|هات|جيب|عطني|اعطيني|وش|ايش|ابي|ابغى|ابغي|show)(?: لي)? ", "", text)
    if text in {"نماذج التقديم", "نماذج التقديمات", "قائمه النماذج", "قائمة النماذج", "استمارات التقديم"}:
        return Request("forms")
    if text in {"مبارياتي", "نتايج مبارياتي", "نتائج مبارياتي", "سجل مبارياتي", "اخر مبارياتي", "game history"}:
        return Request("matches")
    if re.fullmatch(r"(?:ترتيب|صدارة|صداره|نقاط) (?:فرق )?البطول(?:ات|ة|ه)|tournament standings", text):
        return Request("standings")
    if re.fullmatch(r"(?:ترتيب|متصدرو|متصدرين) الاقتصاد|(?:مين |من )?اغني (?:اعضاء |ناس في )?السيرفر|economy leaderboard", text):
        return Request("wealth")
    bracket = re.fullmatch(r"(?:شجر[هة] (?:مواجهات )?البطول[هة]|مواجهات البطول[هة]|tournament bracket) (?:رقم )?#?([1-9][0-9]{0,17})", text)
    if bracket:
        return Request("bracket", (int(bracket[1]),))
    if text in {"ترتيب الموسم", "صداره الموسم", "صدارة الموسم", "ترتيب الالعاب", "game season"}:
        return Request("season")
    if text in {"رصيدي", "كم رصيدي", "كم معي", "محفظتي", "فلوسي", "wallet", "my balance"}:
        return Request("wallet")
    if text in {"الفعاليات", "الفعاليات القادمة", "الفعاليات القادمه", "جدول الفعاليات", "events"}:
        return Request("upcoming")
    if re.fullmatch(r"(?:ال)?(?:تذاكر|تكتات|تيكتات|تكت) (?:غير (?:ال)?مستلم[هة]|(?:اللي )?(?:محد|ما احد|ما حد) (?:استلمها|مسكها)|(?:اللي |الي )?(?:ما|لسه ما|باقي ما) (?:انمسكت|انستلمت|استلموها)|بدون مستلم)|unclaimed tickets", text):
        return Request("tickets")
    if re.fullmatch(r"(?:ال)?(?:تقديمات|طلبات التقديم|طلبات) (?:(?:ال)?معلق[هة]|(?:اللي )?(?:تنتظر المراجع[هة]|ما (?:راجعناها|انراجعت)))|pending applications", text):
        return Request("applications")
    if re.fullmatch(r"(?:اكثر (?:منتج|المنتجات) (?:انشري|انباع|مبيعا|مبيعات)(?: (?:في المتجر|بالمتجر))?|مبيعات المتجر|top sales)", text):
        return Request("sales")
    if text in ("منتجات المتجر", "قائمة منتجات المتجر", "منتجات متجر البروفايل", "في المتجر", "store items"):
        return Request("products")
    if text in ("الالعاب", "العاب", "قائمة الالعاب", "الالعاب المتاحة", "الالعاب المفعلة", "الالعاب المتاحه", "الالعاب اللي نقدر نلعبها", "games"):
        return Request("games")
    match = re.fullmatch(r"(?:شغل|افتح|ابدا|start|play)(?: لي)? (?:لعبة |لعبه )?(.{1,64}?)(?: (?:ل ?)?(\d{1,3})(?: (?:اشخاص|لاعبين|لاعب|players))?)?", text)
    if match:
        name, count = match.groups()
        if "ضد الكمبيوتر" in name or re.match(r"(?:بطولة|سكريم)(?: |$)", name):
            return None
        return Request("game", (name, int(count) if count else None))
    match = re.fullmatch(r"(?:سوي|سو|انشئ|جهز)(?: لي)? فعالي[هة] (.+)", text)
    if match and ("|" in text or "جائز" in text or "متجر" in text):
        parts = prompt.split("|")
        if len(parts) in {3, 6}:
            title = re.sub(r"^.*?فعالي[هة]\s+", "", parts[0].strip()).strip()
            item = re.fullmatch(r"(?:منتج *#?)?([1-9]\d{0,8})", norm(parts[2]))
            if item and re.fullmatch(r"[\w -]{3,100}", title) and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", norm(parts[1])):
                try:
                    when = datetime.fromisoformat(norm(parts[1]) + "+03:00")
                    extra = ()
                    if len(parts) == 6:
                        from .agent_commands import safe_text
                        description, location, capacity = (p.strip() for p in parts[3:])
                        if not re.fullmatch(r"[0-9٠-٩]{1,5}", capacity) or int(capacity) > 10000:
                            raise Notice("السعة بين 0 و10000.")
                        extra = (safe_text(description, 400), safe_text(location, 200), int(capacity))
                    return Request("event", (title, when, int(item[1]), *extra))
                except ValueError:
                    pass
        raise Notice(HELP)
    match = re.fullmatch(r"(?:سلم|اصرف|امنح) جائز[هة] (?:ال)?فعالي[هة] #?([1-9]\d{0,8}) (?:ل ?)?<@!?(\d{15,20})>", text)
    if match:
        return Request("award", tuple(map(int, match.groups())))
    return None


def resolve(rows, name, capacity):
    choices = [r for r in rows if name in {norm(v.replace("_", " ")) for v in
               [r["name"], *r["aliases"]]} or name in {norm(v) for v in r["aliases"]}]
    if not choices:
        return None
    if len(choices) != 1:
        raise Notice("الاسم يطابق أكثر من لعبة. استخدم اختصارًا محددًا.")
    row = choices[0]
    if not row["enabled"]:
        raise Notice("هذه اللعبة معطلة في السيرفر.")
    if capacity is not None and (row["key"] != "mafia" or not 5 <= capacity <= 15):
        raise Notice("تحديد السعة متاح للمافيا فقط من 5 إلى 15 لاعبًا.")
    return row["family"], row["key"], row["name"], capacity


async def store_rows(db, gid, sales):
    if sales:
        sql = """SELECT i.item_id,i.name,COUNT(*) FROM profile_store_transactions t
                 JOIN profile_store_items i ON i.item_id=t.item_id
                 WHERE t.guild_id=? AND t.transaction_type='purchase' AND t.delta<0
                 GROUP BY i.item_id,i.name ORDER BY COUNT(*) DESC,i.item_id LIMIT 10"""
        params = (gid,)
    else:
        sql = """SELECT item_id,name,stock_remaining FROM profile_store_items WHERE is_active=1
                 AND deleted_at IS NULL AND EXISTS(SELECT 1 FROM profile_store_settings
                 WHERE settings_id=1 AND enabled=1) ORDER BY sort_order,item_id LIMIT 20"""
        params = ()
    async with db.execute(sql, params) as cursor:
        return [f"#{i} · {clean(name)}" + (f" · {count} عملية شراء" if sales else " · نفدت الكمية" if count == 0 else "")
                for i, name, count in await cursor.fetchall()]


async def tickets(guild, actor, community, rows):
    lines = []
    for row in rows:
        if row["guild_id"] != guild.id or row["status"] == "closed" or row.get("claimed_by"):
            continue
        channel = guild.get_channel(int(row["channel_id"]))
        if channel and channel.permissions_for(actor).view_channel and community._is_ticket_staff(actor, row):
            lines.append(f"#{row['id']} · <#{channel.id}>")
            if len(lines) == 15:
                break
    return lines


async def applications(guild, actor):
    from application_review_permissions import may_review_application
    from community_applications_store import list_community_applications, get_community_application
    lines = []
    for row in await list_community_applications(guild.id, "pending", 15):
        app = await get_community_application(guild.id, row["id"])
        if (app and app["status"] == "pending" and not app.get("cancelled_at")
                and await may_review_application(guild, app, actor)):
            lines.append(f"#{row['id']} · {clean(row['form_name'])} · {clean(row['username'])}")
    return lines


def bind_context(req, message):
    """Freeze relative targets before showing the review, including in batches."""
    if req.kind == "profile_card" and req.args == ("self",):
        return Request(req.kind, (message.author.id,))
    if req.kind not in SLASH:
        return req
    args = []
    for key, value in req.args:
        if key == "member" and value == "self":
            value = str(message.author.id)
        if key == "channel" and value == "here":
            value = str(message.channel.id)
        if key == "channel" and value == "voice":
            voice = getattr(getattr(message.author, "voice", None), "channel", None)
            if voice is None:
                raise Notice("ادخل قناة صوتية أو حدّد القناة بالمنشن.")
            value = str(voice.id)
        args.append((key, value))
    return Request(req.kind, tuple(args))


async def reward_review(message, req):
    from cogs.community_events import review_rewards
    args = dict(req.args)
    try:
        state = await review_rewards(message.guild.id, args["event_id"])
    except ValueError as exc:
        raise Notice(str(exc)) from exc
    if state.channel_id != message.channel.id or not state.message_id:
        raise Notice("اطلب المكافأة في قناة إعلان الفعالية.")
    count = len(state.recipients)
    return state, (f"\n{clean(state.title)} · {count} مستفيد · الإجمالي {count * args['amount']:,} عملة."
                   " سيتم إنهاء الفعالية ولا يمكن التراجع.")


class Services:
    def __init__(self, cog, db):
        self.cog, self.db = cog, db
        self.ticket_busy = set()

    async def authorize(self, guild, channel, uid, kind, *, consume=False, include_config=False, args=()):
        from .linked_commands import ensure_command_policy_binding
        write = kind not in READS
        # Separate private member actions and in-channel games from server changes.
        path = SLASH.get(kind)
        personal = path in {"daily", "work", "deposit", "withdraw", "pay", "rob", "reminder_cancel",
                            "report_member", "services service_cancel", "services application_reply",
                            "game claim_mission"}
        game = kind == "game" or bool(path and local_slash.ALL_ROUTES[path].public_game)
        turn, config = await self.cog.media.fresh(
            guild, channel, uid, write=write and kind not in agent_tickets.ACTIONS and kind not in agent_applications.ACTIONS
            and kind not in agent_aigon.MEMBER_WRITES, **({"member_action": True} if write and (personal or game) else {}))
        service = {"forms": "applications", "form_toggle": "applications", "review_application": "applications",
                   "cancel_event": "events", "season": "games", "matches": "games", "sales": "store", "products": "store", "game": "games",
                   "award": "events", "event": "events", "upcoming": "events",
                   "bracket": "games", "standings": "games", "wealth": "economy", "wallet": "economy"}.get(kind, kind)
        service = {"member_wallet": "economy", "profile_card": "store"}.get(kind, service)
        service = provision.SERVICES.get(kind, service)
        if kind in agent_tickets.ACTIONS:
            service = "tickets"
        elif kind in agent_applications.ACTIONS:
            service = "applications"
        if kind not in LOCAL_READS and not config.get("agent", {}).get(service, True):
            raise Notice("هذا الربط متوقف في إعدادات A1.")
        actor = turn.author
        if (kind not in READS and kind not in SLASH and kind != "game" and kind not in agent_aigon.MEMBER_WRITES
                and not administrator(guild, actor)):
            raise AccessDenied("administrator_required")
        perms = channel.permissions_for(actor)
        if not perms.view_channel or not perms.send_messages:
            raise AccessDenied()
        if kind in slash_edits.WRITES and actor.id != guild.owner_id:
            raise AccessDenied("owner_only")
        if kind in SLASH:
            if kind == "slash:event_reward" and not config.get("agent", {}).get("economy", True):
                raise AccessDenied("economy_disabled")
            await local_slash.authorize(self.cog.bot, guild, channel, actor, config, SLASH[kind], args=args)
        if kind in ("applications", "sales", "forms", "form_toggle", "cancel_event") and not perms.manage_guild:
            raise AccessDenied()
        if kind in ("event", "award") and (uid != guild.owner_id or not self.cog.bot.get_cog("CommunityEvents")):
            raise AccessDenied()
        if write:
            safety = config["safety"]
            if kind in agent_aigon.WRITES and not safety.get("enabled"):
                raise Notice("تنفيذ الطلبات متوقف في إعدادات الحماية.")
            guard_targets(guild, actor, guild.me, kind, {}, channel, safety)
            if (safety.get("dry_run", True) or not safety.get("mass_action_protection", True)
                    or not safety.get("prompt_injection_protection", True)):
                raise Notice("تنفيذ الطلبات متوقف في إعدادات الحماية.")
        command = {"member_wallet": "wallet", "profile_card": "profile", "bracket": "bracket", "standings": "standings", "wealth": "leaderboard",
                   "forms": "application_forms", "form_toggle": "application_form_toggle",
                   "review_application": "application_view", "cancel_event": "event_cancel",
                   "wallet": "wallet", "upcoming": "events", "applications": "applications_pending",
                   "games": "game list", "matches": "game history", "season": "game season",
                   "products": "profile", "event": "event_create", "award": "event_reward"}.get(kind)
        if kind in agent_applications.ACTIONS:
            command = "application_form_create" if kind == "form_edit" else "application_view"
        if kind in ADMIN_READS:
            if not self.cog.bot.get_cog("AdminAdvancedCog"):
                raise Notice("وحدة الإدارة غير متاحة.")
            if not (perms.manage_roles if kind == "role_members" else perms.kick_members):
                raise AccessDenied()
            command = kind
        if kind in LOCAL_READS or SLASH.get(kind) in SLASH_SKILLS:
            import prime_ai_runtime as runtime
            from .linked_commands import ensure_read_skill_command_policy
            key = LOCAL_READS[kind][0] if kind in LOCAL_READS else SLASH_SKILLS[SLASH[kind]]
            catalog = await self.cog._agent_catalog(guild.id, config)
            if key not in catalog or not catalog[key].enabled:
                raise AccessDenied("skill_disabled")
            skill = await runtime.skill_policy(guild.id, catalog[key].skill, actor, channel, key)
            await ensure_read_skill_command_policy(guild, actor, channel, key)
            if consume and (wait := runtime.consume_read_limit(guild, actor, skill)):
                raise Notice(f"انتظر {int(wait) + 1} ثانية قبل تكرار الاستعلام.")
        if command:
            await ensure_command_policy_binding(guild, actor, channel, command)
        return (actor, config) if include_config else actor

    async def report(self, guild, actor, kind, *, member_label=None):
        if kind == "wealth":
            rows = []
            for index, entry in enumerate(await self.db.get_economy_leaderboard(guild.id, 10), 1):
                member = guild.get_member(int(entry["user_id"]))
                name = clean(member.display_name) if member else f"عضو {entry['user_id']}"
                rows.append(f"{index}. {name} · {int(entry['total']):,} عملة")
        elif kind == "standings":
            rows = [f"{index}. {clean(r['team_name'])} · {r['points']} نقطة · {r['wins']} فوز · {r['losses']} خسارة"
                    for index, r in enumerate(await self.db.get_tournament_scores(guild.id, 10), 1)]
        elif kind == "wallet":
            user = await self.db.get_or_create_user(actor.id, guild.id)
            rows = [f"الكاش · {user['balance']:,}", f"البنك · {user['bank']:,}",
                    f"الإجمالي · {user['balance'] + user['bank']:,}"]
        elif kind == "forms":
            from community_applications_store import get_application_forms
            rows = [f"#{r['id']} · {clean(r['name'])} · {'مفعّل' if r['enabled'] else 'متوقف'} · {len(r['questions'])} أسئلة"
                    for r in (await get_application_forms(guild.id))[:20]]
        elif kind == "matches":
            from prime_games.ranked import history
            from prime_games.registry import registry

            rows = []
            for match in await history(guild.id, actor.id):
                try:
                    game = registry.get(match["game_key"]).name
                except ValueError:
                    game = match["game_key"]
                outcome = ("فوز" if match["winner_id"] == actor.id else
                           "تعادل" if match["result"] == "draw" else "خسارة")
                rows.append(f"#{match['id']} · {clean(game)} · {outcome}")
        elif kind == "season":
            from prime_games.ranked import season, standings

            period = season()
            rows = [f"{i}. <@{r['user_id']}> · {r['rating']} · {clean(r['tier'])}"
                    for i, r in enumerate(await standings(guild.id, period), 1)]
            if rows:
                rows.insert(0, period)
        elif kind == "upcoming":
            from cogs.community_events import list_events
            rows = [f"#{e['id']} · {clean(e['title'])} · {e['starts_at']} · الحضور {e['attendees'] or 0}"
                    for e in await list_events(guild.id)]
        elif kind == "tickets":
            community = self.cog.bot.get_cog("Community")
            if not community:
                raise Notice("نظام التذاكر غير متاح.")
            rows = await tickets(guild, actor, community, await self.db.get_active_tickets(guild.id))
        elif kind == "applications":
            rows = await applications(guild, actor)
        elif kind == "games":
            from prime_games.game_catalog import catalog
            rows = [clean(r["name"]) for r in await catalog(guild.id) if r["enabled"]]
        else:
            async with self.db.connect() as db:
                rows = await store_rows(db, guild.id, kind == "sales")
        subtitle = {"wealth": "أول 10 حسب إجمالي الرصيد", "standings": "أول 10 فرق حسب النقاط",
                    "applications":"ضمن أول 15 طلبًا حسب الأولوية", "sales":"أول 10 حسب عدد المشتريات المدفوعة في السيرفر",
                    "tickets":"حتى 15 تذكرة حسب الأولوية", "products":"أول 20 منتجًا"}.get(kind, "")
        title = ("محفظة " + member_label) if member_label else REPORTS[kind]
        return ("**" + title + "**\n" + subtitle + "\n" + ("\n".join(rows) or "ما فيه نتائج متاحة لك."))[:1950]

    async def snapshot(self, guild, request):
        if request.kind == "game":
            from prime_games.game_catalog import catalog
            return resolve(await catalog(guild.id), *request.args)
        if request.kind in ("event", "award"):
            from cogs import community_events as events
            async with self.db.connect() as db:
                if request.kind == "event":
                    title, when, item = request.args[:3]
                    if when <= datetime.now(timezone.utc):
                        raise Notice("اختر موعدًا في المستقبل.")
                    return await events.prize_item(db, item)
                event, uid = request.args
                member = await guild.fetch_member(uid)
                if member.bot:
                    raise Notice("اختر عضوًا مسجلًا في الفعالية.")
                return await events.event_prize(db, guild.id, event, uid)
        return ()

    async def target_followup(self, message, prompt, pending):
        import prime_ai_control as control
        key = (message.guild.id, message.channel.id, message.author.id)
        if pending:
            if not pending.startswith("p1:slash:"):
                return False
            path = pending.removeprefix("p1:slash:")
            slot = slash_phrases.incomplete_target(path, norm, PHRASES)
            if not slot or norm(prompt).strip(" .") in {"الغاء", "الغ", "لا", "خلاص", "cancel"}:
                await control.clear_pending_action_context(*key)
                await message.reply("ألغيت الطلب.", mention_author=False)
                return True
            candidate = path + " " + prompt
            if re.fullmatch(r"<(?:@!?|@&|#)[0-9]{15,22}>", prompt):
                parsed = slash_phrases.parse(candidate, norm, PHRASES)
                if parsed and parsed[0] == path:
                    await control.clear_pending_action_context(*key)
                    # Build a fresh review via the normal service path, with no instant execution.
                    return await self.handle(message, candidate)
        else:
            slot = slash_phrases.incomplete_target(prompt, norm, PHRASES)
            if not slot:
                return False
            await control.save_pending_action_context(*key, "p1:slash:" + slot[0], expires_in=180)
        await message.reply(slot[1], mention_author=False, allowed_mentions=NONE)
        return True

    async def independent_reviews(self, message, prompt):
        """Prepare all reviews before posting any. Every callback retains its own checks."""
        from .agent_plans import limit
        if len(prompt) > 1500 or any(c in prompt for c in '"«»|\n'):
            return False
        parts = re.split(r"\s*[،,؛;]\s*و?| +و(?=الرتب|القنوات|الرومات|البوتات|عدد |اعرض |ورني |هات )", prompt)
        if len(parts) < 2 or any(not part for part in parts):
            return False
        if len(parts) > 5:
            return False
        requests = [parse(part) for part in parts]
        if not all(r and (r.kind in SLASH or r.kind in REPORTS or r.kind in LOCAL_READS)
                   and r.kind != "member_profile" for r in requests):
            return False
        requests = [bind_context(req, message) for req in requests]
        if len(set(requests)) != len(requests):
            raise Notice("في الطلب إجراء مكرر. لم أفتح أي مراجعة.")
        previews = []
        for req in requests:
            _, config = await self.authorize(message.guild, message.channel, message.author.id,
                                             req.kind, include_config=True, args=req.args)
            if len(requests) > limit(config):
                raise Notice(f"الحد الحالي {limit(config)} طلبات مستقلة.")
            path = SLASH.get(req.kind)
            if path in slash_phrases.ROUTES:
                text = slash_phrases.preview(path, req.args, message.channel.id)
            elif path:
                route = local_slash.ALL_ROUTES[path]
                text = f"{route.title} · `/{path}` · راجع الهدف في الرسالة الأصلية."
            else:
                text = REPORTS.get(req.kind) or LOCAL_READS[req.kind][1]
            snapshot = ()
            if path == "event_reward":
                snapshot, summary = await reward_review(message, req)
                text += summary
            previews.append((text, Review(self, message, req, snapshot)))
        for i, (text, view) in enumerate(previews, 1):
            await message.reply(f"طلب مستقل {i} من {len(previews)} · {text}", view=view,
                                mention_author=False, allowed_mentions=NONE)
        return True

    async def handle(self, message, prompt, *, referenced=None, attached=False):
        try:
            if attached:
                if len(message.attachments) != 1 or message.edited_at:
                    raise Notice("أرسل مرفقًا واحدًا مع الطلب في رسالة جديدة.")
                path, args = slash_edits.attached(prompt, norm, PHRASES)
                req = Request("slash:" + path, args)
            else:
                if await self.independent_reviews(message, prompt):
                    return True
                req = parse(prompt)
            if not req:
                if local_drafts.route(prompt):
                    return False
                # Keep malformed operational arguments out of model context.
                try:
                    slash_phrases.parse(prompt, norm, PHRASES, explain=True)
                except ValueError as exc:
                    raise Notice(str(exc)) from exc
                return False
            req = bind_context(req, message)
            guild, channel = message.guild, message.channel
            if req.kind == "member_profile":
                uid = req.args[0]
                if uid == "self":
                    uid = message.author.id
                elif uid == "reply":
                    reference = getattr(message, "reference", None)
                    original = referenced or getattr(reference, "resolved", None)
                    if (not original or not reference or not getattr(original, "author", None)
                            or original.id != reference.message_id or original.guild != guild
                            or original.channel != channel or not channel.permissions_for(message.author).read_message_history):
                        raise Notice("منشن العضو المقصود أو رد على رسالته في نفس القناة.")
                    uid = original.author.id
                req = Request(req.kind, (int(uid) if str(uid).isdigit() else uid,))
            snapshot = await self.snapshot(guild, req) if req.kind == "game" else ()
            if snapshot is None:
                return False
            if req.kind in provision.SERVICES or req.kind in agent_applications.ACTIONS:
                actor, config = await self.authorize(guild, channel, message.author.id, req.kind,
                                                     args=req.args, include_config=True)
                if req.kind in provision.SERVICES:
                    snapshot = await provision.snapshot(self, guild, channel, actor, req, config)
                else:
                    snapshot = await agent_applications.snapshot(self, guild, actor, channel, req, config)
            else:
                actor = await self.authorize(guild, channel, message.author.id, req.kind, args=req.args)
            if req.kind in ("event", "award"):
                snapshot = await self.snapshot(guild, req)
            if req.kind in agent_tickets.ACTIONS:
                _, snapshot, _ = await agent_tickets.context(self, guild, actor, channel, req)
            if req.kind in agent_operations.WRITES:
                snapshot = await agent_operations.snapshot(self, guild, actor, channel, req)
            if attached:
                snapshot = (message.id, message.attachments[0].id)
            if req.kind == "slash:event_reward":
                snapshot, summary = await reward_review(message, req)
            view = Review(self, message, req, snapshot)
            if req.kind in SLASH:
                path = SLASH[req.kind]
                route = local_slash.ALL_ROUTES[path]
                text = f"{route.title} · `/{path}`"
                if path in slash_phrases.ROUTES:
                    text = slash_phrases.preview(path, req.args, message.channel.id)
                    if path == "event_reward":
                        text += summary
                elif req.args and route.argument not in {"query", "text", "maps_list"}:
                    text += " · " + " · ".join(clean(value) for _, value in req.args)
                if path not in slash_phrases.ROUTES:
                    text += " · راجع الطلب قبل التأكيد." if route.write else " · اضغط للعرض."
            elif req.kind == "product_info":
                text = f"عرض تفاصيل المنتج #{req.args[0]} ومخزونه لك وحدك."
            elif req.kind in provision.SERVICES:
                text = discord.utils.escape_markdown(provision.preview(req, snapshot))
            elif req.kind in agent_applications.ACTIONS:
                text = agent_applications.preview(req, snapshot)
            elif req.kind == "form_toggle":
                text = f"{'تفعيل' if req.args[1] else 'إيقاف'} نموذج التقديم #{req.args[0]} في هذا السيرفر."
            elif req.kind == "cancel_event":
                text = f"إلغاء الفعالية #{req.args[0]} · {clean(snapshot['title'])}. لا يمكن التراجع هنا."
            elif req.kind in LOCAL_READS:
                text = LOCAL_READS[req.kind][1] + " · اضغط لعرض النتيجة لك وحدك."
            elif req.kind in {"member_wallet", "profile_card"}:
                text = ("محفظة" if req.kind == "member_wallet" else "بطاقة بروفايل") + f" <@{req.args[0]}> · تظهر لك وحدك."
            elif req.kind == "ticket_digest":
                text = agent_tickets.ACTIONS[req.kind][1]
            elif req.kind in READS:
                text = "افتح التقرير هنا. النتيجة تظهر لك وحدك."
            elif req.kind in agent_tickets.ACTIONS:
                text = agent_tickets.preview(req, snapshot)
            elif req.kind == "game":
                text = "تشغيل **" + clean(snapshot[2]) + "** في هذه القناة"
                if snapshot[3]:
                    text += f" · السعة القصوى {snapshot[3]} لاعبين"
            elif req.kind == "event":
                title, when, item = req.args[:3]
                text = f"نشر فعالية **{clean(title)}** هنا · <t:{int(when.timestamp())}:F>\nجائزة لفائز واحد · #{item} {clean(snapshot[0])}"
                text += "\nيُفحص المخزون عند التسليم. إنشاء الفعالية لا يحجز قطعة."
                if len(req.args) == 6:
                    desc, location, capacity = req.args[3:]
                    text += f"\n{discord.utils.escape_markdown(desc)}\n{discord.utils.escape_markdown(location)} · السعة {capacity or 'مفتوحة'}"
            else:
                event, uid = req.args
                text = (f"إنهاء الفعالية #{event} ومنح <@{uid}> المنتج #{snapshot[0]} "
                        f"**{clean(snapshot[1])}** مجانًا. لا يمكن التراجع من هنا.")
            if attached:
                text += "\nسيُستخدم المرفق المرسل مع طلبك."
            await message.reply(text, view=view, mention_author=False, allowed_mentions=NONE)
            return True
        except Notice as exc:
            text = str(exc)
        except (AccessDenied, PermissionError, discord.Forbidden):
            text = "ما عندك صلاحية لهذا الطلب في القناة."
        except (ValueError, discord.NotFound):
            text = "تعذّر التحقق من البيانات. راجع الهدف وإعدادات الخدمة."
        except Exception:
            LOG.exception("P1 service unavailable")
            text = "تعذّر فتح الخدمة الآن."
        await message.reply(text, mention_author=False, allowed_mentions=NONE)
        return True

    async def execute(self, it, req, snapshot, *, form=None):
        guild, channel = it.guild, it.channel
        if req.kind in provision.SERVICES:
            actor, config = await self.authorize(guild, channel, it.user.id, req.kind,
                                                 consume=True, include_config=True)
            return await provision.execute(self, it, actor, req, snapshot, config)
        if req.kind in agent_applications.ACTIONS:
            actor, config = await self.authorize(guild, channel, it.user.id, req.kind,
                                                 consume=True, include_config=True)
            return await agent_applications.execute(self, it, actor, req, snapshot, config)
        if req.kind in agent_tickets.ACTIONS:
            return await agent_tickets.execute(self, it, req, snapshot, note=form)
        if SLASH.get(req.kind) in slash_phrases.ROUTES:
            actor, config = await self.authorize(guild, channel, it.user.id, req.kind,
                                                 consume=True, include_config=True, args=req.args)
            path = SLASH[req.kind]
            if req.kind in slash_edits.WRITES or slash_phrases.ROUTES[path].write:
                wait = await self.cog._take_action_rate_limits(guild, actor, slash_targets.equivalent(path, req.args), config)
                if wait:
                    raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
            kwargs = {}
            if path == "event_reward":
                kwargs["reward_snapshot"] = snapshot
            if path in slash_edits.ATTACHMENTS and snapshot:
                kwargs["attachment"] = await slash_edits.attachment(channel, actor, path, snapshot, config)
            if form is not None:
                kwargs["form"] = form
            if req.kind in slash_edits.WRITES:
                kwargs["edit"] = True
            await local_slash.invoke(self.cog.bot, it, actor, path, req.args, config=config, **kwargs)
            return None
        actor = await self.authorize(guild, channel, it.user.id, req.kind, consume=True, args=req.args)
        if req.kind in SLASH:
            await local_slash.invoke(self.cog.bot, it, actor, SLASH[req.kind], req.args)
            return None
        if req.kind in LOCAL_READS:
            from guild_directory import Directory, member_breakdown, page
            title = LOCAL_READS[req.kind][1]
            if req.kind == "member_profile":
                uid = req.args[0]
                if isinstance(uid, str) and uid.startswith("name:"):
                    from prime_ai_runtime import resolve_guild_entity
                    match = await resolve_guild_entity(guild, "member", query=uid[5:])
                    if match["status"] != "found":
                        raise Notice("ما قدرت أحدد عضو واحد بهذا الاسم. اكتب منشن العضو أو رقمه.")
                    uid = match["entity"].id
                return await agent_member.summary(self.db, guild, channel, actor, uid)
            if req.kind in ADMIN_READS:
                from cogs import admin_advanced as admin
                note = "" if guild.chunked else " · حسب الأعضاء المحمّلين فقط"
                if req.kind == "member_stats":
                    return title + note + "\n" + admin.member_stats_report(guild)
                if req.kind == "role_members":
                    role = guild.get_role(req.args[0])
                    if role is None:
                        raise Notice("الرتبة غير موجودة.")
                    members = admin.role_members_report(guild, role)
                    title += " · " + clean(role.name)
                elif req.kind == "bot_list":
                    members = admin.bot_list_report(guild)
                else:
                    members = admin.no_role_report(guild)
                lines = [f"{title} · {len(members)}{note}"]
                for member in members[:20]:
                    lines.append(f"{clean(member.display_name)[:60]} · `{member.id}`")
                if len(members) > 20:
                    lines.append("عرضت أول 20 عضوًا.")
                return "\n".join(lines)
            if req.kind == "member_count":
                return title + " · " + member_breakdown(guild)

            async def guard(interaction):
                if interaction.channel_id != channel.id:
                    return None
                try:
                    return await self.authorize(interaction.guild, interaction.channel, actor.id, req.kind)
                except (AccessDenied, Notice, discord.HTTPException):
                    return None

            body, index, last = page(guild, req.kind, actor=actor)
            view = Directory(guild.id, actor.id, req.kind, index, last, private=True, guard=guard)
            await it.followup.send(embed=discord.Embed(title=title, description=body), view=view,
                                   ephemeral=True, allowed_mentions=NONE)
            return None
        if req.kind in {"member_wallet", "profile_card"}:
            member = await guild.fetch_member(req.args[0])
            if member.guild.id != guild.id or member.id != req.args[0]:
                raise AccessDenied("member_changed")
            if req.kind == "member_wallet":
                return await self.report(guild, member, "wallet", member_label=clean(member.display_name))
            cog = self.cog.bot.get_cog("ProfileCommands")
            if not cog:
                raise Notice("بطاقات البروفايل متوقفة.")
            await cog._send_profile(guild=guild, target=member, requester_id=actor.id,
                                    send_method=lambda **kw: it.followup.send(ephemeral=True, **kw))
            return
        if req.kind == "bracket":
            from cogs.tournaments import _bracket_embed
            tournament_id, = req.args
            matches = await self.db.get_tournament_bracket(guild.id, tournament_id)
            if not matches:
                return "لا توجد شجرة مواجهات محفوظة لهذه البطولة في هذا السيرفر."
            embed = _bracket_embed(guild, f"بطولة {tournament_id}", matches, tournament_id=tournament_id)
            await it.followup.send(embed=embed, ephemeral=True, allowed_mentions=NONE)
            return None
        if req.kind == "review_application":
            return await agent_operations.review_application(it, actor, req.args[0])
        if req.kind in agent_operations.WRITES:
            return await agent_operations.execute(self, it, actor, req, snapshot)
        if req.kind in REPORTS:
            return await self.report(guild, actor, req.kind)
        if snapshot != await self.snapshot(guild, req):
            raise Notice("تغيّرت التفاصيل. أعد الطلب للمراجعة.")
        if req.kind == "game":
            games = self.cog.bot.get_cog("Games")
            if not games:
                raise Notice("نظام الألعاب غير متاح.")
            family, key, _, cap = snapshot
            origin = SimpleNamespace(guild=guild, channel=channel, author=actor)
            await games.launch_selected(origin, family, key, capacity=cap)
            return "مرّرت الطلب لنظام الألعاب. راجع نتيجة التشغيل في القناة."
        from cogs import community_events as events
        if req.kind == "award":
            event, winner = req.args
            await events.award_item(guild.id, event, winner, actor.id, snapshot)
            return f"تمت إضافة الجائزة لمخزون الفائز وإنهاء الفعالية #{event}."
        if req.kind != "event":
            raise AccessDenied()
        title, when, item = req.args[:3]
        description = f"جائزة لفائز واحد من متجر البروفايل · #{item} {clean(snapshot[0])}"
        desc, location, capacity = req.args[3:] or ("", "", 0)
        if desc:
            description = desc + "\n" + description
        row = await events.create_event(guild.id, title, description, when.isoformat(),
                                        location, capacity, actor.id, prize=(item, snapshot[0]))
        eid = row["id"]
        sent = None
        try:
            sent = await channel.send(embed=events.event_embed(row), view=events.EventRSVPView(eid),
                                      allowed_mentions=NONE)
            if not await events.attach_event_message(guild.id, eid, channel.id, sent.id):
                raise RuntimeError("event_attach_failed")
        except Exception:
            await events.cancel_event(guild.id, eid)
            if sent:
                await sent.edit(view=None, content="تم إلغاء الفعالية.")
            raise
        return f"نُشرت الفعالية #{eid}. بعد موعدها اكتب «سلم جائزة الفعالية {eid} @الفائز»."


class Review(discord.ui.View):
    def __init__(self, service, message, req, snapshot):
        super().__init__(timeout=120)
        self.binding = message.guild.id, message.channel.id, message.author.id
        self.service, self.req, self.snapshot = service, req, snapshot
        self.used = False
        if req.kind in slash_edits.WRITES:
            self.confirm.label = "مراجعة التعديل"
        elif SLASH.get(req.kind) in slash_phrases.ROUTES:
            if not slash_phrases.ROUTES[SLASH[req.kind]].write:
                self.confirm.label = "متابعة"
        elif req.kind in READS:
            self.confirm.label = "عرض التقرير"
            self.remove_item(self.cancel)

    async def respond(self, it, cancel=False):
        if self.used or (it.guild_id, it.channel_id, it.user.id) != self.binding:
            return await it.response.send_message("الطلب لصاحبه فقط أو انتهت صلاحيته.", ephemeral=True)
        self.used = True
        self.stop()
        path = SLASH.get(self.req.kind)
        if not cancel and path == "services application_form_create":
            from cogs.applications import ApplicationQuestionBuilderModal
            values = dict(self.req.args)
            modal = ApplicationQuestionBuilderModal(values["name"], values["description"],
                values["review_channel"], values.get("accepted_role"), values.get("cooldown_hours", 72))
            modal.p1_review = self
            return await it.response.send_modal(modal)
        if not cancel and self.req.kind in provision.SERVICES and self.req.kind not in READS:
            if self.req.kind in agent_aigon.WRITES:
                return await it.response.send_modal(VerifySlash(self, "تأكيد آيغون"))
            if self.req.kind in provision.agent_recovery.SERVICES:
                keyword = "استئناف" if self.req.kind == "plan_resume" else "تراجع"
                return await it.response.send_modal(VerifySlash(self, keyword))
            keyword = "سحب" if self.req.kind.startswith("undo_") else "إنشاء"
            if self.req.kind == "undo_rename":
                keyword = "استرجاع"
            if self.req.kind in provision.catalog_items.ACTIONS:
                keyword = f"{provision.catalog_items.ACTIONS[self.req.kind]} {self.req.args[0]}"
            if self.req.kind in provision.catalog_prices.ACTIONS:
                keyword = "تسعير " + str(self.req.args[0])
            return await it.response.send_modal(VerifySlash(self, keyword))
        if not cancel and self.req.kind in agent_applications.ACTIONS:
            keyword = f"{agent_applications.ACTIONS[self.req.kind]} {self.req.args[0]}"
            return await it.response.send_modal(VerifySlash(self, keyword))
        if not cancel and self.req.kind == "ticket_note":
            return await it.response.send_modal(VerifySlash(self, "ملاحظة"))
        if not cancel and self.req.kind in agent_tickets.MEMBER_ACTIONS:
            keyword = {"ticket_add": "إضافة", "ticket_remove": "إزالة", "ticket_assign": "تحويل"}[self.req.kind]
            return await it.response.send_modal(VerifySlash(self, keyword))
        if not cancel and self.req.kind == "close_ticket":
            return await it.response.send_modal(VerifySlash(self, "إغلاق"))
        if not cancel and path in slash_phrases.ROUTES and (
                self.req.kind in slash_edits.WRITES or slash_phrases.ROUTES[path].mode in {"admin", "owner"} or path == "services service_coupon"):
            return await it.response.send_modal(VerifySlash(self, path))
        await it.response.defer(thinking=True, ephemeral=True)
        await self.deliver(it, cancel)

    async def deliver(self, it, cancel=False, *, form=None):
        try:
            if form is not None:
                text = await self.service.execute(it, self.req, self.snapshot, form=form)
            else:
                text = "تم إلغاء الطلب." if cancel else await self.service.execute(it, self.req, self.snapshot)
        except Notice as exc:
            text = str(exc)
        except (AccessDenied, PermissionError, discord.Forbidden):
            text = "الصلاحيات الحالية لا تسمح بالطلب."
        except ValueError:
            text = ("تعذّر التحقق من حالة التذكرة أو إعدادات القسم." if self.req.kind in agent_tickets.ACTIONS
                    else "راجع حالة الطلب وإعدادات الخدمة قبل إعادة المحاولة.")
        except Exception:
            LOG.exception("P1 service action failed")
            text = "تعذّر تأكيد النتيجة. راجع حالة الخدمة قبل إعادة الطلب."
        if text is not None:  # Native handlers can send their own ephemeral result.
            await it.followup.send(text, ephemeral=True, allowed_mentions=NONE)
        try:
            if it.message is not None:
                await it.message.edit(view=None)
        except discord.HTTPException:
            pass

    @discord.ui.button(label="تأكيد", style=discord.ButtonStyle.primary)
    @mark_manual_response
    async def confirm(self, it, button):
        await self.respond(it)

    @discord.ui.button(label="إلغاء", style=discord.ButtonStyle.secondary)
    @mark_manual_response
    async def cancel(self, it, button):
        await self.respond(it, True)


class VerifySlash(discord.ui.Modal):
    """A private second step for destructive writes and coupon input."""
    _interaction_runtime_private_submit = True

    def __init__(self, review, path):
        super().__init__(title="مراجعة طلب A1", timeout=90)
        self.review = review
        self.path = path
        self.used = False
        self.coupon = path == "services service_coupon"
        label = "كود الخصم" if self.coupon else "للتأكيد اكتب " + path
        if review.req.kind == "undo_rename":
            previous = review.snapshot["step"]["arguments"]["name"]
            self.add_item(discord.ui.TextDisplay(f"استرجاع اسم القناة من `{review.snapshot['current']}` إلى `{previous}`"))
        if review.req.kind == "ticket_note":
            self.entry = discord.ui.TextInput(label="ملاحظة داخلية لفريق الدعم", style=discord.TextStyle.paragraph, max_length=1000)
        else:
            self.entry = discord.ui.TextInput(label=label, max_length=64)
        self.add_item(self.entry)

    async def on_submit(self, it):
        if not it.response.is_done():
            await it.response.defer(ephemeral=True, thinking=True)
        if self.used or self.review.binding != (it.guild_id, it.channel_id, it.user.id):
            return await it.followup.send("انتهت المراجعة أو الطلب يخص عضوًا آخر.", ephemeral=True)
        self.used = True
        value = self.entry.value.strip()
        if self.review.req.kind == "ticket_note" and value:
            return await self.review.deliver(it, form=value)
        if not value or (not self.coupon and value != self.path):
            return await it.followup.send("ألغيت الطلب لعدم تطابق التأكيد.", ephemeral=True)
        if self.coupon:
            req = self.review.req
            self.review.req = Request(req.kind, (*req.args, ("coupon", value)))
        try:
            await self.review.deliver(it)
        finally:
            if self.coupon:
                self.review.req = req
