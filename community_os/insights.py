import time
from .store import require, clean, number
from .member import standings
from command_policy_service import ensure_command_policy, CommandPolicyDenied


async def world(s):
    return await s.rows("""WITH eligible AS (SELECT guild_id FROM prime_community_state
        WHERE kind='config' AND json_extract(payload,'$.enabled')=1 AND json_extract(payload,'$.world')=1)
        SELECT cast(CASE WHEN winner_id=player_one THEN guild_one ELSE guild_two END AS TEXT) server,
        count(*) wins FROM prime_arcade_world_matches WHERE status='finished'
        AND guild_one IN eligible AND guild_two IN eligible AND guild_one!=guild_two
        AND winner_id IS NOT NULL AND updated_at>=datetime('now','start of month')
        GROUP BY server ORDER BY wins DESC,server LIMIT 10""")


async def bulletin(s):
    rows = await s.rows(
        """SELECT game_key,count(*) n FROM prime_game_sessions
        WHERE guild_id=? AND status='finished' AND updated_at>=datetime('now','-7 days')
        GROUP BY game_key ORDER BY n DESC LIMIT 4""",
        s.guild,
    )
    games = " • ".join(f"{r['game_key']} × {r['n']}" for r in rows) or "ابدأ أول مواجهة"
    return f"ألعاب الأسبوع\n{games}\n\nترتيب الفرق\n" + await standings(s)


async def metrics(s):
    gid = s.guild
    supply = (
        await s.rows(
            "SELECT coalesce(sum(balance+bank),0) total FROM users WHERE guild_id=?",
            gid,
        )
    )[0]
    ledger = await s.rows(
        """SELECT action,sum(wallet_delta) net,count(*) n FROM economy_audit_logs
        WHERE guild_id=? AND created_at>=datetime('now','-7 days') GROUP BY action ORDER BY n DESC LIMIT 15""",
        gid,
    )
    staff = await s.rows(
        """SELECT cast(closed_by AS TEXT) agent,count(*) closed,round(avg(rating),2) rating,
        round(avg((julianday(first_response_at)-julianday(opened_at))*1440),1) minutes
        FROM tickets WHERE guild_id=? AND closed_by IS NOT NULL AND closed_at>=datetime('now','-30 days')
        GROUP BY closed_by ORDER BY closed DESC LIMIT 30""",
        gid,
    )
    snapshots = await s.rows(
        """SELECT payload FROM prime_community_state WHERE guild_id=? AND kind='supply'
        AND ref<=date('now','-7 days') ORDER BY ref DESC LIMIT 1""",
        gid,
    )
    prev = int(snapshots[0]["payload"]) if snapshots else 0
    growth = round((supply["total"] - prev) * 100 / prev, 1) if prev else None
    top = await s.rows(
        """SELECT action,abs(wallet_delta) amount,created_at FROM economy_audit_logs
        WHERE guild_id=? AND created_at>=datetime('now','-7 days') AND abs(wallet_delta)>0
        ORDER BY amount DESC LIMIT 5""",
        gid,
    )
    return dict(
        total=supply["total"], ledger=ledger, staff=staff, growth=growth, largest=top
    )


async def experiment(s, label=None):
    if label:
        await s.put("experiment", 0, dict(label=clean(label), start=int(time.time())))
    exp = await s.get("experiment")
    if not exp:
        return None
    start = exp["start"]
    rows = await s.rows(
        """SELECT CASE WHEN unixepoch(awarded_at)>=? THEN 'after' ELSE 'before' END period,
        count(distinct user_id) people,sum(text_xp+voice_xp) xp FROM level_xp_events
        WHERE guild_id=? AND unixepoch(awarded_at)>=? AND unixepoch(awarded_at)<?
        GROUP BY period""",
        start,
        s.guild,
        start - 604800,
        start + 604800,
    )
    return dict(**exp, results=rows)


async def inspect_member(s, guild, uid, channel, command):
    who = guild.get_member(uid)
    ch = guild.get_channel(channel)
    require(
        who and ch and hasattr(ch, "permissions_for"), "تعذر العثور على العضو أو القناة"
    )
    perms = ch.permissions_for(who)
    status = "تسمح سياسة الأمر"
    try:
        await ensure_command_policy(guild.id, command, who, channel)
    except CommandPolicyDenied as error:
        status = str(error)
    reports = await s.rows(
        """SELECT id,status,reason,evidence_url FROM prime_community_reports
        WHERE guild_id=? AND target_id=? ORDER BY id DESC LIMIT 10""",
        guild.id,
        uid,
    )
    warnings = await s.rows(
        "SELECT id,reason,timestamp FROM warnings WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 10",
        guild.id,
        uid,
    )
    warnings.extend(
        await s.rows(
            "SELECT jail_type,created_at FROM jailed_users WHERE guild_id=? AND user_id=?",
            guild.id,
            uid,
        )
    )
    if who.timed_out_until:
        warnings.append({"action": "Timeout", "until": who.timed_out_until.isoformat()})
    return dict(
        member=who.display_name,
        view=perms.view_channel,
        send=perms.send_messages,
        command=status,
        reports=reports,
        warnings=warnings,
        case=await s.get("case", uid, []),
    )


async def shift(s, uid, op, arg):
    now = int(time.time())
    old = await s.get("shift", uid, {})
    if op == "حضور":
        require(not old.get("active"), "أنت مسجل بالفعل")
        old.update(active=True, start=now, leave=0)
    elif op == "إجازة":
        require(not old.get("active"), "سجل الانصراف أولاً")
        old.update(leave=now + number(arg, 90) * 86400)
    else:
        require(old.get("active"), "سجل الحضور أولاً")
        old.update(active=False, seconds=old.get("seconds", 0) + now - old["start"])
    await s.put("shift", uid, old)
    return f"تم تسجيل {op}"


async def search(s, guild, actor, raw):
    from prime_games.game_catalog import catalog_in

    term = clean(raw, 60).casefold()
    require(len(term) >= 2, "اكتب حرفين على الأقل")
    results = []

    def record(view, label):
        if term in label.casefold():
            results.append(dict(view=view, label=label))

    for game in await catalog_in(s.db, guild.id):
        record("gaming", game["name"] + " • " + game["key"])
    for row in await s.rows(
        "SELECT command_name FROM command_policies WHERE guild_id=?", guild.id
    ):
        record("commands", "/" + row["command_name"])
    if await s.rows("SELECT name FROM sqlite_master WHERE name='profile_store_items'"):
        for row in await s.rows(
            """SELECT name FROM profile_store_items WHERE is_active=1
            AND deleted_at IS NULL AND instr(lower(name),?)>0 LIMIT 8""",
            term,
        ):
            record("community", "منتج • " + row["name"])
    if actor.guild_permissions.administrator:
        for m in guild.members:
            if len(results) >= 30:
                break
            record("controlCenter", f"{m.display_name} • {m.id}")
        for row in await s.rows(
            """SELECT id,subject,channel_id FROM tickets WHERE guild_id=?
            AND instr(lower(subject||' #'||id),?)>0 ORDER BY id DESC LIMIT 15""",
            s.guild,
            term,
        ):
            ch = guild.get_channel(row["channel_id"])
            if ch and ch.permissions_for(actor).view_channel:
                record("tickets", f"{row['subject']} #{row['id']}")
        for row in await s.rows(
            """SELECT action,created_at FROM economy_audit_logs WHERE guild_id=?
            AND instr(lower(action),?)>0 ORDER BY id DESC LIMIT 6""",
            s.guild,
            term,
        ):
            record("economy", row["action"] + " • " + row["created_at"])
    return results[:50]


async def journey(s, guild, user):
    from .member import profile

    p = await profile(s, user.id)
    guide = []
    panels = await s.rows(
        "SELECT channel_id,message_id,title FROM self_role_panels WHERE guild_id=? ORDER BY id DESC LIMIT 15",
        guild.id,
    )
    for panel in panels:
        ch = guild.get_channel(panel["channel_id"])
        if ch:
            perms = ch.permissions_for(user)
            if perms.view_channel and perms.read_message_history:
                guide.append(
                    f"[{panel['title']}](https://discord.com/channels/{guild.id}/{ch.id}/{panel['message_id']})"
                )
    played = await s.rows(
        """SELECT 1 FROM prime_game_sessions g,json_each(g.players_json) p
          WHERE g.guild_id=? AND g.status='finished' AND g.message_id>0 AND p.value=? LIMIT 1""",
        guild.id,
        user.id,
    )
    steps = [
        ("اختر اهتماماتك بكتابة اهتمام ثم ما تحبه", p["interest"]),
        ("خصّص هويتك بكتابة نبذة ثم وصفك", p["bio"]),
        ("أكمل مباراة عبر /game", played),
    ]
    if all(x[1] for x in steps) and not await s.get("welcome", user.id):
        await s.put("welcome", user.id, True)
        await s.put(
            "item",
            time.time_ns(),
            dict(owner=str(user.id), price=0, name="وسام البداية"),
        )
    return (
        "\n".join(("✅ " if ok else "◯ ") + title for title, ok in steps)
        + "\n"
        + " • ".join(guide[:4])
        + (
            "\nوسام البداية في مقتنياتك"
            if await s.get("welcome", user.id)
            else "\nعد إلى رحلتي بعد إكمال الخطوات لاستلام الوسام"
        )
    )


async def solutions(s):
    """Only repeated topics. Strip common identifiers before human review."""
    import re

    rows = await s.rows(
        """SELECT subject, close_reason, category_key FROM tickets
        WHERE guild_id=? AND status='closed' AND length(close_reason)>=12
        ORDER BY closed_at DESC LIMIT 200""",
        s.guild,
    )

    def scrub(text):
        return re.sub(
            r"https?://\S+|<[^>]+>|\S+@\S+|@\S+|[\d+][\d ().-]{5,}|[A-Za-z0-9_-]{20,}",
            "…",
            text,
        ).replace("\n", " ")[:450]

    groups = {}
    for r in rows:
        subject = scrub(r["subject"])[:75]
        key = (r["category_key"], subject.casefold().strip())
        item = groups.setdefault(
            key, dict(title=subject, text=scrub(r["close_reason"]), count=0)
        )
        item["count"] += 1
    return [item for item in groups.values() if item["count"] >= 2][:8]
