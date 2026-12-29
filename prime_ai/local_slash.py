"""Closed set of local P1 phrases bound to Discord's registered command tree."""
import re
from dataclasses import dataclass
from types import SimpleNamespace

import discord

from server_command_access import administrator, can_use

from interaction_runtime import InteractionProxy
from .errors import AccessDenied
from . import slash_phrases, slash_targets
from .linked_commands import ensure_command_policy_binding


@dataclass(frozen=True)
class Route:
    cog: str
    labels: str
    service: str = ""
    argument: str = ""
    write: bool = False
    public_game: bool = False

    @property
    def title(self):
        return self.labels.split("|")[0]


TOOLS = "ToolsChannelsCog"
LIVE = {
    "mafia": ("Mafia", "مافيا"),
    "bank_heist": ("BankHeist", "سرقة البنك|سرقه البنك"),
    "blind_vaults": ("BlindVaults", "الخزائن|مزاد الخزائن"),
    "buckshot": ("Buckshot", "باكشوت"),
    "connect4_power": ("Connect4Power", "كونكت باور"),
    "musical_chairs": ("MusicalChairs", "الكراسي|كراسي"),
    "roulette_royale": ("RouletteRoyale", "روليت|الروليت"),
    "uno_visual": ("VisualUNO", "اونو"),
}
DUELS = {
    "xo": "اكس او|xo", "connect4": "كونكت فور|كونكت", "dice": "نرد|النرد",
    "rps": "حجر ورقة مقص|حجر ورقه مقص", "quiz": "اسئلة|اسئله",
    "memory": "ذاكرة|ذاكره", "word": "خمن الكلمة|خمن الكلمه",
    "ranked": "تحدي تنافسي|اكس او تنافسي",
}


def game(labels, argument="", *, public=True):
    return Route("Games", labels, "games", argument, public, public)


ROUTES = {
    "help": Route("Utilities", "دليل الاوامر|اوامر البوت|مساعدة إيجوس|مساعدة ايجوس|مساعدة برايم"),
    "status": Route("Utilities", "حالة البوت|حاله البوت|حالة إيجوس|حالة ايجوس|حالة برايم"),
    "tools ping": Route(TOOLS, "بنق البوت|البنق|بنج البوت|سرعة البوت"),
    "tools avatar": Route(TOOLS, "صورة العضو|صوره العضو|صورتي|افتار|افتاري|افاتار", argument="member"),
    "tools banner": Route(TOOLS, "بنر العضو|بانر|بنر|بنري|بانري", argument="member"),
    "tools whois": Route(TOOLS, "فحص الحساب|افحص حساب|فحص حسابي", argument="member"),
    "tools joinposition": Route(TOOLS, "ترتيب الانضمام|ترتيب انضمامي|ترتيب انضمام", argument="member"),
    "tools serverheader": Route(TOOLS, "بنر السيرفر|بانر السيرفر|غلاف السيرفر"),
    "tools emojis": Route(TOOLS, "ايموجيات السيرفر|ايموجي السيرفر|رموز السيرفر"),
    "tools rolemembers": Route(TOOLS, "حاملي الرتبة|حاملي الرتبه|حاملين رتبة", argument="role"),
    "tools color": Route(TOOLS, "تحليل لون|حلل لون|لون", argument="value"),
    "tools countdown": Route(TOOLS, "عد تنازلي|عداد تنازلي", argument="delay"),
    "tools enlarge_emoji": Route(TOOLS, "كبر الايموجي|كبر ايموجي", argument="emoji"),
    "tools encode": Route(TOOLS, "ترميز base64|رمز base64", argument="text"),
    "tools decode": Route(TOOLS, "فك ترميز base64|فك base64", argument="text"),
    "channels timestamp": Route(TOOLS, "توقيت ديسكورد|حول الوقت", argument="value"),
    "channels security_report": Route(TOOLS, "تقرير الامان|تقرير امان السيرفر|تقرير الحماية"),
    "channels mod_stats": Route(TOOLS, "احصائيات المشرف|احصائياتي كمشرف", argument="moderator"),
    "sanctions mutedlist": Route("SanctionsVoiceCog", "قائمة المكتومين|المكتومين|مين عليه ميوت"),
    "reports_pending": Route("CommunityReports", "البلاغات المفتوحة|البلاغات المعلقة|البلاغات المعلقه"),
    "report_view": Route("CommunityReports", "تفاصيل البلاغ|البلاغ|بلاغ", argument="report_id"),
    "reminders": Route("Community", "تذكيراتي|التذكيرات المعلقة|قائمة تذكيراتي"),
    "reminder_cancel": Route("Community", "الغ التذكير|الغي التذكير|الغاء التذكير", argument="reminder_id", write=True),
    "apply": Route("Applications", "فتح التقديمات|ابي اقدم|ابغي اقدم|دليل الخدمات", "applications"),
    "services application_history": Route("Applications", "سجل طلبي|رسائل طلبي|سجل تقديمي", "applications", "application_id"),
    "services service_search": Route("Applications", "ابحث عن خدمة|بحث الخدمات", "applications", "query"),
    "memory list": Route("AITools", "الذاكرة المشتركة|الذاكره المشتركه|قائمة الذكريات"),
    "memory search": Route("AITools", "ابحث في الذاكرة|ابحث في الذاكره", argument="query"),
    "memory history": Route("AITools", "سجل الذاكرة|سجل الذكرى|تاريخ الذاكرة", argument="memory_id"),
    "subscription list": Route("SubscriptionCommands", "قائمة الاشتراكات|الاشتراكات|اشتراكات العضو", argument="member"),
    "subscription stats": Route("SubscriptionCommands", "احصائيات الاشتراكات|احصاءات الاشتراكات"),
    "subscription history": Route("SubscriptionCommands", "سجل الاشتراك|تاريخ الاشتراك", argument="subscription_id"),
    "daily": Route("Economy", "استلم اليومية|استلم اليوميه|خذ المكافاة اليومية", "economy", write=True),
    "work": Route("Economy", "اشتغل|ابدا العمل", "economy", write=True),
    "deposit": Route("Economy", "اودع|ايداع|اودع في البنك", "economy", "amount", True),
    "withdraw": Route("Economy", "اسحب من البنك|سحب من البنك", "economy", "amount", True),
    "map_randomizer": Route("Tournaments", "قرعة الخرائط|اختار خريطة", "games", "maps_list"),
    "arcade": game("قائمة الاركيد|الاركيد|اركيد", public=False),
    "game party": game("العاب الروم|قائمة العاب الروم", public=False),
    "game shop": game("متجر الالعاب|سوق الالعاب", public=False),
    "game world": game("مواجهة عالمية|مواجهه عالميه", public=False),
    "game practice": game("تدريب ضد الكمبيوتر|وضع التدريب", public=False),
    "game smart": game("الغرفة الذكية|غرفة ذكية"),
    "game watch": game("شاهد المباراة|مشاهدة مباراة", "session_id", public=False),
    "game resume": game("استئناف المباراة|كمل المباراة", "session_id"),
    "game replay": game("اعد المباراة|اعادة المباراة", "session_id"),
    "game geo": game("جولة تخمين الدول|جوله تخمين الدول"),
    "game crystal": game("جولة كريستال|جوله كريستال"),
    "game party_stop": game("اوقف العاب الروم|وقف العاب الروم"),
    "game claim_mission": Route("Games", "استلم مكافاة المهمة|استلم جائزة المهمة", "games", "mission", True),
    **{path: Route(cog, "جولة " + "|جولة ".join(names.split("|")), "games", "", True, True)
       for path, (cog, names) in LIVE.items()},
    **{"game " + name: game(labels, "opponent") for name, labels in DUELS.items()},
}

ALL_ROUTES = {**ROUTES, **slash_phrases.ROUTES}

_PATTERNS = {
    "member": r"<@!?([0-9]{15,22})>", "moderator": r"<@!?([0-9]{15,22})>",
    "opponent": r"(?:ضد |مع )?<@!?([0-9]{15,22})>", "role": r"<@&([0-9]{15,22})>",
    "amount": r"([1-9][0-9]{0,8})(?: عملة| عمله)?",
    "session_id": r"#?([1-9][0-9]{0,17})", "subscription_id": r"#?([a-zA-Z0-9_-]{1,64})",
    "delay": r"([1-9][0-9]{0,3}[smhd])", "emoji": r"(<a?:[A-Za-z0-9_]+:[0-9]{15,22}>)",
    "mission": r"(المباريات|الانتصارات|match|win)",
    "maps_list": r"([\w -]{1,40}(?:[,،][\w -]{1,40}){1,15})",
}
_PREFIX = re.compile(r"^(?:(?:لو سمحت|ممكن) )?(?:(?:اعرض|ورني|وريني|عطني|هات|طلع|جيب|افتح|شغل|ابدا|العب|سوي|وش)(?: لي)? )?")
_ALIASES = {}
for _path, _route in ROUTES.items():
    for _label in [*_route.labels.split("|"), _path]:
        _alias = _label.replace("ى", "ي")
        _ALIASES[_alias] = _path
        if _alias.startswith("جولة "):
            _ALIASES["جوله " + _alias[5:]] = _path


def parse(prompt, normalize):
    """Consume a whole phrase. Preserve case and accents in literal payloads."""
    if len(prompt) > 700 or "\n" in prompt or "\r" in prompt:
        return None
    raw = prompt.strip()
    # Capture quoted data before Arabic normalization, including base64 case.
    quote = re.fullmatch(r'(.+?) (?:«([^»]+)»|"([^"]+)")', raw)
    text = normalize(quote[1] if quote else raw).strip(" ؟?!،.")
    for candidate in dict.fromkeys((text, _PREFIX.sub("", text, count=1))):
        parts = candidate.split()
        for size in range(min(5, len(parts)), 0, -1):
            path = _ALIASES.get(" ".join(parts[:size]))
            if not path:
                continue
            route = ALL_ROUTES[path]
            if route.write and (raw.endswith(("؟", "?")) or re.match(
                    r"^(?:وش|اعرض|ورني|وريني|طلع|هات|جيب|عطني) ", text)):
                continue
            arg = route.argument
            rest = " ".join(parts[size:])
            if path == "help" and quote and not rest:
                label = quote[2] or quote[3]
                if re.fullmatch(r"[\w -]{1,64}", label):
                    return path, (("category", label),)
            if arg in {"text", "query"}:
                if arg == "query" and not quote and re.fullmatch(r"[\w -]{2,100}", rest):
                    return path, ((arg, rest),)
                if quote and not rest:
                    literal = quote[2] or quote[3]
                    if len(literal) <= (100 if arg == "query" else 512):
                        return path, ((arg, literal),)
                continue
            if quote:
                continue
            if not rest and arg in {"", "member", "moderator"}:
                return path, ()
            if not arg or not rest:
                continue
            if path in {"game xo", "game ranked"}:
                if hit := re.fullmatch(_PATTERNS["opponent"] + r" (?:نمط|لعبة) ([\w ]+)", rest):
                    key = "mode" if path == "game xo" else "game_key"
                    mode = {"كلاسيك": "classic", "تكتيكي": "tactical", "كبير": "grand",
                            "السيرفر": "server"}.get(hit[2], hit[2])
                    if key == "game_key":
                        mode = next((game for game, labels in DUELS.items()
                                     if hit[2] in labels.split("|")), hit[2])
                    if mode in ({"classic", "tactical", "grand", "server"} if key == "mode" else DUELS.keys() - {"ranked"}):
                        return path, (("opponent", hit[1]), (key, mode))
            pattern = _PATTERNS.get(arg, r"(?:رقم )?#?([1-9][0-9]{0,8})")
            if arg == "delay":
                hit = re.fullmatch(r"([1-9][0-9]{0,3}) (ثانية|ثواني|ثوان|دقيقة|دقائق|دقايق|ساعة|ساعات|يوم|ايام)", rest)
                if hit:
                    rest = hit[1] + {"ث": "s", "د": "m", "س": "h", "ي": "d", "ا": "d"}[hit[2][0]]
            if arg == "value":
                pattern = r"(#?[0-9a-f]{6})" if path == "tools color" else r"([0-9]{9,10})"
            if arg in {"subscription_id", "emoji", "maps_list"}:
                rest = raw.split(maxsplit=len(normalize(raw).split()) - len(rest.split()))[-1]
            hit = re.fullmatch(pattern, rest)
            if not hit:
                continue
            value = hit[1]
            if arg == "mission":
                value = "match" if value in {"match", "المباريات"} else "win"
            elif arg == "maps_list":
                value = value.replace("،", ",")
            elif arg in {"amount", "report_id", "application_id", "reminder_id", "memory_id"}:
                value = int(value)
            return path, ((arg, value),)
    return None


def registered(bot, path):
    from routed_command_tree import MOVED_SLASH_PATHS

    route = ALL_ROUTES[path]
    path = MOVED_SLASH_PATHS.get(path, path)
    root, _, leaf = path.partition(" ")
    command = bot.tree.get_command(root)
    if leaf:
        if not isinstance(command, discord.app_commands.Group):
            raise AccessDenied("slash_group_unavailable")
        command = command.get_command(leaf)
    if (not isinstance(command, discord.app_commands.Command) or command.qualified_name != path
            or not command.binding or command.binding is not bot.get_cog(route.cog)):
        raise AccessDenied("slash_unavailable")
    return command


async def authorize(bot, guild, channel, actor, config, path, *, args=()):
    route = ALL_ROUTES[path]
    if route.service and not config.get("agent", {}).get(route.service, True):
        raise AccessDenied("service_disabled")
    if config.get("safety", {}).get("p1_paused"):
        raise AccessDenied("paused")
    command = registered(bot, path)
    route_mode = getattr(route, "mode", "")
    if not can_use(command, guild, actor) or (route_mode in {"admin", "owner"} and not administrator(guild, actor)):
        raise AccessDenied("administrator_required")
    if path in slash_phrases.ROUTES:
        slash_targets.authorize(guild, channel, actor, path, config)
    for key in dict.fromkeys((path.split()[-1], path)):
        await ensure_command_policy_binding(guild, actor, channel, key)
    if route.service == "games":
        from prime_games.game_catalog import game_entry
        key = path.split()[-1]
        if key == "party_ai":
            from prime_games.party_data import GAMES
            key = dict(args).get("game_key", "flag")
            if key not in GAMES:
                raise AccessDenied("invalid_game")
            family = "party"
        else:
            if key in {"ranked", "tournament_match"}:
                key = dict(args).get("game_key", "xo")
                if key not in DUELS or key == "ranked":
                    raise AccessDenied("invalid_game")
            family = ("live" if path in LIVE else "room" if key in DUELS or key == "crystal"
                      else "party" if key == "geo" else None)
        if family:
            if not (await game_entry(guild.id, family, key))["enabled"]:
                raise AccessDenied("game_disabled")
            for name in {"room": ("arcade", "game list"), "party": ("game party",)}.get(family, ()):
                await ensure_command_policy_binding(guild, actor, channel, name)


async def invoke(bot, it, actor, path, args, *, config=None, form=None, edit=False, attachment=None, reward_snapshot=None):
    """Run a reviewed callback once, after the requester's private button ACK."""
    command = registered(bot, path)
    route = ALL_ROUTES[path]
    if not can_use(command, it.guild, actor):
        raise AccessDenied("administrator_required")
    if path in slash_phrases.ROUTES:
        if config is None:
            raise AccessDenied("missing_policy")
        values = await slash_targets.resolve(command, it, actor, path, args, config, edit=edit)
    else:
        values = dict(args)
        for key in ("opponent", "member", "moderator"):
            if key in values:
                member = await it.guild.fetch_member(int(values[key]))
                if member.id != int(values[key]):
                    raise AccessDenied("member_changed")
                values[key] = member
        if "role" in values:
            role = it.guild.get_role(int(values["role"]))
            if role is None:
                raise AccessDenied("role_missing")
            values["role"] = role

    if path in {"game ranked", "game tournament_match"} and "game_key" in values:
        from prime_games.game_catalog import game_entry
        game_key = values["game_key"]
        if game_key not in DUELS or game_key == "ranked" or not (
                await game_entry(it.guild.id, "room", game_key))["enabled"]:
            raise AccessDenied("game_disabled")
        await ensure_command_policy_binding(it.guild, actor, it.channel, "game " + game_key)
        await ensure_command_policy_binding(it.guild, actor, it.channel, game_key)
    if attachment is not None:
        from .slash_edits import ATTACHMENTS
        values[ATTACHMENTS[path]] = attachment
    proxy = InteractionProxy(it, deferred=True)
    if path == "services application_form_create":
        if form is None:
            raise AccessDenied("missing_form")
        proxy.p1_submitted_form = form
    if path == "event_reward":
        if not reward_snapshot:
            raise AccessDenied("missing_reward_review")
        proxy.p1_reward_snapshot = reward_snapshot
    proxy.command = command
    proxy.user = actor
    proxy.permissions = it.channel.permissions_for(actor)
    proxy.app_permissions = it.channel.permissions_for(it.guild.me)
    proxy.namespace = SimpleNamespace(**values)
    utilities = bot.get_cog("Utilities")
    if not utilities:
        raise AccessDenied("policy_unavailable")
    if not await utilities.app_command_interceptor(proxy):
        return
    try:
        if not await command._check_can_run(proxy):
            raise AccessDenied("command_denied")
    except discord.app_commands.CheckFailure as exc:
        raise AccessDenied("command_denied") from exc
    # Complete the private ACK before a lobby's public follow-up. Discord
    # otherwise forces the first follow-up to inherit the ACK's visibility.
    if route.public_game:
        await it.edit_original_response(content="أمر اللعبة قيد المعالجة، راجع نتيجة التشغيل في القناة.")
    await command.callback(command.binding, proxy, **values)
