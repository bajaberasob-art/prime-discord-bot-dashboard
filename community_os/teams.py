"""Collective progression. Contributions cannot be withdrawn by a leader."""

from datetime import datetime, timezone, timedelta
from .store import require, clean, number


async def roster(s, name):
    return await s.rows(
        """SELECT ref FROM prime_community_state WHERE guild_id=? AND kind='team'
        AND json_extract(payload,'$')=? ORDER BY stamp""",
        s.guild,
        name,
    )


async def team_action(s, uid, op, arg):
    name = await s.get("team", uid)
    require(name, "انضم إلى فريق أولاً")
    leader = await s.get("leader", name)
    key = f"{name}:{await s.get('generation',name,0)}"
    team = await s.get("club", key, {"badge": "🏆", "deputy": "", "vault": 0})
    if op == "نائب":
        require(leader == str(uid), "للقائد فقط")
        target = number(arg, 2**63 - 1)
        require(
            target != uid and await s.get("team", target) == name,
            "اختر عضواً من الفريق",
        )
        team["deputy"] = str(target)
    if op == "شعار":
        require(str(uid) in (leader, team["deputy"]), "للقائد ونائبه")
        team["badge"] = clean(arg, 8)
    if op == "خزينة":
        amount = number(arg)
        await s.money(uid, -amount, uid, "team_progress", name)
        team["vault"] += amount
    if op != "فريقي":
        await s.put("club", key, team)
    people = await roster(s, name)
    vice = (
        team["deputy"]
        if team["deputy"] in [m["ref"] for m in people] and team["deputy"] != leader
        else ""
    )
    return (
        f"{team['badge']} **{name}** · المستوى {1+team['vault']//500}\n"
        f"القائد <@{leader}> · النائب "
        + (f"<@{vice}>" if vice else "—")
        + f"\nخزينة التطوير {team['vault']} · {len(people)} أعضاء\n"
        + " ".join("<@" + m["ref"] + ">" for m in people[:30])
    )


async def award_week(s, now=None):
    now = now or datetime.now(timezone.utc)
    end = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start = end - timedelta(days=7)
    key = start.date().isoformat()
    if await s.get("cup", key):
        return
    rows = await s.rows(
        """SELECT json_extract(t.payload,'$') team,count(*) wins
        FROM prime_game_sessions g JOIN prime_community_state t
        ON t.guild_id=g.guild_id AND t.kind='team' AND t.ref=cast(g.winner_id AS TEXT)
        JOIN prime_arcade_ranked_matches r ON r.guild_id=g.guild_id AND r.session_id=g.id
        WHERE g.guild_id=? AND r.rated_at IS NOT NULL AND unixepoch(g.updated_at)>=?
        AND unixepoch(g.updated_at)<? AND t.stamp/1000000000<=unixepoch(g.updated_at)
        GROUP BY team ORDER BY wins DESC,team""",
        s.guild,
        int(start.timestamp()),
        int(end.timestamp()),
    )
    winners = []
    for row in rows:
        if row["wins"] != rows[0]["wins"]:
            break
        winners.append(row["team"])
        for member in await roster(s, row["team"]):
            await s.put("champion", member["ref"], key)
    await s.put("cup", key, dict(winners=winners))
