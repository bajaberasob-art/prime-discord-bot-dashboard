"""Local, channel-scoped member aliases and grounded lookup; no model calls."""
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from .member_preferences import valid_preferred_name, preferred_name_request
from .agent_routing import retired_wake

_NON_NAMES = {"تعبان","زعلان","موجود","جوعان","تمام","بخير","معك","ادمن","مشرف","المالك","صاحب","بوت","مريض","فرحان","حزين","جاهز","اعرف","ابي","اريد","احب","افضل","ما","مو","مش","هنا","كذاب","غبي","ذكي","طالب","مطور","مدير","مبسوط","متعب"}

def normalize_name(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c) and c != "ـ")
    return " ".join(value.translate(str.maketrans("أإآى", "اااي")).split())

def declaration(text):
    value = str(text or "").strip()
    request = preferred_name_request(value)
    if request and request[0] in {"set", "set_public"}:
        return request[1]
    # Bare first-person introduction is deliberately narrow: one name-like
    # word, no question, negation, quotation, or compound statement.
    match = re.fullmatch(r"(?:أنا|انا)\s+([^\s؟?!.,،]+)[.!]?", value)
    name = valid_preferred_name(match[1]) if match else ""
    return name if name and normalize_name(name) not in _NON_NAMES else ""

def lookup_name(text):
    match = re.fullmatch(r"(?:مين|من|who is)\s+(.+?)[؟?!. ]*", str(text or "").strip(), re.I)
    if not match:
        return ""
    name = valid_preferred_name(match[1])
    return name if name and normalize_name(name) not in {"انت","انتي","انا","هذا","هذي","هو","هي"} else ""

def legacy_call(text):
    # Only former AIGES brands, not unrelated names historically retired.
    value = str(text or "").strip()
    match = re.match(r"^(?:يا\s+)?(?:برايم|pr[i1]me|p\s*[1١۱]|p\s+one)(?=$|[\s،,؟?!.:])", value, re.I)
    if not retired_wake(value):
        return None
    if match:
        return value[match.end():].lstrip(" ،,؟?!.:")
    vocative = re.search(r"(?:^|[\s،,])يا\s+(?:برايم|pr[i1]me|p\s*[1١۱]|p\s+one)(?=$|[\s،,؟?!.:])", value, re.I)
    if vocative:
        return (value[:vocative.start()] + " " + value[vocative.end():]).strip(" ،,؟?!.:")
    return None

def channel_alias(profile, channel_id, now=None):
    prefs = (profile or {}).get("preferences") or {}
    if str(prefs.get("social_name_channel")) != str(channel_id):
        return ""
    try:
        date = datetime.fromisoformat(prefs.get("social_name_expires", ""))
        if date <= (now or datetime.now(timezone.utc)):
            return ""
    except (TypeError, ValueError):
        return ""
    return valid_preferred_name(prefs.get("social_name"))

async def save_alias(guild_id, channel_id, user_id, name, days):
    import prime_ai_intelligence as intelligence
    clean = valid_preferred_name(name)
    await intelligence.update_user_profile(guild_id, user_id, channel_id=channel_id, intent="CHAT",
        preferences={"social_name": clean, "social_name_key": normalize_name(clean),
                     "social_name_channel": str(channel_id) if clean else "",
                     "social_name_expires": (datetime.now(timezone.utc) + timedelta(days=max(0, days))).isoformat() if clean else ""})

async def find_members(guild, channel, name):
    import database, aiosqlite
    import prime_ai_intelligence as intelligence
    key = normalize_name(name)
    if not key:
        return []
    await intelligence.ensure_schema()
    # Only indexed-by-guild rows with valid JSON and an exact public key.
    # Private preferred names are never selected.
    async with database.connect(aiosqlite.Row) as db:
        async with db.execute("""SELECT user_id, preferences_json FROM prime_ai_user_profiles
          WHERE guild_id=? AND CASE WHEN json_valid(preferences_json) THEN
            (json_extract(preferences_json,'$.social_name_key')=? AND
             json_extract(preferences_json,'$.social_name_channel')=?)
          ELSE 0 END LIMIT 30""", (guild.id,key,str(channel.id))) as cur:
            rows = await cur.fetchall()
    import json
    found = []
    for row in rows:
        profile = {"preferences": json.loads(row["preferences_json"])}
        if normalize_name(channel_alias(profile, channel.id)) != key:
            continue
        member = guild.get_member(int(row["user_id"]))
        if member and not member.bot and channel.permissions_for(member).view_channel:
            found.append(member)
    return found
