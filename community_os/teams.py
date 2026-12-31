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


