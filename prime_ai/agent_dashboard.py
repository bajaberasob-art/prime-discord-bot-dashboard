"""Guild-scoped dashboard adapters. Discord handlers retain final authority."""
import hashlib
import json
import os
import re
import time
from dataclasses import asdict
from types import SimpleNamespace

import discord

import database
from command_policy_service import ensure_command_policy
import prime_ai_control as control
import prime_ai_multimodal as media
import prime_ai_persistence as persistence
import prime_ai_runtime as runtime
import prime_ai_service as ai
from . import agent_audit as audit, agent_builder as builder, agent_commands as commands
from . import agent_schedule as schedule, agent_services as services, agent_tools as tools
from . import cloudflare, command_catalog, providers, local_plans, xkiro, social
from .errors import AccessDenied
from . import social_identity
import prime_ai_intelligence as intelligence


class Notice(ValueError):
    pass


def metadata(bot, config, skills):
    catalog = tools.catalog(control.ACTION_REGISTRY, runtime.TOOL_SCHEMAS, skills, config)
    # Only show approved IDs, never credentials, URLs or arbitrary environment strings.
    router = os.getenv("OPENROUTER_FREE_MODEL", "").strip() or "openrouter/free"
    gemini = os.getenv("PRIME_GEMINI_FALLBACK_MODEL", "").strip() or providers.GEMINI_FALLBACK_MODEL
    groq = os.getenv("PRIME_GROQ_MODEL", "").strip() or providers.PROVIDER_MODEL
    return {
        "loaded": bool(getattr(bot, "get_cog", lambda _: None)("AITools")),
        "tools": [dict(key=t.key, label=t.label, skill=t.skill, enabled=t.enabled,
                       risk=t.risk, permissions=t.permissions) for t in catalog.values()],
        "models": {
            "groq": providers.PROVIDER_MODEL if groq == providers.PROVIDER_MODEL else None,
            "openrouter": router if re.fullmatch(r"openrouter/free|[\w./-]{1,75}:free", router) else None,
            "cloudflare": cloudflare.model_name() if cloudflare.model_name() in cloudflare.NEURON_RATES else None,
            "gemini": gemini if re.fullmatch(r"gemini-[\w.-]{1,93}", gemini) else None,
            "xkiro": config["provider"]["xkiro_model"],
        },
        "xkiro_models": xkiro.MODELS,
        "media": {"count": media.MAX_ATTACHMENTS, "each": media.MAX_ATTACHMENT_BYTES,
                  "total": media.MAX_TOTAL_BYTES},
        "reports": services.REPORTS,
        "defaults": control.DEFAULT_CONTROL_SETTINGS,
    }


async def administrator(guild, uid):
    actor = await guild.fetch_member(uid)
    if actor.id != uid or (uid != guild.owner_id and not actor.guild_permissions.administrator):
        raise AccessDenied("administrator_required")
    return actor


def source_channel(guild, actor, cid):
    if not isinstance(cid, str) or not re.fullmatch(r"[0-9]{15,22}", cid):
        raise Notice("اختر قناة نصية في هذا السيرفر.")
    channel = guild.get_channel(int(cid))
    if not isinstance(channel, discord.TextChannel):
        raise Notice("القناة النصية غير متاحة.")
    permissions = channel.permissions_for(actor)
    if not permissions.view_channel or not permissions.send_messages:
        raise AccessDenied("channel_denied")
    return channel


def command_from_form(guild, uid, body, old):
    name = body["name"]
    if not isinstance(name, str) or not commands.key(name):
        raise Notice("اسم الأمر غير صالح.")
    rid = body.get("role_id", "")
    if not isinstance(rid, str) or (rid and not re.fullmatch(r"[0-9]{15,22}", rid)):
        raise Notice("اختر رتبة العضوية.")
    payload = {key: body[key] for key in ("title", "text", "icon", "button")}
    item = commands.parse(json.dumps(payload, ensure_ascii=False), name + (f" زر <@&{rid}>" if rid else ""))
    item["banner"] = commands.banner(body.get("banner", (old or {}).get("banner", "")))
    if item["banner"] and not item["title"]:
        raise Notice("أضف عنوانًا للإمبد لاستخدام البنر.")
    cooldown, roles = body["cooldown"], body["allowed_roles"]
    if type(cooldown) is not int or not 0 <= cooldown <= 86400:
        raise Notice("فترة الانتظار من صفر إلى 86400 ثانية.")
    allowed = {str(r.id) for r in guild.roles if not r.is_default()}
    if not isinstance(roles, list) or len(roles) > 250 or any(r not in allowed for r in roles):
        raise Notice("راجع رتب استخدام الأمر.")
    channels = body.get("allowed_channels", (old or {}).get("allowed_channels", []))
    if (not isinstance(channels, list) or len(channels) > 100
            or any(not isinstance(cid, str) for cid in channels)
            or len(set(channels)) != len(channels)
            or (channels and not set(channels).issubset({str(c.id) for c in guild.text_channels}))):
        raise Notice("اختر حتى 100 قناة نصية من هذا السيرفر دون تكرار.")
    item["allowed_channels"] = channels
    mode = body.get("reply_mode", (old or {}).get("reply_mode", "buttons"))
    options = commands.reply_options(mode, body.get("replies", (old or {}).get("replies", [])))
    item.update(owner=uid, cooldown=cooldown, allowed_roles=roles, enabled=old["enabled"] if old else True,
                reply_mode=mode, replies=options)
    return item


async def command_change(custom, guild, actor, channel, body):
    name = commands.key(body["name"]) if isinstance(body.get("name"), str) else ""
    if not name:
        raise Notice("اكتب اسم أمر صالح يبدأ بنقطة.")
    old = await custom.store.get(guild.id, name=name)
    expected = body.get("revision")
    if (old["revision"] if old else None) != expected:
        raise Notice("تغيّر الأمر. حدّث قائمة الأوامر ثم راجع النسخة المحفوظة.")
    action = body["action"]
    if action == "save":
        item = command_from_form(guild, actor.id, body, old)
        mode = "تعديل" if old else "إنشاء"
    elif old and action in ("enable", "disable", "delete"):
        item = dict(old, enabled=action == "enable", owner=actor.id)
        mode = {"enable": "تفعيل", "disable": "تعطيل", "delete": "حذف"}[action]
    else:
        raise Notice("لم أجد الأمر المطلوب.")
    if item["role_id"] and action == "save":
        role = guild.get_role(int(item["role_id"]))
        if not role or body.get("role_name") != role.name:
            raise Notice("تغيّرت رتبة الزر. أعد تحميل الرتب.")
        item["role_name"] = role.name
    await custom.commit(SimpleNamespace(channel=channel, actor=actor.id, item=item,
                                        mode=mode, expected=expected))
    return {"message": f"تم {mode} الأمر {name}."}


def job_from_form(guild, uid, channel, body, now):
    when = body["when"]
    if not isinstance(when, str):
        raise Notice("حدّد الموعد.")
    if body["repeat"] == "once":
        when = when.replace("T", " ")
    raw = dict(kind=body["kind"], text=body["text"], repeat=body["repeat"], when=when, target="here")
    if body["kind"] == "application_new" and body.get("form_id") is not None:
        raw["form_id"] = body["form_id"]
    if body["kind"] == "join":
        for key in ("age_days", "above", "below"):
            if body.get(key) is not None:
                raw[key] = body[key]
    job = schedule.parse(json.dumps(raw, ensure_ascii=False), "هنا", channel.id, now, allow_events=True)
    return dict(job, owner=uid, source=channel.id, guild=guild.id, created=now)


async def jobs(scheduler, guild, actor, body, channel=None):
    action = body["action"]
    if action == "add":
        job = job_from_form(guild, actor.id, channel, body, int(time.time()))
    else:
        rows = await scheduler.store.listing(guild.id)
        if action == "list":
            return {"jobs": [dict(id=j["id"], revision=j["revision"], source=str(j["source"]),
                                  description=schedule.describe(j), state=j["state"],
                                  label=schedule.STATES[j["state"]], last=j["last"]) for j in rows]}
        job = next((j for j in rows if j["id"] == body["id"] and j["source"] == channel.id), None)
        if not job or type(body["revision"]) is not int or job["revision"] != body["revision"]:
            raise Notice("تغيّرت المهمة. حدّث الجدول.")
        scheduler.prepare_change(job, action)
    return {"message": await scheduler.commit(guild, actor.id, job, action)}


def finding_id(issue):
    return hashlib.sha256(json.dumps(asdict(issue), sort_keys=True).encode()).hexdigest()


async def diagnostics(service, guild, uid, channel, body):
    _, cfg = await service.authorize(guild, uid, channel)
    if body.get("action") == "repair":
        issues, _ = await audit.scan(guild, service.db, messages=False)
        # Never deserialize a fix or target from the browser. The existing repair
        # path reauthorizes, rescans and checks the finding again before mutation.
        issue = next((i for i in issues if i.fix and finding_id(i) == body["id"]), None)
        if not issue:
            raise Notice("تغيّرت المشكلة. أعد الفحص قبل الإصلاح.")
        choice = int(body["choice"]) if issue.fix == "welcome" else 0
        return {"message": await service.repair(guild, uid, channel, issue, choice)}
    issues, counts = await audit.scan_authorized(service, guild, cfg)
    return {"counts": counts, "issues": [
        dict(id=finding_id(i), level=audit.LEVELS[i.level], title=i.title, detail=i.detail,
             welcome=i.fix == "welcome", change=audit.change_text(i) if i.fix else "")
        for i in issues
    ]}


def layout_steps(body):
    if "layout_prompt" not in body:
        return builder.compile_layout(body["items"])
    prompt = body["layout_prompt"]
    if "items" in body or not isinstance(prompt, str):
        raise Notice("اختر طريقة بناء واحدة.")
    steps = local_plans.layout(prompt)
    if not steps:
        raise Notice("ما فهمت المخطط بالكامل. راجع الوصف أو استخدم التحرير اليدوي.")
    return steps


async def run(bot, guild, uid, operation, body):
    actor = await administrator(guild, uid)
    if operation == "social":
        cfg = (await control.get_control_settings(guild.id))["config"]
        action = body.get("action")
        talk = cfg["talk_channel"]
        cid = talk.get("public_channel_id")
        if action == "preview":
            # Preview the draft style without Discord dispatch, history or tools.
            cid = cid or talk.get("channel_id")
            channel = source_channel(guild, actor, cid)
            if not runtime.access_allowed(cfg, actor, channel)[0]:
                raise AccessDenied("channel_denied")
            prompt = body.get("prompt")
            if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= ai.MAX_TEST_PROMPT:
                raise Notice("اكتب رسالة تجريبية من حرف إلى 1200 حرف.")
            draft = social.normalize(body.get("style"))
            cog = bot.get_cog("AITools")
            if cog is None:
                raise Notice("وحدة A1 غير محمّلة.")
            started = time.monotonic()
            answer = await ai.generate_response(
                cog._current_http_session(), guild.id, uid, channel.id, prompt,
                public_chat=True, social_preview=draft, include_memories=False,
                mode=cfg.get("mode", "CHAT"),
                audit_action="AIGES SOCIAL preview", role_ids=[r.id for r in actor.roles],
            )
            return {"message": answer, "latency_ms": round((time.monotonic()-started)*1000)}
        if action not in {"stats", "memory", "forget", "identity_lookup", "identity_self", "identity_clear"}:
            raise Notice("طلب SOCIAL غير مدعوم.")
        if not cid:
            if action == "stats":
                return {"metrics": social.ATTENTION.snapshot((guild.id, 0)), "memory": None}
            raise Notice("اختر قناة السوالف واحفظ إعداداتها أولًا.")
        channel = source_channel(guild, actor, cid)
        if action in {"identity_lookup", "identity_self", "identity_clear"}:
            if not runtime.access_allowed(cfg, actor, channel)[0]:
                raise AccessDenied("channel_denied")
            if action == "identity_clear":
                if body.get("confirm") is not True:
                    raise Notice("أكّد حذف اسمك الاجتماعي.")
                store = runtime.CONVERSATION_STATE
                async with store.mutation_lock_for(guild.id, uid):
                    await social_identity.save_alias(guild.id, channel.id, uid, "", 0)
                return {"message": "حذف اسمك الاجتماعي في قناة السوالف."}
            sc = social.settings(cfg)
            mem = cfg.get("memory", {})
            if not (sc["identity_memory"] and sc["memory"] and sc["personalization"]
                    and mem.get("enabled", True) and mem.get("user_memory_enabled", True)
                    and mem.get("retrieval_enabled", True)
                    and cfg.get("retention", {}).get("conversation_days", 7)):
                raise Notice("استرجاع الأسماء الاجتماعية متوقف.")
            if action == "identity_self":
                profile = await intelligence.load_user_profile(guild.id, uid)
                name = social_identity.channel_alias(profile, channel.id)
                return {"message": ("اسمك المعلن: " + name) if name else "لا يوجد اسم اجتماعي محفوظ."}
            name = social_identity.valid_preferred_name(body.get("name"))
            if not name:
                raise Notice("اكتب اسمًا صالحًا للبحث.")
            matches = await social_identity.find_members(guild, channel, name)
            return {"message": " | ".join(m.display_name for m in matches) or "لا يوجد اسم معلن مطابق في هذه القناة."}
        if action == "stats":
            return {"metrics": social.ATTENTION.snapshot((guild.id, channel.id)),
                    "memory": await persistence.public_social_stats(guild.id, channel.id, uid)}
        if action == "memory":
            turns = await persistence.load_turns(guild.id, channel.id, uid, "public_chat", limit=10)
            return {"turns": turns, "message": "هذه محادثاتك أنت في قناة السوالف المحددة."}
        if body.get("confirm") is not True:
            raise Notice("أكّد حذف سياقك الشخصي أولًا.")
        store = runtime.CONVERSATION_STATE
        async with store.lock_for((guild.id, channel.id, uid)):
            async with store.mutation_lock_for(guild.id, uid):
                deleted = await persistence.forget_public_social(guild.id, channel.id, uid)
                profile = await intelligence.load_user_profile(guild.id, uid)
                if str((profile.get("preferences") or {}).get("social_name_channel")) == str(channel.id):
                    await social_identity.save_alias(guild.id, channel.id, uid, "", 0)
        return {"turns": [], "deleted": deleted, "message": "تم حذف سياق سوالفك الشخصي في هذه القناة فقط."}
    if operation == "inventory":
        reviewed = command_catalog.build_reviewed_command_catalog(bot)
        rows = tools.inventory(bot, guild, reviewed)
        links = sum(" → " in row for row in rows)
        policies = await database.get_command_policies(guild.id)
        aliases = [f"alias {alias} → {name}" + ("" if rule.get("enabled", True) else " (معطّل)")
                   for name, rule in policies.items() for alias in rule.get("aliases", [])]
        shortcuts = await database.get_shortcuts(guild.id)
        entries = [f"shortcut {s['trigger']} → {s['target_type']} {s['target']}" for s in shortcuts]
        return {"commands": rows + sorted(aliases) + entries,
                "message": (f"{len(rows)} أمرًا محمّلًا · {links} ارتباطًا بأدوات وخدمات A1"
                            f" · {len(aliases)} اسمًا من إعدادات السيرفر · {len(entries)} اختصارًا مفعّلًا")}
    if operation == "build" and body.get("action") == "preview":
        cfg = (await control.get_control_settings(guild.id))["config"]
        steps = layout_steps(body)
        return {"message": builder.preview(builder.page(steps, [], cfg))}
    cog = bot.get_cog("AITools")
    if not cog:
        raise Notice("وحدة A1 غير محمّلة على البوت.")
    if operation == "commands" and body.get("action") == "list":
        items = await cog.custom.store.listing(guild.id)
        return {"commands": [dict(item, owner=str(item["owner"])) for item in items]}
    if operation == "jobs" and body.get("action") == "list":
        return await jobs(cog.scheduler, guild, actor, body)
    channel = source_channel(guild, actor, body["channel"])
    policy = {"jobs": "p1jobs", "commands": "p1commands", "diagnostics": "p1check",
              "forget": "p1memory"}.get(operation)
    if policy:
        await ensure_command_policy(guild.id, policy, actor, channel.id)
    if operation == "commands":
        return await command_change(cog.custom, guild, actor, channel, body)
    if operation == "jobs":
        return await jobs(cog.scheduler, guild, actor, body, channel)
    if operation == "forget":
        key = (guild.id, channel.id, uid)
        store = runtime.CONVERSATION_STATE
        async with store.lock_for(key):
            async with store.mutation_lock_for(guild.id, uid):
                store.clear_channel(key)
                await control.clear_pending_action_context(*key)
                await persistence.forget_conversation_user(guild.id, uid, channel_id=channel.id)
        return {"message": "مُسح سياق محادثتك وطلب التوضيح من القناة المحددة."}
    if operation == "diagnostics":
        return await diagnostics(cog.server_audit, guild, uid, channel, body)
    if operation == "report" and body["kind"] in services.REPORTS:
        actor = await cog.services.authorize(guild, channel, uid, body["kind"])
        return {"message": await cog.services.report(guild, actor, body["kind"])}
    if operation == "build":
        if body.get("action") == "review":
            steps = layout_steps(body)
            turn, cfg = await cog.media.fresh(guild, channel, uid, write=True)
            if await control.get_pending_action_context(guild.id, channel.id, uid):
                raise Notice("أكمل طلب التوضيح في القناة قبل إرسال مخطط جديد.")
            return {"message": await cog._run_action_request(
                guild, turn.author, channel, "مخطط لوحة A1", cfg, source="p1_agent",
                forced_tool="build_layout", local_steps=steps)}
    if operation == "preview":
        prompt = body["prompt"]
        if not isinstance(prompt, str) or not 0 < len(prompt.strip()) <= ai.MAX_TEST_PROMPT:
            raise Notice("اكتب رسالة من حرف إلى 1200 حرف.")
        cfg = (await control.get_control_settings(guild.id))["config"]
        if not runtime.access_allowed(cfg, actor, channel)[0]:
            raise AccessDenied("channel_denied")
        # Pure generation. Never call Discord dispatch, plan or execute tools.
        answer = await ai.generate_response(
            cog._current_http_session(), guild.id, uid, channel.id, prompt,
            audit_action="A1 dashboard preview", include_memories=False,
            preview_personality=body.get("personality"), role_ids=[r.id for r in actor.roles],
            context={"channel": {"id": str(channel.id)}, "user_profile": {}})
        return {"message": answer}
    raise Notice("طلب غير مدعوم.")
