"""Member journeys, social play and serialised collectibles."""

import json
import time
from datetime import datetime, timezone
from .store import require, number, clean


async def profile(s, uid):
    levels = await s.rows(
        "SELECT * FROM user_levels WHERE guild_id=? AND user_id=?", s.guild, uid
    )
    lv = levels[0] if levels else {}
    season = datetime.now(timezone.utc).strftime("%Y-%m")
    active = await s.rows(
        """SELECT COUNT(*) AS days,coalesce(sum(text_xp+voice_xp),0) AS xp
        FROM level_xp_daily WHERE guild_id=? AND user_id=? AND day_utc LIKE ?""",
        s.guild,
        uid,
        season + "%",
    )
    days = active[0]["days"]
    tier = min(50, days + active[0]["xp"] // 1000)
    titles = ["عضو إيجوس"] + [
        title
        for title, ok in [
            ("الوفي", lv.get("current_streak", 0) >= 7),
            ("صوت المجتمع", lv.get("total_voice_seconds", 0) >= 36000),
            ("نجم الموسم", tier >= 30),
            ("الأسطورة", tier == 50),
            ("المستكشف", await s.get("interest", uid)),
        ]
        if ok
    ]
    return dict(
        season=season,
        level=lv.get("text_level", 0),
        days=days,
        xp=active[0]["xp"],
        tier=tier,
        titles=titles,
        title=await s.get("title", uid),
        clan=await s.get("team", uid),
        bio=await s.get("bio", uid, ""),
        interest=await s.get("interest", uid, ""),
    )


async def trading(s, uid, op, arg, cfg):
    if op == "مشروع":
        key = cfg["project"]
        require(key, "لا يوجد مشروع نشط")
        total = await s.get("fund", key, 0)
        goal = cfg["goal"]
        if arg:
            amount = number(arg)
            require(total + amount <= goal, "المساهمة تتجاوز المتبقي")
            await s.money(uid, -amount, uid, "community_project", key)
            total += amount
            await s.put("fund", key, total)
        return f"{key} · {total}/{goal} نقطة" + (
            " · اكتمل الهدف 🏆" if total >= goal else ""
        )
    if op == "إصدار":
        edition = cfg["edition"]
        require(edition, "لا يوجد إصدار متاح")
        serial = 1 + await s.get("serial", edition, 0)
        require(serial <= cfg["stock"], "نفدت النسخ")
        await s.money(uid, -cfg["price"], uid, "edition", edition)
        await s.put("serial", edition, serial)
        key = str(time.time_ns())
        await s.put(
            "item", key, dict(owner=str(uid), name=f"{edition} #{serial:03}", price=0)
        )
        return f"اقتنيت {edition} #{serial:03} · {key}"
    if op in ("السوق", "مقتنياتي"):
        field, value = ("price", None) if op == "السوق" else ("owner", str(uid))
        rows = await s.rows(
            """SELECT ref,payload FROM prime_community_state WHERE guild_id=?
            AND kind='item' AND ((?='price' AND json_extract(payload,'$.price')>0)
            OR (?='owner' AND json_extract(payload,'$.owner')=?)) ORDER BY stamp DESC LIMIT 16 OFFSET ?""",
            s.guild,
            field,
            field,
            value,
            16 * (number(arg or 1) - 1),
        )
        return (
            "\n".join(
                f"{r['ref']} · {json.loads(r['payload'])['name']} · {json.loads(r['payload'])['price']}"
                for r in rows
            )
            or "لا توجد مقتنيات"
        )
    key, _, value = arg.partition(" ")
    item = await s.get("item", key)
    require(item, "المقتنى غير متاح")
    owner = int(item["owner"])
    if op == "شراء":
        price = number(value)
        require(owner != uid and price == item["price"], "راجع سعر العرض والملكية")
        await s.money(uid, -price, uid, "collectible_buy", key)
        await s.money(owner, price, uid, "collectible_sale", key)
        item.update(owner=str(uid), price=0)
    else:
        require(owner == uid, "المقتنى ليس في حسابك")
        if op == "بيع":
            item["price"] = number(value, minimum=0)
        else:
            require(value != str(uid) and value.isdigit(), "اختر مستلماً آخر")
            item.update(owner=value, price=0)
    await s.put("item", key, item)
    await s.put(
        "transfer", time.time_ns(), [key, str(owner), item["owner"], op, str(uid)]
    )
    return f"تم تحديث {item['name']} · {op}"




async def member(s, uid, op, arg, cfg):
    if op in ("نائب", "شعار", "خزينة", "فريقي"):
        from .teams import team_action

        return await team_action(s, uid, op, arg)
    if op in ("السوق", "مقتنياتي", "بيع", "شراء", "هدية", "مشروع", "إصدار"):
        return await trading(s, uid, op, arg, cfg)
    if op in ("نبذة", "اهتمام"):
        await s.put("bio" if op == "نبذة" else "interest", uid, clean(arg, 100))
        return "تم الحفظ. جرّب «هويتي»."
    if op == "خصوصية":
        fields = {
            "نبذة": "bio",
            "فريق": "clan",
            "مستوى": "level",
            "إحصاءات": "stats",
            "لقب": "title",
        }
        require(
            all(x in fields for x in arg.split()), "اكتب أسماء الحقول التي تريد إخفاءها"
        )
        await s.put("hidden", uid, [fields[x] for x in arg.split()])
        return "الحقول المخفية • " + (arg or "لا شيء")
    if op == "انسني":
        for key in ("bio", "interest", "title", "public", "queue", "pair"):
            await s.drop(key, uid)
        return "حذفت التفضيلات وأخفيت الصفحة"
    if op == "كلان" or op == "انضم":
        name = clean(arg, 22).casefold()
        require(not await s.get("team", uid), "غادر فريقك أولاً")
        leader = await s.get("leader", name)
        if op == "كلان":
            require(not leader, "اسم محجوز")
            await s.put("generation", name, 1 + await s.get("generation", name, 0))
            await s.put("leader", name, str(uid))
        else:
            require(leader, "الفريق غير موجود")
        await s.put("team", uid, name)
        return f"فريقك الآن {name}"
    if op == "غادر":
        name = await s.get("team", uid)
        require(name, "لست في فريق")
        await s.drop("team", uid)
        if await s.get("leader", name) == str(uid):
            others = await s.rows(
                """SELECT ref FROM prime_community_state WHERE guild_id=? AND kind='team'
                AND json_extract(payload,'$')=? ORDER BY stamp LIMIT 1""",
                s.guild,
                name,
            )
            if others:
                await s.put("leader", name, others[0]["ref"])
            else:
                await s.drop("leader", name)
        return "غادرت الفريق"
    p = await profile(s, uid)
    if op == "لقب":
        require(arg in p["titles"], "اللقب غير مفتوح")
        await s.put("title", uid, arg)
        return "تم اختيار اللقب"
    if op == "استلام":
        tier = number(arg, 50)
        require(
            tier in (1, 5, 10, 15, 20, 30, 50) and tier <= p["tier"], "المستوى غير متاح"
        )
        key = f"{p['season']}:{uid}:{tier}"
        require(not await s.get("pass", key), "استلمت المكافأة سابقاً")
        await s.put("pass", key, True)
        await s.money(uid, tier * cfg["reward"], uid, "prime_pass", key)
        await s.put(
            "item",
            time.time_ns(),
            dict(owner=str(uid), price=0, name=f"وسام {p['season']} • {tier}"),
        )
        return f"استلمت الوسام و{tier*cfg['reward']} نقطة"
    if op == "نشر":
        require(
            arg == "أوافق",
            "اكتب نشر أوافق لإظهار نبذتك ولقبك وفريقك ومستواك وإحصاءات الشهر للعامة",
        )
        await s.put("public", uid, True)
        return f"/u/{s.guild}/{uid}"
    if op == "إخفاء":
        await s.drop("public", uid)
        return "تم إخفاء صفحتك"
    if op in ("هويتي", "ملخص", "الموسم"):
        return (
            f"**{p['season']} · {p['title'] if p['title'] in p['titles'] else p['titles'][-1]}**\n"
            f"{p['bio']}\nفريقك {p['clan'] or '—'} · اهتمامك {p['interest'] or '—'}\n"
            f"المستوى {p['level']} · {p['days']} أيام نشطة · {p['xp']} XP\n"
            f"PASS {p['tier']}/50 · استلام عند 1، 5، 10، 15، 20، 30، 50\n"
            + " • ".join(p["titles"])
        )
    raise ValueError("اختر إحدى الخدمات في دليل إيجوس")


