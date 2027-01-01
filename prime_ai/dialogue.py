"""Conversation orchestration shared by Discord entry points.

User-facing Discord I/O stays in the cog. This module owns history policy,
topic-scoped retrieval, response quality and generation-guarded persistence.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import prime_ai_intelligence as intelligence
import prime_ai_persistence as persistence
import prime_ai_service as service
from prime_ai import fast_chat, public_chat, social
from prime_ai.member_preferences import (
    preferred_name_request, valid_preferred_name, preference_request,
    summarize_preferences, valid_interests,
)

LOGGER = logging.getLogger("AITools")


@dataclass(frozen=True)
class ConversationPolicy:
    messages: int
    retention_days: int
    read_profile: bool = True
    write_profile: bool = True

    @classmethod
    def from_config(cls, config: dict):
        try:
            messages = int(config.get("context", {}).get("max_messages", 12))
        except (TypeError, ValueError):
            messages = 12
        messages = max(0, min(messages, 30))
        messages -= messages % 2
        try:
            days = int(config.get("retention", {}).get("conversation_days", 7))
        except (TypeError, ValueError):
            days = 7
        memory = config.get("memory", {})
        personal = memory.get("enabled", True) and memory.get("user_memory_enabled", True)
        return cls(messages, max(0, min(days, 3650)),
                   personal and memory.get("retrieval_enabled", True),
                   personal and memory.get("creation_enabled", True))


async def handle_preferred_name(guild, actor, channel, text, *, store, config):
    """Local, truthful self-profile reads and writes; never use another member's ID."""
    request = preferred_name_request(text)
    extra = preference_request(text) if request is None else None
    if (request is None and extra is None) or guild is None:
        return None
    action, name = request or extra
    policy = ConversationPolicy.from_config(config)
    if action == "get" and not policy.read_profile:
        return "استرجاع التفضيلات الشخصية متوقف في هذا السيرفر."
    if action != "get" and not policy.write_profile:
        return "حفظ التفضيلات الشخصية متوقف في هذا السيرفر."
    try:
        epoch = store.user_epoch(guild.id, actor.id)
        async with store.mutation_lock_for(guild.id, actor.id):
            if store.user_epoch(guild.id, actor.id) != epoch:
                return "تغيرت إعدادات ذاكرتك، أرسل طلبك مرة ثانية."
            if extra is not None:
                profile = await intelligence.load_user_profile(guild.id, actor.id)
                previous = profile.get("preferences") or {}
                if action == "get":
                    return summarize_preferences(previous)
                if action == "clear":
                    changes = {"interests": [], "tone_preference": "", "response_length": "",
                               "emoji_usage": -1, "language": "", "arabic_dialect": ""}
                elif action in {"add_interest", "remove_interest"}:
                    interests = valid_interests(previous.get("interests"))
                    item = name["interest"]
                    if action == "add_interest" and item not in interests:
                        if len(interests) >= 10:
                            return "عندك 10 اهتمامات محفوظة. احذف واحد قبل إضافة غيره."
                        interests.append(item)
                    elif action == "remove_interest":
                        interests = [x for x in interests if x != item]
                    changes = {"interests": interests}
                else:
                    changes = name
                await intelligence.update_user_profile(
                    guild.id, actor.id, channel_id=getattr(channel, "id", None),
                    intent="CHAT", preferences=changes,
                )
                if action == "clear":
                    return "مسحت تفضيلات الرد والاهتمامات من ملفك المصغر. اسمك والذكريات المعتمدة منفصلة."
                if changes.get("preferred_name_public") is False:
                    return "خليت اسمك المفضل خاص في ملفك."
                if action == "add_interest":
                    return f"حفظت اهتمامك بـ{item}."
                if action == "remove_interest":
                    return f"شلت {item} من اهتماماتك المحفوظة."
                return "أبشر، حفظت تفضيلك لهذا السيرفر."
            if action == "get":
                profile = await intelligence.load_user_profile(guild.id, actor.id)
                name = valid_preferred_name((profile.get("preferences") or {}).get("preferred_name"))
                return f"الاسم اللي تبي أناديك فيه هو {name}." if name else "ما عندي اسم مفضل محفوظ لك. قل لي: نادني ثم اسمك."
            await intelligence.update_user_profile(
                guild.id, actor.id, channel_id=getattr(channel, "id", None),
                intent="CHAT", preferences={"preferred_name": name, "preferred_name_public": action == "set_public"},
            )
            if action == "clear":
                return "مسحت اسمك المفضل من ملف التفضيلات."
            if action == "set_public":
                return f"أبشر يا {name}، حفظت اسمك المفضل وسمحت للآخرين بالسؤال عنه في هذا السيرفر."
            return f"أبشر يا {name}، حفظت اسمك المفضل لهذا السيرفر."
    except Exception:
        LOGGER.exception("[AI] Could not access the preferred name profile.")
        return "ما قدرت أكمل طلب التفضيلات، جرّب مرة ثانية."


async def _persist_turn(
    store, guild, actor, channel_id, user_text, answer, policy,
    *, epoch, topic_key, intent, turn_key, thread_id=None,
    user_message_id=None, assistant_message_id=None,
    reference_message_id=None, mentioned_user_ids=None,
):
    # A deletion either waits for this commit and then removes it, or invalidates
    # its generation first. A pre-deletion reply cannot reinsert forgotten data.
    async with store.mutation_lock_for(guild.id, actor.id):
        if store.user_epoch(guild.id, actor.id) != epoch:
            return
        if policy.retention_days > 0 and policy.messages:
            store.record_turn(
                (guild.id, channel_id, actor.id),
                persistence._redact_context_text(user_text),
                persistence._redact_context_text(answer),
                max_messages=policy.messages, expected_epoch=epoch,
            )
            await persistence.record_turn(
                turn_key=turn_key, guild_id=int(guild.id),
                channel_id=int(channel_id), user_id=int(actor.id),
                topic_key=topic_key, user_content=user_text,
                assistant_content=answer, retention_days=policy.retention_days,
                thread_id=thread_id, user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                reference_message_id=reference_message_id,
                mentioned_user_ids=mentioned_user_ids,
            )
        if not policy.write_profile:
            return
        try:
            await intelligence.update_user_profile(
                guild.id, actor.id, channel_id=channel_id, intent=intent,
                topic=intelligence._extract_topic(user_text),
                # Ordinary one-turn instructions affect the reply, not the durable profile.
                # Long-term preferences are handled explicitly before generation.
                preferences={},
            )
        except Exception:
            LOGGER.exception("[AI] Could not persist PRIME user profile.")


async def generate_user_response(
    session, guild, actor, channel, question: str, *, store,
    config: dict, context: dict, mode: str, audit_action: str,
    turn_key=None, user_message_id=None, reference_message_id=None,
    mentioned_user_ids=None, thread_id=None, media_parts: list[dict] | None = None,
) -> str:
    if mode in {"CHAT", "ASSISTANT"} and not media_parts:
        name_answer = await handle_preferred_name(
            guild, actor, channel, question, store=store, config=config,
        )
        if name_answer is not None:
            return name_answer
    channel_id = getattr(channel, "id", None)
    # A group transcript is transient, not another member's personal memory.
    # Do not load private conversations/profiles or save the generated summary.
    if context and context.get("group_context"):
        scoped = {**context, "user_profile": {}}
        return await service.generate_response(
            session, guild.id if guild is not None else None, actor.id,
            channel_id, question, audit_action=audit_action,
            conversation=[], context=scoped, include_memories=False,
            role_ids=[role.id for role in getattr(actor, "roles", ())], mode=mode,
            media_parts=media_parts,
        )
    key = (guild.id, channel_id, actor.id) if guild is not None and channel_id is not None else None
    policy = ConversationPolicy.from_config(config)
    # Capture before any I/O, not after a profile/topic read that may race deletion.
    epoch = store.user_epoch(guild.id, actor.id) if guild is not None else None
    if guild is not None:
        context = dict(context or {})
        try:
            profile = (await intelligence.load_user_profile(int(guild.id), int(actor.id))
                       if policy.read_profile else {})
        except Exception:
            # A preferences/profile read is optional: a transient database problem
            # must not prevent the user from getting an otherwise valid AI answer.
            LOGGER.exception(
                "[AI] Could not load AIGES user profile; continuing without profile context."
            )
            profile = {}
        context["user_profile"] = profile

    async def generate(conversation, request_text=question):
        return await service.generate_response(
            session, guild.id if guild is not None else None, actor.id,
            channel_id, request_text, audit_action=audit_action,
            conversation=conversation, context=context,
            role_ids=[role.id for role in getattr(actor, "roles", ())], mode=mode,
            media_parts=media_parts,
        )

    if key is None:
        return await generate([])
    fallback_topic = intelligence._extract_topic(question)
    try:
        topic = await persistence.resolve_topic_key(
            int(guild.id), int(channel_id), int(actor.id),
            fallback_topic, reference_message_id,
            allow_inherit=persistence.is_follow_up(question),
        )
    except Exception:
        # Topic resolution is an enhancement, not a prerequisite for answering.
        LOGGER.exception(
            "[AI] Could not resolve durable conversation topic; using safe fallback."
        )
        topic = fallback_topic

    async with store.lock_for(key):
        conversation = []
        if policy.messages and policy.retention_days > 0:
            try:
                conversation = await persistence.load_turns(
                    int(guild.id), int(channel_id), int(actor.id), topic,
                    reference_message_id=reference_message_id,
                    limit=policy.messages // 2,
                    recall_query=question,
                )
            except Exception:
                # Prefer the isolated in-memory conversation when durable history
                # is temporarily unavailable; it is still scoped by guild/channel/user.
                LOGGER.exception(
                    "[AI] Could not load durable conversation history; using in-memory context."
                )
                conversation = [] if reference_message_id else store.get(key)[-policy.messages:]
        answer = await generate(conversation)
        if not fast_chat.kind(question) and intelligence.response_repeats_recent(answer, conversation):
            rewrite_request = (
                f"{question}\n\n"
                "[INTERNAL RESPONSE QUALITY RULE: rewrite this answer naturally. "
                "Do not repeat the previous answer's wording or explanation. "
                "Preserve the same factual meaning and answer the current request directly.]"
            )
            try:
                rewritten = await generate(conversation, rewrite_request)
                if rewritten and not intelligence.response_repeats_recent(rewritten, conversation):
                    answer = rewritten
            except Exception:
                LOGGER.exception("[AI] Repetition rewrite failed; keeping first answer.")
        try:
            await _persist_turn(
                store, guild, actor, channel_id, question, answer, policy,
                epoch=epoch, topic_key=topic,
                intent=str((context or {}).get("intent") or ""),
                turn_key=str(turn_key or (
                    f"generated:{guild.id}:{channel_id}:{actor.id}:"
                    f"{int(asyncio.get_running_loop().time() * 1000)}"
                )),
                thread_id=thread_id, user_message_id=user_message_id,
                reference_message_id=reference_message_id,
                mentioned_user_ids=mentioned_user_ids,
            )
        except Exception:
            # Delivery must not be lost because optional conversation persistence
            # failed after the provider already produced a valid response.
            LOGGER.exception(
                "[AI] Could not persist generated conversation turn; preserving reply."
            )
        return answer


async def record_message_turn(
    guild, actor, channel, user_text, answer, config, *, store,
    turn_key=None, user_message_id=None, assistant_message_id=None,
    reference_message_id=None, mentioned_user_ids=None, thread_id=None,
):
    channel_id = getattr(channel, "id", None)
    if guild is None or channel_id is None:
        return
    policy = ConversationPolicy.from_config(config)
    epoch = store.user_epoch(guild.id, actor.id)
    try:
        topic = intelligence._extract_topic(user_text)
        if policy.retention_days > 0 and policy.messages:
            topic = await persistence.resolve_topic_key(
                int(guild.id), int(channel_id), int(actor.id), topic,
                reference_message_id, allow_inherit=persistence.is_follow_up(user_text),
            )
        await _persist_turn(
            store, guild, actor, channel_id, user_text, answer, policy,
            epoch=epoch, topic_key=topic, intent="SERVER_ACTION",
            turn_key=str(turn_key or (
                f"turn:{guild.id}:{channel_id}:{actor.id}:"
                f"{int(asyncio.get_running_loop().time() * 1000)}"
            )),
            thread_id=thread_id, user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            reference_message_id=reference_message_id,
            mentioned_user_ids=mentioned_user_ids,
        )
    except Exception:
        LOGGER.exception("[AI] Could not persist PRIME message context.")


async def generate_public_response(session, guild, actor, channel, question, *, store,
                                   config, context, mode, turn_key, user_message_id=None, persist=True):
    """One cheap chat generation, with no action router, cross-channel profile
    content, admin history, memory retrieval, or repetition-model retry.
    """
    from prime_ai.agent_routing import is_public_chat
    import prime_ai_control as control

    key = (guild.id, channel.id, actor.id)
    policy = ConversationPolicy.from_config(config)
    social_cfg = social.settings(config)
    epoch = store.user_epoch(guild.id, actor.id)
    question = service.sanitize_discord_text(persistence._redact_context_text(question), service.MAX_CHAT_PROMPT)
    async with store.lock_for(key):
        history = []
        scoped = dict(context or {})
        if social_cfg["memory"] and policy.messages and policy.retention_days:
            try:
                history = await persistence.load_turns(
                    *key, public_chat.TOPIC,
                    limit=20 if social_cfg["long_memory"] else max(1, policy.messages // 2),
                    recall_query=question if social_cfg["long_memory"] else "",
                    recent_turns=max(1, policy.messages // 2))
            except Exception:
                # The ordinary in-memory store can contain a prior admin session
                # if the same channel was repurposed. Never fall back to it here.
                LOGGER.exception("[AI] Public chat history unavailable.")
        recent, summary = public_chat.compact_history(history, policy.messages, service.sanitize_discord_text, summarize=social_cfg["long_memory"], query=question)
        scoped["public_chat_summary"] = summary
        profile = {}
        if social_cfg["personalization"] and policy.read_profile:
            try:
                profile = await intelligence.load_user_profile(guild.id, actor.id)
            except Exception:
                LOGGER.exception("[AI] Public chat profile unavailable.")
        if social_cfg["identity_memory"] and policy.read_profile:
            from .social_identity import channel_alias
            alias = channel_alias(profile, channel.id)
            if alias:
                profile = {**profile, "preferences": {**profile.get("preferences", {}), "preferred_name": alias, "preferred_name_public": True}}
        scoped["user_profile"] = profile

        # Explicit self-preference writes still work. Do not use a public
        # request to disclose a name or interests previously saved in private.
        requested = preferred_name_request(question) or preference_request(question)
        answer = None
        if social_cfg["personalization"] and requested and requested[0] != "get":
            answer = await handle_preferred_name(guild, actor, channel, question, store=store, config=config)
        if answer is None:
            answer = await service.generate_response(
                session, guild.id, actor.id, channel.id, question, public_chat=True,
                audit_action="محادثة A1 العامة", conversation=recent, context=scoped,
                role_ids=[role.id for role in getattr(actor, "roles", ())],
                mode=mode, include_memories=False,
            )
        answer = str(answer or "")[:social.reply_chars(social_cfg)]
        if persist and social_cfg["memory"] and policy.messages and policy.retention_days and answer:
            try:
                async with store.mutation_lock_for(guild.id, actor.id):
                    if epoch == store.user_epoch(guild.id, actor.id):
                        live = (await control.get_control_settings(guild.id))["config"]
                        live_policy = ConversationPolicy.from_config(live)
                        if is_public_chat(live, channel.id) and social.settings(live)["memory"] and live_policy.messages and live_policy.retention_days:
                            await persistence.record_turn(
                                turn_key=turn_key, guild_id=guild.id, channel_id=channel.id,
                                user_id=actor.id, topic_key=public_chat.TOPIC,
                                user_content=question, assistant_content=answer,
                                retention_days=min(policy.retention_days, live_policy.retention_days),
                                user_message_id=user_message_id,
                            )
            except Exception:
                LOGGER.exception("[AI] Public chat context could not be saved.")
        return answer

