"""Provider-free P1 routing over the existing PRIME command and knowledge services."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime

import discord
import database
import prime_ai_control
import prime_ai_runtime
import prime_ai_service
import prime_ai_knowledge
from prime_p1_dialogue import checked_chat, conversation_reply
from prime_p1_local import LocalIntent, is_question, normalize, parse_local_intent, parse_taught_intent, parse_named_intent, parse_composite

log = logging.getLogger(__name__)
TTL = 120
MAX_PENDING = 1024
_PERMISSIONS = {"timeout": "moderate_members", "untimeout": "moderate_members",
                "clear": "manage_messages", "lockdown": "manage_channels",
                "warn": "kick_members", "kick": "kick_members", "ban": "ban_members",
                "jail": "manage_roles", "unjail": "manage_roles", "slowmode": "manage_channels",
                "vmute": "mute_members", "vunmute": "mute_members", "vkick": "move_members",
                "deafen": "deafen_members", "undeafen": "deafen_members",
                "give_role": "manage_roles", "take_role": "manage_roles"}
_VOICE_COMMANDS = {"vmute", "vunmute", "vkick", "deafen", "undeafen"}
_ROLE_COMMANDS = {"give_role", "take_role"}
_MEMBER_COMMANDS = {"timeout", "untimeout", "warn", "kick", "ban", "jail", "unjail"} | _VOICE_COMMANDS | _ROLE_COMMANDS
_SANCTION_LABELS = {"warn": "تحذير", "kick": "طرد", "ban": "حظر دون حذف رسائل سابقة",
                    "jail": "سجن عام", "unjail": "فك السجن واسترجاع الرتب",
                    "vmute": "كتم الميكروفون", "vunmute": "فك كتم الميكروفون", "vkick": "فصل صوتي",
                    "deafen": "منع السماع", "undeafen": "استعادة السماع"}
_LINK = re.compile(r"https://(?:www\.)?discord(?:app)?\.com/channels/(\d{15,22})/(\d{15,22})(?:/(\d{15,22}))?/?")
_TOPICS = {
    "application_status": ("حالة طلبي", "حالة تقديمي", "وش صار بتقديمي", "وش صار بطلبي", "طلبي للتقديم"),
    "rules": ("قوانين", "القوانين", "قواعد", "القواعد", "نظام السيرفر"),
    "tickets": ("تكت", "تذكرة", "تذاكر", "الدعم"),
    "applications": ("اقدم", "التقديم", "تقديم", "طلبات الانضمام"),
    "events": ("فعالية", "فعاليات", "الفعاليات", "مسابقة", "مسابقات"),
    "games": ("العاب", "الالعاب", "لعبة"),
    "ranks": ("رتب", "رتبة", "الرتب", "صلاحيات"),
    "levels": ("لفل", "مستوى", "المستويات"),
    "store": ("متجر", "المتجر"),
}
_TOPIC_SEARCH = {"rules": "قوانين", "tickets": "تذاكر", "applications": "تقديم", "events": "فعاليات",
                 "games": "العاب", "ranks": "رتب", "levels": "مستويات", "store": "متجر"}


def topic_for(prompt: str) -> str | None:
    value = normalize(prompt)
    for topic, terms in _TOPICS.items():
        if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", value) for term in terms):
            return topic
    return None


@dataclass(frozen=True)
class Pending:
    plan: LocalIntent
    expires: float
    prompt_id: int


class SessionStore:
    """Only structured clarification state; no chat history or member profiles."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.items = {}

    def get(self, key):
        item = self.items.get(key)
        if item and item.expires > self.clock():
            return item
        self.items.pop(key, None)
        return None

    def put(self, key, plan, prompt_id):
        for old in list(self.items):
            self.get(old)
        if len(self.items) >= MAX_PENDING:
            self.items.pop(next(iter(self.items)))
        self.items[key] = Pending(plan, self.clock() + TTL, prompt_id)

    def pop(self, key):
        self.items.pop(key, None)


def continuation(plan: LocalIntent, prompt: str) -> LocalIntent:
    """Only accept complete slot values; never concatenate arbitrary conversation."""
    if is_question(prompt) or "\n" in prompt or "\r" in prompt or len(prompt) > 80:
        return LocalIntent("unmatched")
    value = normalize(prompt)
    if value in {"الغاء", "الغ الطلب", "الغي", "الغي الطلب", "لا", "cancel", "وقف الطلب"}:
        return LocalIntent("blocked", question="ألغيت الطلب.")
    # Conversational corrections can fill a missing slot, but cannot change
    # the selected action/target or silently confirm a proposal.
    slot = re.sub(r"^(?:طيب\s+)?(?:خله|خلها|خليها|خلي|قصدي|اقصد|لا قصدي)\s+", "", value)
    if plan.command == "clear":
        return parse_local_intent("نظف " + slot, addressed=True)
    if plan.command == "timeout" and plan.arguments:
        return parse_local_intent("تايم " + plan.arguments + " " + slot, addressed=True)
    if plan.command in {"timeout", "untimeout"} and re.fullmatch(r"<@!?\d{15,22}>|\d{15,22}", value):
        return parse_local_intent(("تايم " if plan.command == "timeout" else "عيش ") + value, addressed=True)
    return LocalIntent("clarify", question="أعد كتابة الطلب كاملاً وحدد الهدف بوضوح.")


class FreshMessage:
    """Use live actor/channel with the existing shortcut interaction adapter."""
    def __init__(self, original, actor, channel, target=None):
        self.original = original
        self.author = actor
        self.channel = channel
        self.guild = channel.guild
        self.reference = None
        self.mentions = [target] if target is not None else []

    def __getattr__(self, key):
        return getattr(self.original, key)


async def _visible_channel(guild, actor, channel_id):
    """Resolve a live channel and fail closed on missing or private sources."""
    try:
        channel = await guild.fetch_channel(int(channel_id))
    except (discord.HTTPException, ValueError, TypeError):
        return None
    # Thread membership has distinct privacy semantics. Do not expose threads
    # until explicit membership authorization is implemented.
    if not isinstance(channel, discord.TextChannel) or channel.guild.id != guild.id:
        return None
    permissions = channel.permissions_for(actor)
    if not permissions.view_channel or not permissions.read_message_history:
        return None
    return channel


async def _live_message(guild, actor, channel_id, message_id):
    channel = await _visible_channel(guild, actor, channel_id)
    if channel is None:
        return None
    try:
        return await channel.fetch_message(int(message_id))
    except (discord.HTTPException, ValueError, TypeError):
        return None


async def knowledge_answer(guild, actor, prompt, *, fuzzy=False):
    """Return only live, authorized sources. Never forward stored private text."""
    from prime_p1_services import service_intent, service_answer
    service = service_intent(prompt)
    if service:
        return await service_answer(guild, actor, service, _visible_channel)
    topic = topic_for(prompt)
    if topic == "application_status":
        from community_applications_store import list_community_applications
        rows = await list_community_applications(guild.id, "all", limit=5, user_id=actor.id)
        states = {"pending": "قيد المراجعة", "reviewing": "تحت التقييم", "approved": "مقبول", "rejected": "مرفوض"}
        lines = []
        for row in rows:
            # Independently verify scope, even though the DB query is scoped.
            if str(row.get("user_id")) != str(actor.id):
                continue
            title = discord.utils.escape_markdown(str(row.get("form_name") or "طلب خدمة")[:100])
            status = "ملغى" if row.get("cancelled_at") else states.get(row.get("status"), "غير مؤكدة")
            lines.append(f"- {title}: {status}")
        return "آخر طلباتك في هذا السيرفر:\n" + "\n".join(lines) if lines else "لا توجد طلبات مؤكدة باسمك في هذا السيرفر."
    if topic == "rules":
        settings = (await database.get_guild_settings(guild.id)).get("settings", {})
        channel = await _visible_channel(guild, actor, settings.get("rules_channel_id"))
        if channel:
            return f"قوانين السيرفر: {channel.mention}\nhttps://discord.com/channels/{guild.id}/{channel.id}"
    elif topic == "tickets":
        for loader in (database.get_ticket_config, database.get_ticket_dropdown_config):
            config = await loader(guild.id)
            if not config or not config.get("channel_id") or not config.get("message_id"):
                continue
            message = await _live_message(guild, actor, config["channel_id"], config["message_id"])
            if message:
                return f"تقدر تفتح تذكرة من لوحة الدعم هنا:\n{message.jump_url}"
    elif topic == "events":
        from cogs.community_events import list_events
        for event in await list_events(guild.id, limit=10):
            if not event.get("channel_id") or not event.get("message_id"):
                continue
            message = await _live_message(guild, actor, event["channel_id"], event["message_id"])
            if message:
                try:
                    stamp = int(datetime.fromisoformat(event["starts_at"]).timestamp())
                except (ValueError, TypeError, KeyError):
                    continue
                title = discord.utils.escape_markdown(str(event["title"])[:100])
                return f"أقرب فعالية متاحة لك: **{title}**\n<t:{stamp}:F>\n{message.jump_url}"
    elif topic == "applications":
        # The application command is a public entry point; it performs its own
        # eligibility checks and does not disclose hidden forms or reviews.
        return "للتقديم وطلب الخدمات استخدم أمر /apply داخل السيرفر؛ ستظهر لك الخيارات المتاحة وفق صلاحياتك."
    # Existing dashboard sources are approved by a manager, but the legacy
    # schema has no per-user ACL. Only trust live Discord message links with
    # same-guild permission checks, never copied text or external URLs.
    candidates = []
    live_messages = {}
    # Filter permissions BEFORE ranking, and rank only live, authorized text.
    # Bound remote fetches per question; administrators can narrow sources by title.
    sources = await prime_ai_knowledge.list_sources(guild.id)
    # Managers can teach exact questions using the existing source title field.
    # Exact aliases (separated by |) take precedence, never execute commands.
    exact = [item for item in sources if any(normalize(alias) == normalize(prompt)
             for alias in str(item.get("title", "")).split("|") if alias.strip())]
    if not topic and not exact:
        if not fuzzy:
            return None
        from prime_p1_search import title_candidates
        selected = title_candidates(prompt, sources)
        if not selected:
            return None
    else:
        selected = exact if exact else sources
    for item in selected[:12]:
        if not item.get("enabled"):
            continue
        match = _LINK.fullmatch(str(item.get("source_url") or ""))
        if not match or int(match[1]) != guild.id or not match[3]:
            continue
        message = await _live_message(guild, actor, match[2], match[3])
        if message is None or not message.content.strip():
            continue
        candidates.append({"source_id": item["source_id"], "title": item["title"],
                           "source_url": message.jump_url, "content": message.content, "enabled": True})
        live_messages[item["source_id"]] = message
    if exact:
        # More than one active, authorized source for an exact question is
        # ambiguous. Do not silently choose one conflicting answer.
        if len(candidates) > 1:
            return "وجدت أكثر من مصدر معتمد لهذا السؤال؛ يلزم أن تراجع الإدارة التعارض."
        ranked = candidates
    else:
        if topic:
            ranked = prime_ai_knowledge.rank_sources(_TOPIC_SEARCH[topic], candidates, limit=4)
        else:
            from prime_p1_search import rank_live
            ranked = rank_live(prompt, candidates)
    for item in ranked:
        message = live_messages[item["source_id"]]
        # Recheck the source permissions and current content immediately before delivery.
        current_actor = await guild.fetch_member(actor.id)
        message = await _live_message(guild, current_actor, message.channel.id, message.id)
        if not message or not message.content.strip():
            continue
        excerpt = discord.utils.escape_markdown(message.content.strip()[:1000])
        return f"من المصدر المعتمد:\n{excerpt}\n\n{message.jump_url}"
    return "ما عندي معلومة مؤكدة ومتاحة لك عن هذا الموضوع حالياً."


class ConfirmView(discord.ui.View):
    def __init__(self, router, original, plan):
        super().__init__(timeout=TTL)
        self.router, self.original, self.plan = router, original, plan
        self.used = False
        self.deadline = time.monotonic() + TTL
        self.message = None

    async def interaction_check(self, interaction):
        if interaction.user.id != self.original.author.id:
            await interaction.response.send_message("التأكيد لصاحب الطلب فقط.", ephemeral=True)
            return False
        if self.used or time.monotonic() >= self.deadline:
            await interaction.response.send_message("انتهت صلاحية الطلب.", ephemeral=True)
            return False
        if interaction.guild_id != self.original.guild.id or interaction.channel_id != self.original.channel.id:
            await interaction.response.send_message("هذا الطلب مرتبط بقناته الأصلية.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="تأكيد", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        # Claim before the first await. A duplicate click cannot execute twice.
        if self.used or time.monotonic() >= self.deadline:
            return await interaction.response.send_message("الطلب معالج أو منتهي مسبقاً.", ephemeral=True)
        self.used = True
        self.stop()
        await interaction.response.edit_message(view=None)
        if isinstance(self.plan, tuple):
            await self.router.execute_batch(self.original, self.plan)
        else:
            await self.router.execute(self.original, self.plan)

    @discord.ui.button(label="إلغاء", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if self.used or time.monotonic() >= self.deadline:
            return await interaction.response.send_message("الطلب معالج أو منتهي مسبقاً.", ephemeral=True)
        self.used = True
        self.stop()
        await interaction.response.edit_message(content="ألغيت الطلب.", view=None)

    async def on_timeout(self):
        self.used = True
        if self.message is not None:
            try:
                await self.message.edit(content="انتهت مهلة التأكيد؛ لم يُنفّذ الإجراء.", view=None)
            except discord.HTTPException:
                pass


def denial_message(error, command):
    """Explain only known policy reasons, never expose raw Discord exceptions."""
    if isinstance(error, prime_ai_runtime.AccessDenied):
        code = str(error)
        reasons = {
            "action_engine_disabled": "محرك الإجراءات متوقف من إعدادات الذكاء الاصطناعي.",
            "action_disabled": "هذا الإجراء غير مفعّل في الداشبورد > الذكاء الاصطناعي > الإجراءات.",
            "required_safety_protection": "ضوابط الحماية المطلوبة غير مفعلة.",
            "global_access_denied": "سياسة الوصول لا تسمح بالطلب.",
            "management_role_denied": "رتبتك لا تسمح بهذا الإجراء وفق سياسة الإدارة.",
            "management_policy_unavailable": "تعذر التحقق من سياسة الإدارة.",
            "action_role_denied": "رتبتك غير مسموحة لهذا الإجراء في إعدادات P1.",
            "minimum_role_denied": "رتبتك أقل من الحد المطلوب لهذا الإجراء.",
            "minimum_role_not_found": "الرتبة المحددة في سياسة الإجراء لم تعد موجودة.",
            "target_channel_blocked": "القناة محظورة في إعدادات الوصول.",
            "target_channel_not_allowed": "القناة ليست ضمن القنوات المسموحة.",
            "action_channel_denied": "الإجراء غير مسموح في هذه القناة.",
            "member_hierarchy_denied": "ترتيب الرتب يمنع الإجراء.",
            "role_hierarchy_denied": "ترتيب الرتبة يمنع الإجراء.",
            "server_owner_protected": "مالك السيرفر محمي من الإجراء.",
            "bot_member_unavailable": "تعذر التحقق من حساب البوت.",
        }
        permissions = {"manage_channels": "إدارة القنوات", "manage_roles": "إدارة الرتب",
                       "moderate_members": "إسكات الأعضاء", "manage_messages": "إدارة الرسائل",
                       "kick_members": "طرد الأعضاء", "ban_members": "حظر الأعضاء"}
        for prefix, who in (("requester_missing_", "أنت لا تملك"), ("bot_missing_", "البوت لا يملك")):
            if code.startswith(prefix):
                name = permissions.get(code[len(prefix):])
                if name:
                    return who + " صلاحية " + name + "."
        return reasons.get(code, "سياسة الإدارة أو صلاحيات السيرفر لا تسمح بهذا الإجراء.")
    if isinstance(error, prime_ai_runtime.InvalidToolPlan):
        return "تعذر التحقق من الهدف أو صيغة الإجراء؛ حدد الهدف بوضوح."
    if isinstance(error, PermissionError):
        return str(error) or "سياسة السيرفر تمنع الإجراء."
    return "تعذر التحقق من الصلاحيات أو الهدف عبر Discord."


class P1Router:
    def __init__(self, bot):
        self.bot = bot
        self.sessions = SessionStore()
        self.read_context = SessionStore()
        self.action_context = SessionStore()
        from prime_p1_conversation import ChatContext
        self.chat_context = ChatContext()

    @staticmethod
    def key(message):
        return (message.guild.id, message.channel.id, message.author.id)

    async def reply(self, message, text, **kwargs):
        return await message.reply(text, mention_author=False,
                                   allowed_mentions=discord.AllowedMentions.none(), **kwargs)

    async def _authorize(self, message, plan):
        guild = message.guild
        actor = await guild.fetch_member(message.author.id)
        channel = await guild.fetch_channel(message.channel.id)
        settings = await prime_ai_service.get_settings(guild.id)
        config = (await prime_ai_control.get_control_settings(guild.id))["config"]
        if (not settings["enabled"] or not config.get("natural_commands", {}).get("enabled", True)
                or not config.get("natural_commands", {}).get("local_enabled", True)
                or not prime_ai_runtime.talk_channel_allows(config, channel.id)
                or not prime_ai_runtime.access_allowed(config, actor, channel)[0]
                or (settings["allowed_channel_ids"] and str(channel.id) not in settings["allowed_channel_ids"])):
            raise PermissionError("سياسة الوصول لا تسمح بالطلب.")
        if not isinstance(channel, discord.TextChannel):
            raise PermissionError("هذا الإجراء متاح في القنوات النصية العادية فقط.")
        if not config.get("safety", {}).get("enabled", False):
            raise PermissionError("محرك الإجراءات متوقف.")
        if not config.get("safety", {}).get("prompt_injection_protection", True) or not config.get("safety", {}).get("mass_action_protection", True):
            raise PermissionError("ضوابط الحماية المطلوبة غير مفعلة.")
        if plan.command in _VOICE_COMMANDS | _ROLE_COMMANDS | {"slowmode"} and not config.get("natural_commands", {}).get("local_extended_actions", False):
            raise PermissionError("الإجراءات الإضافية متوقفة.")
        if config.get("safety", {}).get("dry_run", False):
            raise PermissionError("وضع المعاينة مفعّل؛ لم ينفّذ أي إجراء.")
        permission = _PERMISSIONS[plan.command]
        me = await guild.fetch_member(self.bot.user.id)
        for member, who in ((actor, "أنت"), (me, "البوت")):
            if not getattr(channel.permissions_for(member), permission, False):
                label = {"manage_channels": "إدارة القنوات", "manage_roles": "إدارة الرتب",
                         "moderate_members": "إسكات الأعضاء", "manage_messages": "إدارة الرسائل",
                         "kick_members": "طرد الأعضاء", "ban_members": "حظر الأعضاء",
                         "mute_members": "كتم الصوت", "move_members": "نقل الأعضاء",
                         "deafen_members": "منع السماع"}.get(permission, permission)
                raise PermissionError(f"{who} لا يملك صلاحية {label} في هذه القناة.")
        if plan.command == "clear" and not channel.permissions_for(me).read_message_history:
            raise PermissionError("البوت لا يملك صلاحية قراءة سجل الرسائل.")
        target = None
        resolved_role = None
        if plan.command in _MEMBER_COMMANDS:
            target = await guild.fetch_member(int(plan.arguments.split()[0]))
            if target.bot:
                raise PermissionError("لا يمكن تطبيق هذا الإجراء الذكي على حساب بوت.")
            if target.id in {actor.id, guild.owner_id}:
                raise PermissionError("لا يمكن تطبيق الإجراء على نفسك أو مالك السيرفر.")
            if target.guild_permissions.administrator:
                raise PermissionError("الحساب المستهدف يملك صلاحية Administrator؛ لا يسمح P1 بمعاقبته.")
            if ((actor.id != guild.owner_id and target.top_role >= actor.top_role)
                    or target.top_role >= me.top_role):
                raise PermissionError("الرتبة المستهدفة مساوية أو أعلى من رتبتك أو رتبة البوت.")
            if plan.command in {"timeout", "untimeout"}:
                minutes = int(plan.arguments.split()[1]) if plan.command == "timeout" else 1
                if minutes > 10080:
                    raise PermissionError("الحد الأعلى للأوامر الذكية سبعة أيام وفق سياسة PRIME AI؛ استخدم السلاش للمدة الأطول.")
                step = {"tool": "timeout_member", "arguments": {"user_id": str(target.id), "minutes": minutes}}
                await prime_ai_runtime.validate_action_policy(self.bot, guild, actor, channel, step, config)
            elif plan.command in {"kick", "ban"}:
                step = {"tool": plan.command + "_member", "arguments": {"user_id": str(target.id)}}
                await prime_ai_runtime.validate_action_policy(self.bot, guild, actor, channel, step, config)
            elif plan.command in _ROLE_COMMANDS:
                role_id = int(plan.arguments.split()[1])
                step = {"tool": "assign_role" if plan.command == "give_role" else "remove_role",
                        "arguments": {"user_id": str(target.id), "role_id": str(role_id)}}
                await prime_ai_runtime.validate_action_policy(self.bot, guild, actor, channel, step, config)
                resolved_role = next((role for role in await guild.fetch_roles() if role.id == role_id), None)
                if (resolved_role is None or resolved_role.managed or resolved_role.is_default()
                        or resolved_role >= me.top_role
                        or (actor.id != guild.owner_id and resolved_role >= actor.top_role)):
                    raise PermissionError("ترتيب الرتبة يمنع الإجراء.")
                # Natural-language granting is limited to non-administrative roles.
                if plan.command == "give_role" and any(getattr(resolved_role.permissions, flag, False) for flag in
                        ("administrator", "manage_guild", "manage_roles", "manage_channels", "ban_members",
                         "kick_members", "moderate_members", "manage_webhooks", "manage_messages", "manage_threads",
                         "mention_everyone", "view_audit_log")):
                    raise PermissionError("استخدم أمر الإدارة الأصلي للرتب الحساسة.")
            elif plan.command == "warn":
                # The native warning command can automatically timeout after three warnings.
                # Require that capability to be allowed before handing off to the native command.
                await prime_ai_runtime.validate_action_policy(self.bot, guild, actor, channel,
                    {"tool": "timeout_member", "arguments": {"user_id": str(target.id), "minutes": 60}}, config)
            elif plan.command in _VOICE_COMMANDS:
                voice = getattr(target, "voice", None)
                cached_voice = getattr(guild.get_member(target.id), "voice", None)
                voice = voice or cached_voice
                if not voice or not voice.channel:
                    raise PermissionError("العضو ليس متصلاً بقناة صوتية.")
                voice_channel = await guild.fetch_channel(voice.channel.id)
                if getattr(getattr(voice_channel, "guild", None), "id", None) != guild.id:
                    raise PermissionError("القناة الصوتية غير متاحة.")
                for member in (actor, me):
                    perms = voice_channel.permissions_for(member)
                    if not perms.view_channel or not getattr(perms, permission, False):
                        raise PermissionError("صلاحيات القناة الصوتية لا تسمح بالإجراء.")
            elif plan.command in {"jail", "unjail"}:
                if not actor.guild_permissions.administrator or not me.guild_permissions.manage_channels:
                    raise PermissionError("السجن يتطلب إدارة السيرفر وصلاحيات العزل للبوت.")
            # Warning and jail still go through native management and command
            # checks, including server-defined rank/channel controls.
        elif plan.command == "lockdown":
            step = {"tool": "set_channel_mode", "arguments": {"channel_id": str(channel.id),
                    "mode": "read_only" if plan.arguments == "true" else "open"}}
            await prime_ai_runtime.validate_action_policy(self.bot, guild, actor, channel, step, config)
        utilities = self.bot.get_cog("Utilities")
        if utilities is None:
            raise PermissionError("محرك أوامر PRIME غير متاح.")
        await utilities._load_command_controls(guild.id)
        command = utilities._registered_command(plan.command)
        if command is None or not hasattr(command, "_check_can_run"):
            raise PermissionError("الأمر المطلوب غير متاح.")
        fresh = FreshMessage(message, actor, channel, target)
        fresh.p1_resolved_role = resolved_role
        return utilities, fresh, target

    async def execute(self, message, plan):
        try:
            utilities, fresh, target = await self._authorize(message, plan)
        except (PermissionError, discord.HTTPException, prime_ai_runtime.AccessDenied, prime_ai_runtime.InvalidToolPlan) as error:
            await self.reply(message, "لم يُنفّذ الإجراء: " + denial_message(error, plan.command))
            return False
        except Exception:
            log.exception("P1 authorization failed")
            await self.reply(message, "تعذر التحقق من الطلب؛ لم يُنفّذ الإجراء.")
            return False
        try:
            # Exactly the same command checks, callback, receipts and logs as Slash.
            if plan.command == "clear":
                return await utilities._execute_alias_command(fresh, plan.command, plan.arguments,
                                                              resolved_member=target, purge_before=message.id)
            if plan.command in _ROLE_COMMANDS:
                return await utilities._execute_alias_command(fresh, plan.command, plan.arguments,
                    resolved_member=target, resolved_role=fresh.p1_resolved_role)
            succeeded = await utilities._execute_alias_command(fresh, plan.command, plan.arguments, resolved_member=target)
            if succeeded and plan.command == "timeout":
                self.action_context.put(self.key(message), plan, message.id)
            return succeeded
        except Exception:
            log.exception("P1 command dispatch failed; no retry")
            await self.reply(message, "تعذر تأكيد نتيجة الإجراء؛ راجع السجل قبل إعادة المحاولة.")
            return False

    async def authorize_batch(self, message, plans):
        config = (await prime_ai_control.get_control_settings(message.guild.id))["config"]
        if not config.get("natural_commands", {}).get("local_composite", False):
            raise PermissionError("الأوامر المركبة متوقفة.")
        if len(plans) != 2 or len(plans) > int(config.get("safety", {}).get("max_action_count", 1)):
            raise PermissionError("عدد الإجراءات المركبة غير مسموح.")
        for plan in plans:
            await self._authorize(message, plan)

    async def execute_batch(self, message, plans):
        try:
            await self.authorize_batch(message, plans)
        except Exception:
            await self.reply(message, "تعذر التحقق من المجموعة؛ لم يبدأ تنفيذها.")
            return
        completed = 0
        for plan in plans:
            # Recheck the composite toggle and permission before every step.
            try:
                current = (await prime_ai_control.get_control_settings(message.guild.id))["config"]
                allowed = current.get("natural_commands", {}).get("local_composite", False)
            except Exception:
                allowed = False
            if not allowed or not await self.execute(message, plan):
                await message.channel.send(f"توقفت المجموعة بعد {completed} خطوة مؤكدة. لا يوجد تراجع تلقائي.",
                                           allowed_mentions=discord.AllowedMentions.none())
                return
            completed += 1
        await message.channel.send("اكتملت خطوتا المجموعة. راجع إيصالات الأوامر للنتائج.",
                                   allowed_mentions=discord.AllowedMentions.none())

    def accepts_followup(self, message, prompt):
        pending = self.sessions.get(self.key(message))
        if not pending or is_question(prompt) or len(prompt) > 80 or "\n" in prompt:
            return False
        # A bare follow-up must be a complete slot value, not another command
        # or general conversation. Explicit replies may ask for clarification.
        parsed = continuation(pending.plan, prompt)
        return parsed.status == "ready" or normalize(prompt) in {"الغاء", "الغ الطلب", "الغي", "الغي الطلب", "cancel", "وقف الطلب"}

    async def handle(self, message, prompt, *, addressed, explicit_p1, referenced, local_settings=None):
        started = time.monotonic()
        key = self.key(message)
        pending = self.sessions.get(key)
        reply_id = getattr(referenced, "id", None)
        is_followup = bool(pending and not is_question(prompt) and (reply_id == pending.prompt_id
                                       or self.accepts_followup(message, prompt)))
        if not addressed and not is_followup:
            return False
        direct_reply = conversation_reply(prompt) if addressed else None
        extra_aliases = ""
        if explicit_p1 and addressed and not is_followup and not direct_reply:
            community = getattr(self.bot, "get_cog", lambda name: None)("CommunityOS")
            if community is not None and hasattr(community, "prompt"):
                response = await community.prompt(message, prompt.strip())
                if response is True:
                    return True
                if isinstance(response, str):
                    extra_aliases = response
        # Local conversational mode also handles direct mentions and replies,
        # but never ambient chat. Existing external mode remains opt-in separately.
        local_conversation = bool(addressed and (local_settings or {}).get("local_neural", False)
                                  and not getattr(message, "attachments", None)
                                  and not getattr(message, "stickers", None))
        member_id = None
        if not prompt.strip():
            if not explicit_p1:
                return False
            plan = LocalIntent("unmatched")
        else:
            replied = getattr(referenced, "author", None)
            member_id = str(replied.id) if replied and not replied.bot and getattr(replied, "guild", None) == message.guild else None
            aliases = (local_settings or {}).get("local_aliases", "") if explicit_p1 else ""
            if extra_aliases:
                from prime_p1_local import validate_local_aliases
                merged = (aliases + "\n" + extra_aliases).strip()
                try:
                    validate_local_aliases(merged)
                except ValueError:
                    pass  # Original P1 settings take precedence on conflict.
                else:
                    aliases = merged
            members = getattr(message.guild, "members", ())
            if explicit_p1 and getattr(message.guild, "chunked", False) and len(members) <= 5000:
                plan = parse_named_intent(prompt, members, reply_id=member_id, aliases=aliases)
            else:
                plan = parse_taught_intent(prompt, addressed=True, reply_id=member_id, aliases=aliases)
        batch = parse_composite(prompt, addressed=explicit_p1)
        reminder = None
        if explicit_p1:
            from prime_p1_reminders import parse_reminder
            reminder = parse_reminder(prompt)
        if reminder is not None:
            batch = None
            plan = LocalIntent("reminder")
        elif batch is not None:
            plan = LocalIntent("composite")
        if is_followup and plan.status == "unmatched":
            self.sessions.pop(key)
            plan = continuation(pending.plan, prompt)
        local_question = topic_for(prompt) is not None and bool(
            re.search(r"^(?:وين|اين|كيف|متى|وش|ايش|ما|هل|كم|ماهي|ما هي)(?:\s|$)", normalize(prompt))
            or prompt.rstrip().endswith(("؟", "?"))
        )
        from prime_p1_services import service_intent, entry_command, contextual_query, game_request
        previous_read = self.read_context.get(key)
        contextual = contextual_query(prompt, previous_read.plan.arguments if previous_read else None) if explicit_p1 else None
        if contextual and batch is None and reminder is None:
            prompt = contextual
            plan = LocalIntent("unmatched")
            local_question = True
        entry = entry_command(prompt) if explicit_p1 and not contextual else None
        game_name = game_request(prompt) if explicit_p1 and not contextual and not entry else None
        repeat = re.fullmatch(r"(?:سو|سوي|طبق)\s+(?:له\s+)?نفس\s+(?:الشي|الشيء|العقوبة|الكتم)(?:\s+(<@!?\d{15,22}>))?", normalize(prompt)) if explicit_p1 and not is_question(prompt) else None
        if repeat:
            prior = self.action_context.get(key)
            replied = getattr(referenced, "author", None)
            replied_id = str(replied.id) if replied and not replied.bot and getattr(replied, "guild", None) == message.guild else None
            explicit_id = re.sub(r"\D", "", repeat[1]) if repeat[1] else None
            target_id = explicit_id or replied_id
            if not prior or not target_id or (explicit_id and replied_id and explicit_id != replied_id):
                plan = LocalIntent("clarify", question="حدد العضو بمنشن أو رد على رسالته. تكرار الكتم يحتاج إجراءً سابقاً ناجحاً خلال دقيقتين.")
            else:
                plan = parse_local_intent("تايم " + target_id + " " + prior.plan.arguments.split()[-1] + "m", addressed=True)
        from prime_p1_preferences import parse_preference
        preference = parse_preference(prompt) if explicit_p1 else None
        if preference:
            plan = LocalIntent("preference")
        elif entry or game_name:
            plan = LocalIntent("entry")
        elif service_intent(prompt) and addressed and not repeat:
            plan = LocalIntent("unmatched")
            local_question = True
        if local_question and plan.status not in {"ready", "composite", "reminder", "entry", "preference"} and not is_followup:
            plan = LocalIntent("unmatched")
        # Do not let a question shaped like an action fall through to another
        # shortcut handler when neural chat is disabled. Never execute this probe.
        if addressed and is_question(prompt) and not direct_reply and not local_question and not reminder:
            probe = normalize(prompt)
            candidate = parse_taught_intent(probe, addressed=True, aliases=aliases)
            if (candidate.command or entry_command(probe) or game_request(probe)
                    or parse_preference(probe) or parse_reminder(probe)
                    or parse_composite(probe, addressed=True)
                    or re.fullmatch(r"(?:سو|سوي|طبق) (?:له )?نفس .+", probe)):
                direct_reply = "فهمت إنك تسأل، وما غيّرت شيء. إذا تبي شرح الأمر، اكتب «كيف» واسم الأمر."
        if plan.status == "unmatched" and not explicit_p1 and not local_question and not local_conversation and not direct_reply:
            return False
        utilities = self.bot.get_cog("Utilities")
        if utilities is None:
            if explicit_p1:
                await self.reply(message, "محرك P1 غير متاح حالياً.")
                return True
            return False
        if not utilities._claim_message_dispatch(message):
            return True
        if prime_ai_service.allow_request(message.guild.id, message.author.id,
                                          action="p1-local", limit=8, window_seconds=60):
            await self.reply(message, "طلبات كثيرة؛ حاول بعد قليل.")
            return True
        if getattr(message, "attachments", None) or getattr(message, "stickers", None):
            await self.reply(message, "أرسل الطلب النصي دون مرفقات.")
            return True
        from prime_p1_conversation import feedback, observe, safe_text
        natural_input = local_settings or {}
        if natural_input.get("local_guardian", False):
            from prime_p1_studio import guardian_check, observe_guard
            reason = guardian_check(prompt)
            if reason:
                alert = observe_guard(message.guild.id, reason)
                if alert:
                    log.warning("P1 Guardian: repeated suspicious requests in guild %s; review Studio", message.guild.id)
                    try:
                        owner = await message.guild.fetch_member(message.guild.owner_id)
                        await owner.send("P1 Guardian: تكررت طلبات غير آمنة خلال عشر دقائق. راجع لوحة المراقبة. لم تُفرض عقوبة تلقائية.",
                                         allowed_mentions=discord.AllowedMentions.none())
                    except Exception:
                        log.debug("P1 guardian notification unavailable")
                await self.reply(message, "الطلب يحتاج صياغة واضحة دون تجاوز الحماية أو استهداف جماعي.")
                return True
        if not natural_input.get("local_chat_context", False):
            self.chat_context.clear_guild(message.guild.id)
        if direct_reply:
            self.sessions.pop(key)
            await self.reply(message, direct_reply)
            return True
        if addressed and not is_question(prompt) and normalize(prompt) in {"انس المحادثة", "امسح سياق المحادثة", "ابدا محادثة جديدة"}:
            self.chat_context.clear(key)
            self.sessions.pop(key)
            self.read_context.pop(key)
            self.action_context.pop(key)
            await self.reply(message, "مسحت سياق المحادثة المؤقت.")
            return True
        if explicit_p1 and prompt.startswith("تصحيح:"):
            if not natural_input.get("local_feedback", False):
                await self.reply(message, "مركز تصحيح الفهم غير مفعّل.")
            elif feedback(message.guild.id, prompt.split(":", 1)[1].strip(), "clarify"):
                await self.reply(message, "حفظت العبارة التي اخترت مشاركتها للمراجعة الإدارية لمدة يوم واحد؛ لا تُعدّل الصلاحيات تلقائياً.")
            else:
                await self.reply(message, "شارك عبارة قصيرة عامة دون أسماء أو منشن أو روابط أو بيانات شخصية.")
            return True
        # Ask the local language model only when deterministic recognition did
        # not understand the wording. Never reinterpret a blocked action or a
        # pending confirmation, and never call a provider for an action.
        semantic_attempted = False
        semantic_text = None
        semantic_query = None
        if addressed and plan.status == "unmatched" and not is_followup and not service_intent(prompt):
            from prime_p1_registry import approved_query
            semantic_query = approved_query(prompt, natural_input.get("local_read_aliases", ""))
        history = self.chat_context.get(key) if natural_input.get("local_chat_context", False) else ()
        # A short reply to a previous chat answer may use chat-only context.
        # It cannot acquire action privileges from earlier utterances.
        chat_reply = (referenced is not None and getattr(getattr(referenced, "author", None), "id", None)
                      == getattr(getattr(self.bot, "user", None), "id", None))
        chat_followup = normalize(prompt) in {"كمل", "طيب كمل", "وضح اكثر", "اشرح اكثر", "وبعدين", "تابع", "اختصر", "اعطني مثال"}
        contextual_chat = bool(history and addressed and not is_followup
                               and plan.status == "unmatched" and not service_intent(prompt)
                               and (chat_reply or (explicit_p1 and chat_followup)))
        if (local_conversation and not semantic_query and not local_question and not contextual_chat and not is_followup and not repeat and not preference
                and not entry and not game_name and not batch and reminder is None
                and prompt.strip() and not service_intent(prompt)
                and (plan.status == "unmatched" or (plan.status == "clarify" and not plan.command)
                     or (batch == () and natural_input.get("local_composite", False)))):
            try:
                current_config = (await prime_ai_control.get_control_settings(message.guild.id))["config"]
                if current_config.get("natural_commands", {}).get("local_neural", False):
                    from prime_p1_semantic import interpret
                    semantic_attempted = True
                    interpret_started = time.monotonic()
                    if current_config.get("natural_commands", {}).get("local_preferences", False):
                        from prime_p1_preferences import get_tone
                        tone = await get_tone(message.guild.id, message.author.id)
                        if tone:
                            current_config = {**current_config, "natural_commands": {**current_config["natural_commands"], "local_tone": tone}}
                    if callable(getattr(utilities, "_registered_command", None)):
                        from prime_p1_studio import discover, available_capabilities
                        current_config = {**current_config, "_p1_available": available_capabilities(discover(self.bot))}
                    interpreted = await interpret(prompt, current_config, reply_id=member_id)
                    outcome = ("action" if interpreted and (interpreted.batch or (interpreted.plan and interpreted.plan.status == "ready"))
                               else "clarify" if interpreted and interpreted.plan
                               else "entry" if interpreted and (interpreted.entry or interpreted.game_name)
                               else "read" if interpreted and interpreted.query
                               else "chat" if interpreted and interpreted.text else "unavailable")
                    observe(message.guild.id, outcome, (time.monotonic() - interpret_started) * 1000)
                    if interpreted:
                        if interpreted.batch and current_config.get("natural_commands", {}).get("local_composite", False):
                            batch = interpreted.batch
                            plan = LocalIntent("composite")
                        elif interpreted.plan is not None and batch is None:
                            plan = interpreted.plan
                        elif interpreted.game_name and batch is None:
                            game_name = interpreted.game_name
                            plan = LocalIntent("entry")
                        elif interpreted.entry and batch is None:
                            entry = interpreted.entry
                            plan = LocalIntent("entry")
                        elif interpreted.text or interpreted.query:
                            plan = LocalIntent("unmatched")
                        semantic_text = checked_chat(interpreted.text)
                        semantic_query = interpreted.query
            except Exception:
                log.warning("P1 semantic interpretation unavailable", exc_info=False)
        if preference:
            self.sessions.pop(key)
            from prime_p1_preferences import handle
            await handle(self, message, preference, local_settings or {})
            return True
        if entry or game_name:
            self.sessions.pop(key)
            try:
                # These entry points have no arguments and keep the original
                # native permission interceptor and checks. Never forward arbitrary text.
                actor = await message.guild.fetch_member(message.author.id)
                channel = await message.guild.fetch_channel(message.channel.id)
                settings = await prime_ai_service.get_settings(message.guild.id)
                config = (await prime_ai_control.get_control_settings(message.guild.id))["config"]
                natural = config.get("natural_commands", {})
                if (not settings["enabled"] or not natural.get("local_enabled", True)
                        or not natural.get("enabled", True)
                        or not isinstance(channel, discord.TextChannel)
                        or not channel.permissions_for(actor).view_channel
                        or not prime_ai_runtime.talk_channel_allows(config, channel.id)
                        or not prime_ai_runtime.access_allowed(config, actor, channel)[0]
                        or (settings["allowed_channel_ids"] and str(channel.id) not in settings["allowed_channel_ids"])):
                    raise PermissionError("entry_denied")
                if game_name:
                    from prime_p1_services import game_shortcut
                    shortcut = await game_shortcut(message.guild.id, game_name)
                    games = self.bot.get_cog("Games")
                    if not shortcut or games is None:
                        await self.reply(message, "اللعبة غير متاحة أو اسمها غير فريد؛ افتح قائمة الألعاب للاختيار.")
                        return True
                    fresh = FreshMessage(message, actor, channel)
                    fresh.content = shortcut
                    if not await games.handle_shortcut(fresh):
                        await self.reply(message, "تعذر فتح اللعبة؛ استخدم منصة الألعاب.")
                    return True
                await utilities._load_command_controls(message.guild.id)
                command = utilities._registered_command(entry)
                if command is None or not hasattr(command, "_check_can_run"):
                    raise PermissionError("entry_unavailable")
                await utilities._execute_alias_command(FreshMessage(message, actor, channel), entry, "")
            except Exception:
                log.exception("P1 service entry failed")
                await self.reply(message, "تعذر فتح الخدمة أو التحقق من صلاحياتها.")
            return True
        if reminder is not None:
            self.sessions.pop(key)
            from prime_p1_reminders import handle_reminder
            await handle_reminder(self, message, reminder, local_settings or {})
            return True
        if batch is not None:
            self.sessions.pop(key)
            if not batch:
                await self.reply(message, "المجموعات المدعومة: قفل ثم تنظيف، قفل ثم تمهل، تمهل ثم فتح، تنظيف ثم فتح.")
                return True
            try:
                await self.authorize_batch(message, batch)
            except Exception:
                await self.reply(message, "الأوامر المركبة متوقفة أو لا تسمح بها الصلاحيات.")
                return True
            view = ConfirmView(self, message, batch)
            labels = []
            for item in batch:
                if item.command == "lockdown":
                    labels.append("قفل القناة" if item.arguments == "true" else "فتح القناة")
                elif item.command == "slowmode":
                    labels.append(f"ضبط التمهل إلى {item.arguments} ثانية")
                elif item.command == "clear":
                    labels.append(f"حذف آخر {item.arguments} رسالة قبل رسالة الطلب")
            await_label = " ثم ".join(labels)
            view.message = await self.reply(message, f"**تأكيد المجموعة:** {await_label}. إذا فشلت خطوة يتوقف التنفيذ دون تراجع تلقائي.", view=view)
            return True
        # Record recognition, not action success. Do not store prompts, member
        # identifiers, targets, channel IDs, or source content in these metrics.
        try:
            await prime_ai_control.record_request(
                message.guild.id, None, None, skill="p1_" + (plan.command or "knowledge"),
                mode="LOCAL", result="recognized" if plan.status == "ready" else plan.status,
                latency_ms=int((time.monotonic()-started)*1000), provider="local", model="p1-rules")
        except Exception:
            log.debug("P1 route metrics unavailable", exc_info=True)
        if plan.status == "ready":
            self.sessions.pop(key)
            try:
                await self._authorize(message, plan)
            except (PermissionError, discord.HTTPException, prime_ai_runtime.AccessDenied, prime_ai_runtime.InvalidToolPlan) as error:
                await self.reply(message, "لم يُنفّذ الإجراء: " + denial_message(error, plan.command))
                return True
            except Exception:
                log.exception("P1 preflight failed")
                await self.reply(message, "تعذر التحقق من الطلب.")
                return True
            # Preserve existing mandatory confirmations for dangerous AI actions.
            if plan.confirm or plan.command in {"timeout", "untimeout", "lockdown"}:
                if plan.command in _SANCTION_LABELS:
                    parts = plan.arguments.split(maxsplit=2 if plan.command == "ban" else 1)
                    reason = parts[-1] if len(parts) > (2 if plan.command == "ban" else 1) else ""
                    # Display the exact target and reason before executing.
                    label = f"{_SANCTION_LABELS[plan.command]} <@{parts[0]}>"
                    if reason:
                        label += " — السبب: " + discord.utils.escape_markdown(reason)
                elif plan.command in _ROLE_COMMANDS:
                    member_id, role_id = plan.arguments.split()
                    label = f"{'منح' if plan.command == 'give_role' else 'سحب'} الرتبة <@&{role_id}> {'إلى' if plan.command == 'give_role' else 'من'} <@{member_id}>"
                elif plan.command == "slowmode":
                    label = f"ضبط التمهل إلى {plan.arguments} ثانية"
                else:
                    label = {"untimeout": f"فك كتم العضو <@{plan.arguments}>",
                             "clear": f"حذف آخر {plan.arguments} رسالة قبل رسالة الطلب",
                             "timeout": f"كتم العضو <@{plan.arguments.split()[0]}> لمدة {plan.arguments.split()[-1]} دقيقة",
                             "lockdown": "قفل القناة" if plan.arguments == "true" else "فتح القناة"}[plan.command]
                view = ConfirmView(self, message, plan)
                view.message = await self.reply(message, f"**تأكيد:** {label} في {message.channel.mention}\nتنتهي المهلة بعد دقيقتين.", view=view)
            else:
                await self.execute(message, plan)
        elif plan.status in {"clarify", "blocked"}:
            self.sessions.pop(key)
            sent = await self.reply(message, plan.question)
            if plan.status == "clarify" and plan.command:
                self.sessions.put(key, plan, sent.id)
        else:
            # Explicit P1 requests never enter an external planner or leak context.
            # Unrecognized general questions get an honest local-only response.
            actor = None
            try:
                actor = await message.guild.fetch_member(message.author.id)
                if (local_settings or {}).get("local_fuzzy_knowledge", False):
                    answer = await knowledge_answer(message.guild, actor, prompt, fuzzy=True)
                else:
                    answer = await knowledge_answer(message.guild, actor, prompt)
                if semantic_query and not answer:
                    answer = await knowledge_answer(message.guild, actor, semantic_query)
            except Exception:
                log.exception("P1 knowledge lookup failed")
                answer = None
            from prime_p1_presentation import show_knowledge_in_channel, persona_greeting, isolated_general_answer
            # Configuration failures must never disclose private content or enable a provider.
            try:
                config = (await prime_ai_control.get_control_settings(message.guild.id))["config"]
            except Exception:
                config = {}
            natural = config.get("natural_commands", {})
            generated_text = None
            if actor is not None and not answer and semantic_text and natural.get("local_neural", False):
                generated_text = semantic_text
                answer = "رد لغوي محلي (تجريبي؛ لم يُنفّذ أي إجراء):\n" + semantic_text
            if actor is not None and not answer and not semantic_attempted and (explicit_p1 or local_conversation) and prompt.strip() and natural.get("local_neural", False):
                try:
                    from prime_p1_neural import answer as neural_answer
                    personal_config = config
                    if natural.get("local_preferences", False):
                        from prime_p1_preferences import get_tone
                        tone = await get_tone(message.guild.id, actor.id)
                        if tone:
                            personal_config = {**config, "natural_commands": {**natural, "local_tone": tone}}
                    generated = await neural_answer(prompt, personal_config, history=history if contextual_chat else ()) if contextual_chat else await neural_answer(prompt, personal_config)
                    generated = checked_chat(generated)
                    if generated:
                        generated_text = generated
                        answer = "رد لغوي محلي (تجريبي؛ لم يُنفّذ أي إجراء):\n" + generated
                except Exception:
                    log.warning("P1 neural path unavailable", exc_info=False)
            if actor is not None and not answer and explicit_p1 and prompt.strip() and (not semantic_attempted or natural.get("local_smart_fallback", False)):
                # The isolated fallback independently checks a fixed public-question allowlist.
                try:
                    answer = checked_chat(await isolated_general_answer(self.bot, message.guild.id, prompt, config))
                except Exception:
                    log.debug("P1 fallback unavailable", exc_info=True)
            if answer:
                # Static help has no member records or source excerpts. Answer it
                # directly in the channel rather than requiring a reveal button.
                if not generated_text and service_intent(prompt) in {"help", "timeout_help", "clear_help", "lock_help", "store", "arcade"}:
                    await self.reply(message, answer)
                    return True
                # Only model-only chat may be public. Verified server knowledge,
                # preferences and personal data always use the private path.
                if generated_text and natural.get("local_chat_context", False):
                    self.chat_context.put(key, prompt, generated_text)
                if (generated_text and natural.get("local_public_chat", False) and not contextual_chat
                        and safe_text(prompt) and safe_text(generated_text, 900)):
                    await self.reply(message, answer)
                    return True
                try:
                    # Knowledge remains private: other members may not have source access.
                    if natural.get("local_preferences", False):
                        from prime_p1_preferences import get
                        style = await get(message.guild.id, actor.id)
                        if style:
                            natural = {**natural, "local_format": style}
                    await show_knowledge_in_channel(message, actor, answer, natural)
                except discord.HTTPException:
                    await self.reply(message, "ما قدرت أعرض الإجابة في الشات. حاول مجدداً.")
                else:
                    if addressed and (service_intent(prompt) or topic_for(prompt) or semantic_query):
                        # Retain only the canonical topic (not arbitrary user text).
                        from prime_p1_services import canonical_query
                        canonical = semantic_query or canonical_query(prompt, topic_for(prompt))
                        if canonical:
                            self.read_context.put(key, LocalIntent("context", arguments=canonical), message.id)
            else:
                await self.reply(message, persona_greeting(natural) if not prompt.strip() else "ما عندي جواب محلي مؤكد لهذا الطلب.")
        return True


async def local_preview(bot, guild, actor, channel, prompt):
    """Read-only local sandbox. No provider, command callback, or confirmation."""
    from prime_p1_local import strip_p1_wake
    _, raw = strip_p1_wake(prompt)
    config = (await prime_ai_control.get_control_settings(guild.id))["config"]
    from prime_p1_services import entry_command, service_intent, game_request
    from prime_p1_preferences import parse_preference
    from prime_p1_reminders import parse_reminder
    reply = conversation_reply(raw)
    if reply:
        return {"intent": "LOCAL_KNOWLEDGE", "clarification": reply,
                "steps": [], "permission_decisions": [], "local_engine": True,
                "context_preview": {"channel": channel.name, "target_candidates": 0}}
    entry = entry_command(raw)
    kind = service_intent(raw)
    preference = parse_preference(raw)
    reminder = parse_reminder(raw)
    if entry or kind or preference or reminder or game_request(raw):
        return {"intent": "LOCAL_SERVICE" if entry or game_request(raw) else "LOCAL_KNOWLEDGE" if kind else "LOCAL_PREFERENCE" if preference else "LOCAL_REMINDER",
                "local_engine": True, "clarification": "معاينة فقط؛ لن تُقرأ بيانات العضو ولن تُفتح خدمة أو يُحفظ طلب.",
                "steps": [{"name": "/" + entry, "arguments": {}}] if entry else [],
                "permission_decisions": [{"allowed": False, "partial": True, "reason": "الصلاحيات النهائية تُفحص عند التنفيذ فقط."}] if entry else [],
                "context_preview": {"channel": channel.name, "target_candidates": 0}}
    batch = parse_composite(raw, addressed=True)
    if batch is not None:
        result = {"intent": "LOCAL_COMPOSITE", "local_engine": True, "steps": [],
                  "permission_decisions": [], "context_preview": {"channel": channel.name, "target_candidates": 0}}
        if not batch:
            result["clarification"] = "المجموعات المتاحة: قفل ثم تنظيف أو تمهل؛ تمهل أو تنظيف ثم فتح."
            return result
        from types import SimpleNamespace
        original = SimpleNamespace(guild=guild, channel=channel, author=actor)
        result["steps"] = [{"name": "/" + item.command, "arguments": {"input": item.arguments, "confirmation": True}} for item in batch]
        try:
            await P1Router(bot).authorize_batch(original, batch)
            result["permission_decisions"] = [{"allowed": False, "partial": True, "reason": "نجحت الفحوص المحلية؛ لم تُنفّذ أي خطوة."} for _ in batch]
        except (PermissionError, discord.HTTPException, prime_ai_runtime.AccessDenied, prime_ai_runtime.InvalidToolPlan):
            result["permission_decisions"] = [{"allowed": False, "reason": "المجموعة متوقفة أو غير مسموحة."} for _ in batch]
        return result
    aliases = config.get("natural_commands", {}).get("local_aliases", "")
    members = getattr(guild, "members", ())
    plan = (parse_named_intent(raw, members, aliases=aliases)
            if getattr(guild, "chunked", False) and len(members) <= 5000
            else parse_taught_intent(raw, addressed=True, aliases=aliases))
    if plan.status == "unmatched":
        topic = topic_for(raw)
        return {"intent": "LOCAL_KNOWLEDGE" if topic else "UNMATCHED",
                "clarification": "معرفة محلية: " + topic if topic else "المحرك المحلي لم يتعرف على الطلب.",
                "steps": [], "permission_decisions": [], "local_engine": True,
                "context_preview": {"channel": channel.name, "target_candidates": 0}}
    result = {"intent": "LOCAL_ACTION", "clarification": plan.question, "local_engine": True,
              "steps": [], "permission_decisions": [],
              "context_preview": {"channel": channel.name, "target_candidates": 0}}
    if plan.status != "ready":
        return result
    from types import SimpleNamespace
    original = SimpleNamespace(guild=guild, channel=channel, author=actor)
    result["steps"] = [{"name": "/" + plan.command, "arguments": {"input": plan.arguments,
                        "confirmation": plan.confirm or plan.command in {"timeout", "untimeout", "lockdown"}}}]
    try:
        utilities, fresh, target = await P1Router(bot)._authorize(original, plan)
        # The native policy interceptor acknowledges interactions and may send
        # messages. Preview must not call it. Report this limit explicitly.
        result["permission_decisions"] = [{"allowed": False, "partial": True,
            "reason": "نجحت الفحوص المحلية؛ سياسة الأمر الأصلية تُفحص عند التنفيذ فقط."}]
    except (PermissionError, discord.HTTPException, prime_ai_runtime.AccessDenied, prime_ai_runtime.InvalidToolPlan):
        result["permission_decisions"] = [{"allowed": False, "reason": "الصلاحيات أو سياسة السيرفر لا تسمح."}]
    return result
