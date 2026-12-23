"""Check a handover database in three separate, offline Python processes.

Run with a trusted checkout of the preceding P1 version as the sole argument.
Without an argument all three processes use the current source tree.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


GUILD = 111111111111111111
USER = 222222222222222222
CHANNEL = 333333333333333333
ROLE = "444444444444444444"
LEGACY_GUILD = GUILD + 1


async def seed_legacy_guild(control):
    import prime_p1_preferences as preferences
    import prime_p1_reminders as reminders

    cfg = control.normalize_control_settings({})
    cfg["talk_channel"].update(enabled=True, channel_id=str(CHANNEL), agent_routing=False)
    cfg["natural_commands"].update(local_enabled=True, local_reminders=True, local_preferences=True)
    cfg["access"]["allowed_channels"] = [str(CHANNEL)]
    await control.save_control_settings(LEGACY_GUILD, USER, cfg, 0)
    await preferences.save(LEGACY_GUILD, USER, "embed")
    await reminders.create_reminder(LEGACY_GUILD, USER, CHANNEL, 15, "تذكير سابق")


async def verify_legacy_guild(stage, database, control):
    from prime_ai.agent_routing import agent_enabled

    saved = await control.get_control_settings(LEGACY_GUILD)
    cfg = saved["config"]
    assert cfg["talk_channel"]["enabled"] and cfg["talk_channel"]["channel_id"] == str(CHANNEL)
    assert not agent_enabled(cfg)
    assert cfg["natural_commands"]["local_reminders"] and cfg["natural_commands"]["local_preferences"]
    assert cfg["access"]["allowed_channels"] == [str(CHANNEL)]
    if stage == "upgrade":
        # Editing an unrelated field must never opt a guild into V2.
        cfg["personality"]["humor"] = 17
        await control.save_control_settings(LEGACY_GUILD, USER, cfg, saved["revision"])
    else:
        assert cfg["personality"]["humor"] == 17
    async with database.connect() as db:
        async with db.execute(
            "SELECT channel_id,body FROM prime_p1_reminders WHERE guild_id=? AND user_id=?",
            (LEGACY_GUILD, USER),
        ) as cursor:
            assert [tuple(row) for row in await cursor.fetchall()] == [(CHANNEL, "تذكير سابق")]
        async with db.execute(
            "SELECT style FROM prime_p1_preferences WHERE guild_id=? AND user_id=?", (LEGACY_GUILD, USER)
        ) as cursor:
            assert (await cursor.fetchone())[0] == "embed"


async def check(stage, db_path):
    if stage != "seed":
        # Rehearse the packaged application without the retired runtime modules.
        for module in ("router", "neural", "install", "studio", "digest", "reminders"):
            sys.modules["prime_p1_" + module] = None
    import database
    import prime_ai_control as control
    import prime_ai_persistence as memory
    from prime_ai import agent_commands, agent_schedule

    assert Path(control.__file__).resolve().parent == Path.cwd()
    database.DB_NAME = str(db_path)
    await database.init_db()
    commands = agent_commands.Store(database.connect)
    jobs = agent_schedule.Store(database.connect)
    await commands.init()
    await jobs.init()
    if stage == "seed":
        await seed_legacy_guild(control)
        config = control.normalize_control_settings({})
        config["talk_channel"].update(enabled=True, channel_id=str(CHANNEL), agent_routing=True)
        config["safety"].update(protected_role_ids=[ROLE], p1_paused=True)
        await control.save_control_settings(GUILD, USER, config, 0, security_change=True)
        spec = agent_commands.parse(json.dumps(dict(title="", icon=False, text="أهلاً", button="")), ".test")
        await commands.change(GUILD, dict(spec, owner=USER), None)
        now = int(time.time())
        raw = dict(kind="remind", text="تذكير", repeat="daily", when="21:00", target="here")
        job = agent_schedule.parse(json.dumps(raw), "هنا", CHANNEL, now)
        await jobs.add(dict(job, owner=USER, source=CHANNEL, guild=GUILD, created=now), now)
        await memory.record_turn(turn_key="turn-1", guild_id=GUILD, channel_id=CHANNEL, user_id=USER,
                                 topic_key="general", user_content="قبل التحديث", assistant_content="تم")
        return

    from cogs.ai_tools import AITools
    import web_server

    assert AITools and web_server.api_p1_agent
    await verify_legacy_guild(stage, database, control)
    snapshot = await control.get_control_settings(GUILD)
    config = snapshot["config"]
    assert config["talk_channel"]["channel_id"] == str(CHANNEL) and config["talk_channel"]["agent_routing"]
    assert config["safety"]["protected_role_ids"] == [ROLE] and config["safety"]["p1_paused"]
    item = await commands.get(GUILD, name=".test")
    assert item["text"] == "أهلاً"
    assert (await jobs.listing(GUILD))[0]["text"] == "تذكير"
    assert (await memory.load_turns(GUILD, CHANNEL, USER))[0]["content"] == "قبل التحديث"
    for key in [(GUILD + 1, CHANNEL, USER), (GUILD, CHANNEL + 1, USER), (GUILD, CHANNEL, USER + 1)]:
        assert not await memory.load_turns(*key)
    assert not await commands.listing(GUILD + 1) and not await jobs.listing(GUILD + 1)
    options = agent_commands.reply_options("menu", [{"label": "اختبار", "text": "{user}"}])
    if stage == "upgrade":
        config["agent"]["gemini"] = False
        await control.save_control_settings(GUILD, USER, config, snapshot["revision"])
        await commands.change(GUILD, dict(item, cooldown=45, allowed_roles=[ROLE],
                                          reply_mode="menu", replies=options), item["revision"])
    else:
        assert item["cooldown"] == 45 and item["allowed_roles"] == [ROLE]
        assert not config["agent"]["gemini"]
        assert item["replies"] == options and item["reply_mode"] == "menu"
        menu = agent_commands.command_view(item).children[0]
        assert menu.item.custom_id == "p1:menu:" + item["revision"]


def run():
    script = Path(__file__).resolve()
    root = script.parents[1]
    previous = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else root
    # Keep the working directory ahead of any inherited checkout in PYTHONPATH.
    env = dict(os.environ, PRIME_AI_DISABLE_DURABLE_STORE="1",
               PYTHONPATH="." + os.pathsep + os.environ.get("PYTHONPATH", ""))
    with tempfile.TemporaryDirectory() as tmp:
        for stage, cwd in [("seed", previous), ("upgrade", root), ("restart", root)]:
            subprocess.run([sys.executable, str(script), stage, tmp], cwd=cwd, env=env, check=True)
            print(f"{stage} passed ({cwd})", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("This check requires Python assertions.")
    if len(sys.argv) == 3 and sys.argv[1] in {"seed", "upgrade", "restart"}:
        asyncio.run(check(sys.argv[1], Path(sys.argv[2]) / "p1-upgrade.sqlite"))
    else:
        run()
