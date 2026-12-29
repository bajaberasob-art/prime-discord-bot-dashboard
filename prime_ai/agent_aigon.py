"""Bounded local requests for AIGON shop, gifts and guild treasury."""
import re
import time

from aigon import store, treasury
from aigon.market import check_gradient, check_role, label
from aigon.panel import terms
from .errors import AccessDenied
from .agent_security import guard_targets

READS = {"aigon_item", "aigon_catalog", "aigon_history", "aigon_vault", "aigon_missions"}
MEMBER_WRITES = {"aigon_gift", "aigon_claim"}
WRITES = {"aigon_edit", "aigon_gift", "aigon_fund", "aigon_reward",
          "aigon_new_mission", "aigon_stop_mission", "aigon_claim"}
SERVICES = {key: "store" if key in {"aigon_item","aigon_catalog","aigon_history","aigon_edit","aigon_gift"}
            else "economy" for key in READS | WRITES}
OWNER_ONLY = {"aigon_history","aigon_edit","aigon_vault","aigon_fund","aigon_reward",
              "aigon_new_mission","aigon_stop_mission"}

ITEM = r"(?:ال)?(?:لون #?([1-9][0-9]{0,2})|رتب[هة] <@&([1-9][0-9]{14,18})>)"
MEMBER = r"<@!?([1-9][0-9]{14,18})>"
AMOUNT = r"([0-9]{1,10})"
MISSION = r"([1-9][0-9]{14,18})"


def product(first, second):
    return first or "r" + second


def parse(prompt):
    from .agent_services import Request, norm
    if len(prompt) > 220 or "\n" in prompt:
        return
    text = norm(prompt)
    lookup = text.rstrip("؟? .")
    for phrase, kind in {
        "متجر ايغون":"aigon_catalog", "اعرض متجر ايغون":"aigon_catalog", "الوان ايغون":"aigon_catalog",
        "سجل ايغون":"aigon_history", "رصيد الخزينه":"aigon_vault", "رصيد الخزينة":"aigon_vault",
        "مهام ايغون":"aigon_missions", "اعرض مهام ايغون":"aigon_missions",
    }.items():
        if lookup == phrase:
            return Request(kind)
    if lookup in {"عروض ايغون","مقتنياتي ايغون","مفضلة ايغون","رصيدي ايغون"}:
        return Request("aigon_catalog", ({"عروض ايغون":"deals","مقتنياتي ايغون":"owned","مفضلة ايغون":"favorite","رصيدي ايغون":"wallet"}[lookup],))
    if lookup in {"رتب ايغون", "اعرض رتب ايغون", "الوان ايغون الخاصة", "الوان ايغون الخاصه"}:
        return Request("aigon_catalog", ("roles" if "رتب" in lookup else "custom",))
    if match := re.fullmatch(r"(?:سعر|تفاصيل) " + ITEM + r" (?:في )?ايغون", lookup):
        return Request("aigon_item", (product(*match.groups()),))
    if match := re.fullmatch(r"(?:عدل|غير|حدد) (سعر|مدة) " + ITEM + r" (?:في )?ايغون (?:الي )?" + AMOUNT, text):
        field, first, second, value = match.groups()
        return Request("aigon_edit", (product(first,second), "price" if field == "سعر" else "days", int(value)))
    if match := re.fullmatch(r"(فعل|عطل) " + ITEM + r" (?:في )?ايغون", text):
        return Request("aigon_edit", (product(match[2],match[3]), "enabled", match[1] == "فعل"))
    if match := re.fullmatch(r"(?:اهدي|اهد) " + ITEM + r" (?:في )?ايغون (?:الي |ل ?)?" + MEMBER, text):
        return Request("aigon_gift", (product(match[1],match[2]), int(match[3])))
    if match := re.fullmatch(r"مول خزين[هة] ايغون " + AMOUNT, text):
        return Request("aigon_fund", (int(match[1]),))
    if match := re.fullmatch(r"(?:كافئ|كافي) " + MEMBER + r" من خزين[هة] ايغون " + AMOUNT, text):
        return Request("aigon_reward", (int(match[1]),int(match[2])))
    if match := re.fullmatch(r"(?:سوي|انشئ) مهم[هة] ايغون مستوي (كتابي|صوتي) ([0-9]{1,5}) بمكافا[هة] " + AMOUNT, text):
        return Request("aigon_new_mission", ("text" if match[1]=="كتابي" else "voice", int(match[2]), int(match[3])))
    if match := re.fullmatch(r"(استلم|اوقف) مهم[هة] ايغون " + MISSION, text):
        return Request("aigon_claim" if match[1]=="استلم" else "aigon_stop_mission",(int(match[2]),))


def track_name(track):
    return "كتابي" if track == "text" else "صوتي"


async def snapshot(service, guild, channel, actor, req, config):
    if req.kind in OWNER_ONLY and actor.id != guild.owner_id:
        raise AccessDenied("aigon_owner")
    market = service.cog.bot.get_cog("Economy")
    if not market:
        raise store.ShopError("وحدة الاقتصاد غير متاحة.")
    kind = req.kind
    if kind in READS:
        return None
    if kind == "aigon_edit":
        key, field, value = req.args
        shop = await store.shop(guild.id)
        rule = shop["items"].get(key)
        if not rule:
            raise store.ShopError("المنتج غير موجود في آيغون.")
        if field == "days" and not key.startswith("r"):
            raise store.ShopError("المدة للرتب فقط.")
        if field == "enabled" and value and key.startswith("r"):
            role = guild.get_role(int(key[1:]))
            await check_role(guild, role)
            guard_targets(guild, actor, guild.me, kind, {"role":role}, channel, config["safety"])
            if role.id in (await store.roles(guild.id)).values():
                raise store.ShopError("هذه الرتبة مخصصة للمتجر.")
        result = {**rule, field:value}
        store.validate({**shop["items"], key:result})
        return (shop["revision"], rule, result)
    if kind in {"aigon_fund","aigon_reward","aigon_new_mission"} and not 1 <= req.args[-1] <= 1_000_000_000:
        raise store.ShopError("المبلغ بين 1 ومليار آيغون.")
    if kind == "aigon_new_mission" and not 1 <= req.args[1] <= 10_000:
        raise store.ShopError("المستوى المطلوب بين 1 و10000.")
    if kind == "aigon_gift" and not config.get("agent", {}).get("economy", True):
        raise AccessDenied("aigon_economy_disabled")
    if kind in {"aigon_gift","aigon_reward"}:
        uid = req.args[-1] if kind == "aigon_gift" else req.args[0]
        member = await guild.fetch_member(uid)
        if member.bot or member.guild.id != guild.id or (kind == "aigon_gift" and uid == actor.id):
            raise store.ShopError("اختر عضوًا مؤهلًا في السيرفر.")
        guard_targets(guild, actor, guild.me, kind, {"member":member}, channel, config["safety"])
        if kind == "aigon_gift":
            key = req.args[0]
            shop = await store.shop(guild.id)
            rule = shop["items"].get(key, {})
            check_gradient(guild, rule)
            if key.startswith("r"):
                role = guild.get_role(int(key[1:]))
                await check_role(guild, role)
                guard_targets(guild, actor, guild.me, kind, {"role":role}, channel, config["safety"])
            role_ids = {str(role.id) for role in member.roles}
            cost = await store.quote(guild.id,uid,key,shop["revision"], role_ids)
            return (shop["revision"],cost,label(guild,key,rule),rule.get("days",0))
    if kind in {"aigon_claim","aigon_stop_mission"}:
        for row in await treasury.missions(guild.id):
            if row["id"] == req.args[0]:
                return dict(row)
        raise store.ShopError("المهمة غير نشطة في هذا السيرفر.")
    return req.args


def preview(req, state):
    from .agent_services import clean
    if req.kind in READS:
        return "اعرض نتيجة آيغون لك وحدك."
    if state is None:
        raise store.ShopError("المهمة غير نشطة في هذا السيرفر.")
    args = req.args
    if req.kind == "aigon_edit":
        names = {"price":"السعر بالآيغون", "days":"المدة بالأيام", "enabled":"الإتاحة"}
        return f"تعديل {names[args[1]]} للمنتج {args[0]} إلى {args[2] if args[1] != 'enabled' else ('متاح' if args[2] else 'متوقف')}."
    if req.kind == "aigon_gift":
        duration = f" · {state[3]} يومًا" if state[3] else ""
        return f"إهداء {clean(state[2])} إلى <@{args[1]}> مقابل {state[1]:,} AG من محفظتك{duration}."
    if req.kind == "aigon_fund":
        return f"إيداع {args[0]:,} AG من محفظتك في خزينة السيرفر."
    if req.kind == "aigon_reward":
        return f"صرف {args[1]:,} AG من الخزينة إلى <@{args[0]}>."
    if req.kind == "aigon_new_mission":
        return f"إنشاء مهمة بلوغ المستوى {track_name(args[0])} {args[1]} · المكافأة {args[2]:,} AG من الخزينة لكل مستحق."
    action = "استلام مكافأة" if req.kind=="aigon_claim" else "إيقاف"
    return f"{action} مهمة {state['id']} · {state['reward']:,} AG."


async def execute(service, it, actor, req, expected, config):
    from .agent_services import clean, Notice
    guild, channel, kind = it.guild, it.channel, req.kind
    current = await snapshot(service,guild,channel,actor,req,config)
    if kind in WRITES and current != expected:
        raise Notice("تغيّر الطلب بعد المعاينة. أعد الطلب.")
    if kind in WRITES and await service.cog._take_action_rate_limits(guild, actor, kind, config):
        raise Notice("انتظر قليلًا قبل طلب إجراء آخر.")
    args = req.args
    if kind == "aigon_vault":
        return f"رصيد خزينة السيرفر · {await treasury.balance(guild.id):,} AG"
    if kind == "aigon_missions":
        rows = await treasury.missions(guild.id)
        return "\n".join(f"{r['id']} · مستوى {track_name(r['track'])} {r['level']} · {r['reward']:,} AG" for r in rows) or "لا توجد مهام نشطة."
    if kind == "aigon_history":
        rows = (await store.history(guild.id,"all"))[:10]
        states = {"complete":"مكتمل","refunded":"ملغى","sending":"قيد التسليم","reserved":"محجوز"}
        return "\n".join(f"{r['id']} · المنتج {r['product']} · {r['cost']:,} AG · {states[r['state']]}" for r in rows) or "لا توجد عمليات."
    if kind in {"aigon_catalog","aigon_item"}:
        shop = await store.shop(guild.id)
        if not shop["message"]:
            return "لوحة آيغون غير منشورة حاليًا."
        roles = {str(role.id) for role in actor.roles}
        items = [(key,rule) for key,rule in shop["items"].items() if rule["enabled"] and store.eligible(rule,roles)]
        if kind == "aigon_item":
            items = [(key,rule) for key,rule in items if key == args[0]]
        elif args == ("wallet",):
            summary = await store.member_summary(guild.id,actor.id)
            return f"رصيدك في آيغون: {summary['balance']:,} AG"
        elif args == ("deals",):
            items = [(key,rule) for key,rule in items if rule.get("sale_until",0)>time.time()]
        elif args in (("owned",),("favorite",)):
            keys = await store.inventory(guild.id,actor.id) if args == ("owned",) else await store.preferences(guild.id,actor.id,"favorite")
            items = [(key,rule) for key,rule in items if key in keys]
        elif args == ("roles",):
            items = [(key,rule) for key,rule in items if key.startswith("r") or key == "personal"]
        elif args == ("custom",):
            items = [(key,rule) for key,rule in items if rule.get("hex") or rule.get("requires_role")]
        else:
            items.sort(key=lambda item: (not (item[0].startswith("r") or item[1].get("hex")), item[0]))
        if len(items) > 15:
            heading = f"أول 15 منتج من {len(items)}"
        else:
            heading = "منتجات آيغون" if items else "لا توجد منتجات متاحة لك هنا."
        lines = []
        for key,rule in items[:15]:
            try:
                cost = await store.quote(guild.id,actor.id,key,shop["revision"],roles)
                detail = f"{cost:,} AG"
            except store.ShopError as exc:
                detail = str(exc)
            lines.append(f"{clean(rule.get('name') or label(guild,key,rule))} · السعر الحالي: {detail}")
        lines.append(f"[لوحة آيغون](https://discord.com/channels/{guild.id}/{shop['channel']}/{shop['message']})")
        return "\n".join([heading, *lines])
    economy = service.cog.bot.get_cog("Economy")
    if kind == "aigon_edit":
        key = args[0]
        async with economy.market.locks[guild.id]:
            shop = await store.shop(guild.id)
            await store.save(guild.id,actor.id,current[0],{**shop["items"],key:current[2]})
        return f"حُفظ تعديل المنتج {key}."
    if kind == "aigon_gift":
        return await economy.market.checkout(guild,args[1],it.id,args[0],current[0],current[1],payer=actor.id)
    if kind in {"aigon_fund","aigon_reward"}:
        uid, amount = (actor.id,args[0]) if kind=="aigon_fund" else args
        await treasury.move(it.id,guild.id,actor.id,uid,amount,kind=="aigon_fund")
        return f"تمت العملية · {amount:,} AG."
    if kind == "aigon_new_mission":
        await treasury.create(guild.id,it.id,*args)
        return f"تم إنشاء المهمة {it.id}."
    if kind == "aigon_stop_mission":
        await treasury.stop(guild.id,args[0])
        return "تم إيقاف المهمة."
    reward = await treasury.claim(it.id,guild.id,actor.id,args[0])
    return f"استلمت {reward:,} AG من خزينة السيرفر."
