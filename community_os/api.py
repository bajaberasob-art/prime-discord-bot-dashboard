"""Authenticated dashboard and explicit public profile projection."""

import html
import time
from aiohttp import web
from .automation import DEFAULT, validate, publish, match
from .store import transaction, require, clean, number
from .insights import metrics, world, experiment, inspect_member
from .member import profile, standings


def destinations(guild, cfg, actor):
    for key in ("channel", "staff"):
        if not cfg[key]:
            continue
        channel = guild.get_channel(int(cfg[key]))
        require(
            channel in guild.text_channels
            and channel.permissions_for(actor).view_channel
            and channel.permissions_for(guild.me).send_messages
            and channel.permissions_for(guild.me).view_channel,
            "قناة غير متاحة لك أو للبوت",
        )
        if key == "staff":
            require(
                not channel.permissions_for(guild.default_role).view_channel,
                "قناة الإدارة يجب أن تكون خاصة",
            )


def register(routes, authorize, read_json_body, json_error):
    @routes.get("/u/{guild_id}/{uid}")
    async def public(req):
        try:
            gid, uid = [
                number(req.match_info[k], 2**63 - 1) for k in ("guild_id", "uid")
            ]
        except ValueError:
            raise web.HTTPNotFound()
        async with transaction(gid) as s:
            if not (await s.get("config", 0, DEFAULT))["enabled"] or not await s.get(
                "public", uid
            ):
                raise web.HTTPNotFound()
            p = await profile(s, uid)
            hidden = await s.get("hidden", uid, [])
            if "title" in hidden:
                p.update(title=None, titles=["عضو برايم"])
            for field in ("bio", "clan", "level"):
                if field in hidden:
                    p[field] = "—"
            if "stats" in hidden:
                p.update(days="—", xp="—", games="—", wins="—", tier=0)
        title = p["title"] if p["title"] in p["titles"] else p["titles"][-1]
        color = (
            "#82e6c7" if p["tier"] < 10 else "#ffca83" if p["tier"] < 30 else "#bea4ff"
        )
        page = f"""<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>PRIME ID • {uid}</title><style>
        body{{background:#0c1019;color:#f3f6ff;display:grid;place-items:center;min-height:95vh;font:17px/1.8 system-ui}}
        main{{width:min(78vw,410px);padding:7%;border:1px solid #ffffff26;border-radius:30px;background:linear-gradient(150deg,{color}20,#151927);overflow-wrap:anywhere}}
        b,h1{{color:{color}}}progress{{width:100%;accent-color:{color}}}</style>
        <main><b>PRIME ID　 /　 {p['season']}</b><h1>{html.escape(title)}</h1>
        <small>{uid}</small><p>{html.escape(p['bio'])}</p>الفريق • {html.escape(p['clan'] or '—')}<br>
        المستوى {p['level']} · أيام النشاط {p['days']} · الخبرة {p['xp']}<br>
        {p['games']} مباريات · {p['wins']} انتصارات<p>PASS {p['tier']} / 50</p>
        <progress value="{p['tier']}" max="50"></progress></main></html>"""
        return web.Response(
            text=page,
            content_type="text/html",
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"},
        )

    @routes.get("/api/guild/{guild_id}/community-os")
    async def overview(req):
        session, g = await authorize(req, management_tier="admin")
        actor = g.get_member(int(session["id"]))
        if not actor:
            raise web.HTTPForbidden()
        async with transaction(g.id) as s:
            cfg = await s.get("config", 0, DEFAULT)
            result = dict(
                config=cfg,
                pending=await s.get("pending"),
                draft=await s.get("draft", actor.id),
                channels=[
                    dict(id=str(c.id), name=c.name)
                    for c in g.text_channels
                    if c.permissions_for(actor).view_channel
                ],
                roles=[dict(id=str(r.id), name=r.name) for r in g.roles],
                stats=await metrics(s),
                shifts=await s.items("shift"),
                history=await s.items("history", 12),
                experiment=await experiment(s),
                team=await standings(s),
                world=await world(s) if cfg["world"] else [],
                delivery=await s.items("delivery", 15),
                transfers=await s.items("transfer", 12),
            )
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    @routes.post("/api/guild/{guild_id}/community-os")
    async def edit(req):
        session, g = await authorize(req, write=True, management_tier="admin")
        actor = g.get_member(int(session["id"]))
        if not actor:
            raise web.HTTPForbidden()
        data = await read_json_body(req, max_bytes=64000)
        op = data.get("op")
        try:
            if op == "solutions":
                from .insights import solutions

                require(actor.guild_permissions.administrator)
                async with transaction(g.id) as s:
                    return web.json_response({"result": await solutions(s)})
            if op == "search":
                from .insights import search

                async with transaction(g.id) as s:
                    return web.json_response(
                        {"result": await search(s, g, actor, data.get("q"))}
                    )
            if op == "knowledge":
                import prime_ai_knowledge

                require(
                    actor.guild_permissions.administrator
                    and data.get("approved") is True
                )
                await prime_ai_knowledge.create_source(
                    g.id,
                    actor.id,
                    clean(data.get("title")),
                    clean(data.get("text"), 1000),
                )
                return web.json_response({"result": "تم اعتماد المعرفة"})
            async with transaction(g.id, True) as s:
                if op in ("publish", "draft", "approve", "restore", "simulate"):
                    old = await s.get("config", 0, DEFAULT)
                    raw = data.get("config")
                    if op == "restore":
                        row = await s.get("history", number(data.get("id")))
                        require(
                            row and data.get("revision") == old["revision"],
                            "أعد تحميل السجل",
                        )
                        raw = {**row["before"], "revision": old["revision"]}
                    cfg = validate(raw)
                    destinations(g, cfg, actor)
                    if op in ("publish", "approve", "restore"):
                        require(
                            actor.guild_permissions.administrator,
                            "النشر لمسؤول Discord فقط",
                        )
                    if op == "simulate":
                        from datetime import datetime
                        from .automation import ADEN

                        now = datetime.fromisoformat(data["when"]).replace(tzinfo=ADEN)
                        result = [
                            r
                            for _, r in match(
                                cfg,
                                data["event"],
                                number(data["value"]),
                                [data.get("role", "")],
                                now,
                            )
                        ]
                    elif op == "draft":
                        await s.put("draft", actor.id, cfg)
                        result = "draft"
                    else:
                        result = await publish(
                            s, cfg, actor.id, op == "approve", actor.id == g.owner_id
                        )
                        if op != "approve":
                            await s.drop("draft", actor.id)
                elif op == "reject":
                    await s.drop("pending", 0)
                    result = "تم إلغاء الطلب"
                elif op == "experiment":
                    result = await experiment(s, clean(data.get("label")))
                elif op in ("inspect", "note"):
                    require(
                        actor.guild_permissions.administrator,
                        "ملفات القضايا لمسؤولي Discord",
                    )
                    uid = number(data.get("uid"), 2**63 - 1)
                    if op == "note":
                        notes = await s.get("case", uid, [])
                        notes.append(
                            dict(
                                actor=str(actor.id),
                                at=int(time.time()),
                                text=clean(data.get("text"), 500),
                            )
                        )
                        await s.put("case", uid, notes[-50:])
                    result = await inspect_member(
                        s,
                        g,
                        uid,
                        number(data.get("channel"), 2**63 - 1),
                        clean(data.get("command")),
                    )
                else:
                    raise ValueError("عملية غير صالحة")
            return web.json_response({"result": result})
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            return json_error(
                400, str(exc) if isinstance(exc, ValueError) else "راجع المدخلات"
            )
