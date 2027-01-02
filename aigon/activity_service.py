"""One bounded writer for all activity wallets; never store raw message content."""
import asyncio
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import deque

from aiohttp import web
import database
from .activity import Event, LABELS, apply, day, defaults, progress, validate

LOG = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE IF NOT EXISTS aigon_activity_config(
 guild INTEGER PRIMARY KEY, revision INTEGER NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS aigon_activity_state(
 guild INTEGER NOT NULL, member INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(guild,member));
"""
EMPTY = defaults()


async def rows(db, gid, uid):
    found = await db.execute_fetchall(
        "SELECT data FROM aigon_activity_state WHERE guild=? AND member=?", (gid, uid))
    return json.loads(found[0][0]) if found else {}


async def settle(events):
    if not events:
        return
    async with database.connect() as db:
        await db.execute("BEGIN IMMEDIATE")
        configs, states, credits = {}, {}, {}
        for e, revision in events:
            key = e.guild, e.user
            if e.guild not in configs:
                result = await db.execute_fetchall(
                    "SELECT revision,data FROM aigon_activity_config WHERE guild=?", (e.guild,))
                configs[e.guild] = (result[0][0], json.loads(result[0][1])) if result else (0, EMPTY)
            current, config = configs[e.guild]
            if current != revision or not config["enabled"]:
                continue
            if key not in states:
                states[key] = await rows(db, *key)
            for kind, amount in apply(config, states[key], e).items():
                totals = credits.setdefault(key, {})
                totals[kind] = totals.get(kind, 0) + amount
        await db.executemany("INSERT OR REPLACE INTO aigon_activity_state VALUES(?,?,?)",
                             [(g, u, json.dumps(s)) for (g, u), s in states.items()])
        for (gid, uid), gains in credits.items():
            amount = sum(gains.values())
            await db.execute("INSERT OR IGNORE INTO users(user_id,guild_id) VALUES(?,?)", (uid, gid))
            await db.execute("UPDATE users SET balance=balance+? WHERE guild_id=? AND user_id=?",
                             (amount, gid, uid))
            await db.execute("""INSERT INTO economy_audit_logs
                (guild_id,user_id,actor_id,action,wallet_delta,details) VALUES(?,?,0,'activity',?,?)""",
                             (gid, uid, amount, json.dumps(gains)))
            await db.execute("""INSERT INTO economy_transactions
                (guild_id,to_user_id,amount,kind) VALUES(?,?,?,'activity')""", (gid, uid, amount))
        await db.commit()


def multiplier(config, member, channel=None):
    roles = {str(r.id) for r in member.roles}
    if not config["enabled"] or roles.intersection(config["ignored"]) or member.bot:
        return 0
    if channel is not None:
        ids = {str(channel.id), str(getattr(channel, "parent_id", None))}
        if ids.intersection(config["exclude"]) or (config["include"] and not ids.intersection(config["include"])):
            return 0
    return max((config["boost"].get(r, 100) for r in roles), default=100)


def fingerprint(content):
    text = unicodedata.normalize("NFKC", content.casefold())
    text = re.sub(r"https?://\S+|<[^>]+>|ـ", "", text)
    text = re.sub(r"(.)\1{2,}", r"\1\1", "".join(x for x in text if x.isalnum()))
    if len(text) < 3 or len(set(text)) < 2:
        return ""
    return hashlib.blake2s(text.encode(), digest_size=12).hexdigest()


class Activity:
    def __init__(self, bot):
        self.bot = bot
        self.configs = {}
        self.queue = deque()
        self.lock = asyncio.Lock()
        self.sessions = {}
        self.notices = {}
        self.refresh_at = 0
        self.accepting = True

    async def initialize(self):
        async with database.connect() as db:
            await db.executescript(SCHEMA)
        await self.refresh()

    async def refresh(self):
        async with self.lock:
            async with database.connect() as db:
                configs = await db.execute_fetchall("SELECT guild,revision,data FROM aigon_activity_config")
            self.configs = {g: (rev, json.loads(data)) for g, rev, data in configs}
            self.refresh_at = time.monotonic() + 60

    def config(self, gid):
        return self.configs.get(gid, (0, EMPTY))[1]

    def enqueue(self, event):
        if not self.accepting:
            return
        if len(self.queue) >= 10000:
            LOG.warning("Activity queue full guild=%s", event.guild)
            return
        self.queue.append((event, self.configs[event.guild][0]))

    async def flush(self):
        async with self.lock:
            remaining = len(self.queue)
            while remaining:
                count = min(remaining, 250)
                await settle([self.queue[i] for i in range(count)])
                for _ in range(count):
                    self.queue.popleft()
                remaining -= count

    def message(self, m):
        c = self.config(m.guild.id)
        if not c["enabled"] or m.is_system() or m.webhook_id or not m.content or m.content.strip().startswith(("/", "!", ".")):
            return
        boost = multiplier(c, m.author, m.channel)
        digest = fingerprint(m.content) if boost else ""
        if not digest:
            return
        original = getattr(m.reference, "resolved", None)
        peer = getattr(original, "author", None)
        reply = peer.id if peer and not peer.bot and original.channel.id == m.channel.id else 0
        self.enqueue(Event(m.guild.id, m.author.id, int(m.created_at.timestamp()), "text",
                           m.id, boost, digest, reply))

    def level(self, event, track):
        boost = multiplier(self.config(event.guild.id), event.member, getattr(event, "channel", None))
        if boost:
            self.enqueue(Event(event.guild.id, event.member.id, int(time.time()), track + "_level",
                               event.new_level, boost, source=event.old_level))

    def sample(self, channel, now):
        guild = channel.guild
        c = self.config(guild.id)
        key = guild.id, channel.id
        previous, then = self.sessions.pop(key, ({}, now))
        if not c["enabled"] or channel == guild.afk_channel or guild.unavailable:
            return
        active = {}
        for member in channel.members:
            v = member.voice
            if not v or v.channel != channel or v.suppress:
                continue
            if (c["mute"] and (v.self_mute or v.mute)) or (c["deaf"] and (v.self_deaf or v.deaf)):
                continue
            boost = multiplier(c, member, channel)
            if boost:
                active[member.id] = boost
        if len(active) < 2:
            active.clear()
        if 0 < now - then <= 60:
            # Attribute a segment spanning midnight to the correct local dates.
            midnight = day(now) * 86400 - 10800
            for uid, boost in previous.items():
                if then < midnight:
                    self.enqueue(Event(guild.id, uid, midnight, "voice", midnight - then, boost))
                if now > max(then, midnight):
                    self.enqueue(Event(guild.id, uid, now, "voice", now - max(then, midnight), boost))
        if active:
            self.sessions[key] = active, now

    async def tick(self):
        if time.monotonic() >= self.refresh_at:
            await self.refresh()
        if not self.bot.is_ready():
            self.sessions.clear()
        else:
            now = int(time.time())
            seen = set()
            for gid, (_, c) in self.configs.items():
                guild = self.bot.get_guild(gid)
                if not guild or not c["enabled"]:
                    continue
                for ch in (*guild.voice_channels, *guild.stage_channels):
                    seen.add((gid, ch.id))
                    self.sample(ch, now)
            for key in self.sessions.keys() - seen:
                self.sessions.pop(key)
        await self.flush()

    async def report(self, gid, uid):
        await self.flush()
        c = self.config(gid)
        if not c["enabled"]:
            return "مكافآت التفاعل غير مفعّلة في هذا السيرفر."
        async with database.connect() as db:
            s = await rows(db, gid, uid)
            recent = await db.execute_fetchall("""SELECT datetime(created_at,'+3 hours'),wallet_delta
                FROM economy_audit_logs WHERE guild_id=? AND user_id=? AND action='activity'
                ORDER BY id DESC LIMIT 5""", (gid, uid))
        today = day(int(time.time()))
        streak = s.get("streak", 0) if s.get("active", 0) >= today - 1 else 0
        if s.get("day") != today:
            s = {}
        lines = ["**مهماتي اليوم • AIGES**", f"🔥 {streak} أيام متتالية"]
        for k, val in progress(s).items():
            r = c["rules"][k]
            if r["on"]:
                mark = "✓" if k in s.get("done", []) else "○"
                lines.append(f"{mark} {LABELS[k]}  {val}/{r['target']}  ·  {r['low']}–{r['high']} AG")
        if c["rules"]["complete"]["on"] and any(c["rules"][k]["on"] for k in progress(s)):
            r = c["rules"]["complete"]
            lines.append(f"جميع المهمات  ·  {r['low']}–{r['high']} AG")
        earned = s.get("earned", {})
        lines.append(f"**دخل التفاعل اليوم {sum(earned.values()):,} / {c['cap']:,} AG**")
        lines.extend(f"{LABELS[k]}  +{v:,} AG" for k, v in earned.items())
        if recent:
            lines.append("آخر دفعات التفاعل")
            lines.extend(f"{stamp[:16]}  +{amount:,} AG" for stamp, amount in recent)
        return "\n".join(lines + ["تُصرف تلقائيًا ضمن السقف اليومي • التجديد 00:00 بتوقيت مكة"])


def register(routes, authorize, read_body, economy):
    path = "/api/guild/{guild_id}/economy/activity"

    @routes.get(path)
    @routes.post(path)
    async def settings(request):
        writing = request.method == "POST"
        session, guild = await authorize(request, write=writing)
        if int(session["id"]) != guild.owner_id:
            raise web.HTTPForbidden()
        cog = economy()
        svc = getattr(cog, "activity", None)
        if svc is None:
            raise web.HTTPServiceUnavailable()
        gid = guild.id
        channels = {str(ch.id): ch.name for ch in (*guild.text_channels, *guild.voice_channels, *guild.stage_channels)}
        texts = {str(ch.id): ch.name for ch in guild.text_channels}
        roles = {str(role.id): role.name for role in guild.roles if role.id != gid}
        warning = ""
        if writing:
            body = await read_body(request)
            try:
                c = validate(body.get("config"), channels, texts, roles)
            except ValueError as exc:
                return web.json_response(dict(message=str(exc)), status=400)
            await svc.flush()
            async with svc.lock:
                async with database.connect() as db:
                    await db.execute("BEGIN IMMEDIATE")
                    old = await db.execute_fetchall("SELECT revision FROM aigon_activity_config WHERE guild=?", (gid,))
                    rev = old[0][0] if old else 0
                    if body.get("revision") != rev:
                        await db.rollback()
                        return web.json_response(dict(message="تغيّرت الإعدادات. حدّث الصفحة قبل الحفظ."), status=409)
                    await db.execute("INSERT OR REPLACE INTO aigon_activity_config VALUES(?,?,?)",
                                     (gid, rev + 1, json.dumps(c)))
                    await db.commit()
                svc.configs[gid] = rev + 1, c
                svc.sessions = {k: v for k, v in svc.sessions.items() if k[0] != gid}
            persist = getattr(cog.bot, "persist_guild_restore", None)
            if persist:
                try:
                    await persist()
                except Exception:
                    LOG.exception("Activity snapshot guild=%s", gid)
                    warning = "حُفظت الإعدادات محليًا وتعذّر تأكيد النسخة الدائمة."
        else:
            await svc.refresh()
        midnight = day(int(time.time())) * 86400 - 10800
        async with database.connect() as db:
            paid, members = (await db.execute_fetchall("""SELECT COALESCE(SUM(wallet_delta),0),
                COUNT(DISTINCT user_id) FROM economy_audit_logs WHERE guild_id=?
                AND created_at>=datetime(?,'unixepoch') AND action='activity'""", (gid, midnight)))[0]
            spent, = (await db.execute_fetchall("""SELECT COALESCE(SUM(cost),0) FROM aigon_orders
                WHERE guild=? AND created>=? AND state='complete'""", (gid, midnight)))[0]
        rev, c = svc.configs.get(gid, (0, EMPTY))
        return web.json_response(dict(config=c, revision=rev, roles=roles, channels=channels, texts=texts,
                                      paid=paid, members=members, spent=spent, warning=warning))
