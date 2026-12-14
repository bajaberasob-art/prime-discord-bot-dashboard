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
    rows = await s.rows(
        """SELECT * FROM prime_arcade_rankings
        WHERE guild_id=? AND user_id=? AND season=?""",
        s.guild,
        uid,
        season,
    )
    rank = rows[0] if rows else {}
    wins, games = rank.get("wins", 0), rank.get("matches", 0)
    active = await s.rows(
        """SELECT COUNT(*) AS days,coalesce(sum(text_xp+voice_xp),0) AS xp
        FROM level_xp_daily WHERE guild_id=? AND user_id=? AND day_utc LIKE ?""",
        s.guild,
        uid,
        season + "%",
    )
    days = active[0]["days"]
    tier = min(50, games + wins + days)
    titles = ["عضو برايم"] + [
        title
        for title, ok in [
            ("بطل الأسبوع", await s.get("champion", uid)),
            ("الوفي", lv.get("current_streak", 0) >= 7),
            ("صوت المجتمع", lv.get("total_voice_seconds", 0) >= 36000),
            ("المنافس", games >= 1),
            ("بطل الساحة", wins >= 10),
            ("نجم الموسم", tier >= 30),
            ("الأسطورة", tier == 50),
            ("المستكشف", await s.get("interest", uid)),
            ("حلّال الألغاز", await s.get("solved", uid)),
        ]
        if ok
    ]
    return dict(
        season=season,
        games=games,
        wins=wins,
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


async def play(s, uid, op, arg):
    now = int(time.time())
    if op == "رفيق":
        from prime_games.registry import registry
        from prime_games.arcade_settings import is_enabled

        game = registry.get(clean(arg, 22)).key
        require(await is_enabled(s.db, s.guild, game), "اللعبة متوقفة")
        await s.drop("pair", uid)
        for other, entry in (await s.items("queue")).items():
            if other != str(uid) and entry["until"] > now and entry["game"] == game:
                await s.drop("queue", other)
                await s.drop("queue", uid)
                await s.put("pair", uid, [other, game, now + 600])
                await s.put("pair", other, [str(uid), game, now + 600])
                return f"وجدت لك لاعباً <@{other}> · {game}"
        await s.put("queue", uid, dict(game=game, until=now + 600))
        return "أضفتك للبحث عشر دقائق. افتح «نتيجة» لمتابعة الطلب."
    if op == "نتيجة":
        pair = await s.get("pair", uid)
        return (
            f"{pair[1]} · <@{pair[0]}>"
            if pair and pair[2] > now
            else "لا توجد مطابقة نشطة"
        )
    if op == "منافس":
        rival = await s.rows(
            """SELECT CASE WHEN first_id=? THEN second_id ELSE first_id END rival,
            count(*) games,sum(CASE WHEN winner_id=? THEN 1 ELSE 0 END) wins
            FROM prime_arcade_ranked_matches r JOIN prime_game_sessions g ON r.session_id=g.id
            WHERE r.guild_id=? AND g.guild_id=? AND r.rated_at IS NOT NULL AND ? IN(first_id,second_id)
            GROUP BY rival ORDER BY games DESC LIMIT 1""",
            uid,
            uid,
            s.guild,
            s.guild,
            uid,
        )
        return (
            "ما عندك مواجهات مصنّفة بعد"
            if not rival
            else "<@{rival}> · {games} مباريات · {wins} انتصارات لك".format(**rival[0])
        )
    ident = number(arg.split()[0] if arg else "", 2**63 - 1)
    games = await s.rows(
        "SELECT * FROM prime_game_sessions WHERE guild_id=? AND id=?", s.guild, ident
    )
    require(games, "المباراة غير متاحة")
    g = games[0]
    players = list(map(int, json.loads(g["players_json"])))
    if op == "جمهور":
        rows = await s.rows(
            """SELECT kind,json_extract(payload,'$') player,count(*) n
            FROM prime_community_state WHERE guild_id=? AND kind IN ('vote','cheer')
            AND ref LIKE ? GROUP BY kind,player""",
            s.guild,
            f"{ident}:%",
        )
        return (
            "\n".join(
                ("تشجيع" if r["kind"] == "cheer" else "توقع")
                + " · <@"
                + r["player"]
                + "> · "
                + str(r["n"])
                for r in rows
            )
            or "لا توجد أصوات"
        )
    if op == "إعادة":
        require(
            uid in players and g["status"] == "finished",
            "الإعادة للاعبين بعد انتهاء المباراة",
        )
        moves = await s.rows(
            """SELECT turn,actor_id,move FROM prime_match_timeline
            WHERE guild_id=? AND session_id=? ORDER BY turn LIMIT 80""",
            s.guild,
            ident,
        )
        return (
            "\n".join(
                f"{m['turn']} · <@{m['actor_id']}> · {m['move'].partition('|')[0]}"
                for m in moves
            )
            or "لا يوجد تسجيل لهذه المباراة"
        )
    require(g["status"] == "active" and uid not in players and len(arg.split()) == 2)
    target = number(arg.split()[1], 2**63 - 1)
    require(target in players)
    await s.put("cheer" if op == "شجع" else "vote", f"{ident}:{uid}", str(target))
    return "تم تسجيل اختيارك دون رهان"


async def member(s, uid, op, arg, cfg):
    if op in ("نائب", "شعار", "خزينة", "فريقي"):
        from .teams import team_action

        return await team_action(s, uid, op, arg)
    if op in ("السوق", "مقتنياتي", "بيع", "شراء", "هدية", "مشروع", "إصدار"):
        return await trading(s, uid, op, arg, cfg)
    if op in ("منافس", "رفيق", "نتيجة", "إعادة", "شجع", "توقع", "جمهور"):
        return await play(s, uid, op, arg)
    if op in ("نبذة", "اهتمام"):
        await s.put("bio" if op == "نبذة" else "interest", uid, clean(arg, 100))
        return "تم الحفظ. جرّب «رفيق اسم اللعبة» ثم «هويتي»."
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
    if op == "الحرب":
        return await standings(s)
    if op == "لغز":
        require(cfg["question"], "لا يوجد لغز حالياً")
        import hashlib

        questions = cfg["question"].split("|")
        answers = cfg["answer"].split("|")
        puzzle = hashlib.sha256(
            (cfg["question"] + "\n" + cfg["answer"]).encode()
        ).hexdigest()
        state = await s.get("puzzle", uid, {})
        pos = state["step"] if state.get("key") == puzzle else 0
        if pos == len(questions):
            return "أكملت هذه السلسلة"
        if arg:
            require(
                arg.strip().casefold() == answers[pos].strip().casefold(),
                "جرّب إجابة أخرى",
            )
            pos += 1
            await s.put("puzzle", uid, dict(key=puzzle, step=pos))
            if pos == len(questions):
                await s.put("solved", uid, True)
                return "فتحت لقب حلّال الألغاز"
        return f"{pos+1}/{len(questions)} • {questions[pos].strip()}"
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
            f"{p['games']} مباريات مصنّفة · {p['wins']} انتصارات\n"
            f"PASS {p['tier']}/50 · استلام عند 1، 5، 10، 15، 20، 30، 50\n"
            + " • ".join(p["titles"])
        )
    raise ValueError("اختر إحدى الخدمات في دليل برايم")


async def standings(s, offset=0):
    rows = await s.rows(
        """SELECT json_extract(t.payload,'$') team,count(*) wins
        FROM prime_game_sessions g JOIN prime_community_state t
        ON t.guild_id=g.guild_id AND t.kind='team' AND t.ref=cast(g.winner_id AS TEXT)
        JOIN prime_arcade_ranked_matches r ON r.guild_id=g.guild_id AND r.session_id=g.id
        WHERE g.guild_id=? AND r.rated_at IS NOT NULL AND g.updated_at >= datetime('now',?)
        AND g.updated_at<datetime('now',?) AND t.stamp/1000000000 <= unixepoch(g.updated_at)
        GROUP BY team ORDER BY wins DESC,team LIMIT 10""",
        s.guild,
        f"-{7+offset} days",
        f"-{offset} days",
    )
    return (
        "\n".join(f"{r['team']} · {r['wins']}" for r in rows)
        or "لا توجد انتصارات مصنّفة للفرق خلال الفترة"
    )
