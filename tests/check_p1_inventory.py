"""Exercise the real local command tree with no Discord login or command sync."""
import argparse
import ast
import csv
import inspect
import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import patch


def extension_names():
    tree = ast.parse((Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8"))
    setup = next(node for node in ast.walk(tree)
                 if isinstance(node, ast.AsyncFunctionDef) and node.name == "setup_hook")
    return next(ast.literal_eval(node.value) for node in setup.body
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "modules"
                                                        for t in node.targets))


def write_inventory(path, bot, reviewed):
    """Report exact global bridges separately from bounded PRIME service calls."""
    from prime_ai.linked_commands import read_command_links

    writes = {entry["qualified_name"]: entry["tool"] for entry in reviewed}
    reads = read_command_links()
    from prime_ai.agent_services import SERVICE_LINKS as services
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["نوع الأمر", "الاسم المسجل محليًا", "الأسماء البديلة الثابتة", "مسار P1 المراجع", "الأداة أو حدود الخدمة"])
        for command in sorted(bot.tree.walk_commands(), key=lambda c: c.qualified_name):
            if hasattr(command, "commands"):
                continue
            name = command.qualified_name
            if name in writes:
                status, detail = "تنفيذ", writes[name]
            elif name in reads:
                status, detail = "قراءة", reads[name]
            elif name in services:
                status, detail = "خدمة محددة", services[name]
            else:
                status, detail = "لم يُحدّد ربط مباشر", ""
            writer.writerow(["سلاش", "/" + name, "", status, detail])
        for command in sorted(bot.walk_commands(), key=lambda c: c.qualified_name):
            name = command.qualified_name
            status = "إدارة P1 بالبادئة" if name.startswith("p1") else "لم يُحدّد ربط مباشر للبادئة"
            writer.writerow(["بادئة", name, "، ".join(command.aliases), status, ""])


async def run(csv_path=None):
    import aiohttp
    import discord
    import database
    import main
    from prime_ai import agent_tools, command_catalog
    from prime_games.engine import ensure_game_schema

    with tempfile.TemporaryDirectory() as tmp, patch.object(database, "DB_NAME", str(Path(tmp) / "bot.db")), \
            patch.object(aiohttp.ClientSession, "_request", side_effect=AssertionError("unexpected network I/O")):
        await database.init_db()
        await main.ensure_profile_store_schema()
        await main.ensure_community_application_schema()
        await ensure_game_schema()
        await main.prime_ai_intelligence.ensure_schema()
        async with main.bot as bot:
            bot.session = aiohttp.ClientSession()
            # Loading the extensions registers commands and groups. Do not call
            # setup_hook, login, sync, or any callback from a command.
            for module in extension_names():
                await bot.load_extension(module)
            from prime_ai import local_slash, agent_services
            doc = Path(__file__).resolve().parents[1] / "docs" / "P1_COMMANDS_AR.md"
            examples = {}
            for row in doc.read_text(encoding="utf-8").splitlines():
                if row.startswith("| `/"):
                    parts = row.replace("&#124;", "|").split("`")
                    examples[parts[1][1:]] = (parts[3], parts[5])
            registered = {cmd.qualified_name for cmd in bot.tree.walk_commands() if not hasattr(cmd, "commands")}
            assert registered == examples.keys(), registered.symmetric_difference(examples)

            from prime_ai.slash_edits import FIELDS, ATTACHMENTS
            options = 0
            for path, route in local_slash.ALL_ROUTES.items():
                command = local_slash.registered(bot, path)
                accepted = {param.name for param in command.parameters}
                required = {param.name for param in command.parameters if param.required}
                supplied = route.parameters if hasattr(route, "parameters") else ({route.argument} if route.argument else set())
                assert required <= supplied <= accepted, (path, required, supplied, accepted)
                from prime_ai.slash_phrases import EXTRA_FIELDS
                assert EXTRA_FIELDS.get(path, set()) <= accepted - required, path
                coverage = supplied | EXTRA_FIELDS.get(path, set()) | FIELDS.get(path, set())
                if path in ATTACHMENTS:
                    coverage.add(ATTACHMENTS[path])
                coverage |= {"help": {"category"}, "game ranked": {"game_key"}, "game xo": {"mode"}}.get(path, set())
                assert accepted == coverage, (path, accepted ^ coverage)
                options += len(accepted - required)
                assert not command.default_permissions, path
                for example in examples[path]:
                    request = agent_services.parse(example)
                    assert request.kind == "slash:" + path, (path, example)
                    values = dict(request.args)
                    if path == "services service_coupon":
                        values["coupon"] = "private-input"
                    inspect.signature(command.callback).bind(command.binding, None, **values)
                    for param in command.parameters:
                        if param.name not in values:
                            continue
                        value = values[param.name]
                        if param.choices:
                            assert value in [item.value for item in param.choices], (path, param.name)
                        if param.type == discord.AppCommandOptionType.integer:
                            assert type(value) is int, path
                        if param.type == discord.AppCommandOptionType.boolean:
                            assert type(value) is bool, path

            print("Optional parameters accounted for", options)
            print("Validated local slash bindings", len(local_slash.ALL_ROUTES))
            reviewed = command_catalog.build_reviewed_command_catalog(bot)
            rows = agent_tools.inventory(bot, discord.Object(id=111111111111111111), reviewed)
            print("extensions", len(bot.extensions), "slash", sum(r.startswith("global /") for r in rows),
                  "prefix", len(list(bot.walk_commands())), "aliases", sum(len(c.aliases) for c in bot.walk_commands()),
                  "reviewed writes", len(reviewed))
            if csv_path:
                write_inventory(csv_path, bot, reviewed)
            else:
                print("\n".join(rows))
            assert len(reviewed) == 15, "unexpected reviewed write command count"
            assert {"channels summon", "channels set_topic", "channels rename_voice"} <= {
                entry["qualified_name"] for entry in reviewed
            }
            for entry in reviewed:
                assert f"global /{entry['qualified_name']} → {entry['tool']}" in rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Write an offline inventory of global and prefix commands")
    with patch.dict(os.environ, DISCORD_TOKEN="offline-local-test", PRIME_AI_DISABLE_DURABLE_STORE="1"):
        asyncio.run(run(parser.parse_args().csv))
