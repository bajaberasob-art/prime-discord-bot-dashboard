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
    from routed_command_tree import LEGACY_SLASH_PATHS
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["نوع الأمر", "الاسم المسجل محليًا", "الأسماء البديلة الثابتة", "مسار A1 المراجع", "الأداة أو حدود الخدمة",
                         "حقول إلزامية", "حقول اختيارية", "قيم الاختيار"])
        for command in sorted(bot.tree.walk_commands(), key=lambda c: c.qualified_name):
            if hasattr(command, "commands"):
                continue
            name = command.qualified_name
            legacy = LEGACY_SLASH_PATHS.get(name, name)
            if name in writes:
                status, detail = "تنفيذ", writes[name]
            elif name in reads:
                status, detail = "قراءة", reads[name]
            elif legacy in services:
                status, detail = "خدمة محددة", services[legacy]
            else:
                status, detail = "لم يُحدّد ربط مباشر", ""
            params = command.parameters
            required = ", ".join(p.name for p in params if p.required)
            optional = ", ".join(p.name for p in params if not p.required)
            choices = " · ".join(f"{p.name} ({', '.join(str(c.value) for c in p.choices)})"
                                 for p in params if p.choices)
            writer.writerow(["سلاش", "/" + name, "", status, detail, required, optional, choices])
        for command in sorted(bot.walk_commands(), key=lambda c: c.qualified_name):
            name = command.qualified_name
            status = "إدارة A1 بالبادئة" if name.startswith("p1") else "لم يُحدّد ربط مباشر للبادئة"
            writer.writerow(["بادئة", name, "، ".join(command.aliases), status, "", "", "", ""])


async def run(csv_path=None):
    import aiohttp
    import discord
    import database
    import main
    from prime_ai import agent_tools, command_catalog

    with tempfile.TemporaryDirectory() as tmp, patch.object(database, "DB_NAME", str(Path(tmp) / "bot.db")), \
            patch.object(aiohttp.ClientSession, "_request", side_effect=AssertionError("unexpected network I/O")):
        await database.init_db()
        await main.ensure_profile_store_schema()
        await main.ensure_community_application_schema()
        await main.prime_ai_intelligence.ensure_schema()
        async with main.bot as bot:
            bot.session = aiohttp.ClientSession()
            # Loading the extensions registers commands and groups. Do not call
            # setup_hook, login, sync, or any callback from a command.
            for module in extension_names():
                await bot.load_extension(module)
            from server_command_access import restrict_visibility
            restrict_visibility(bot.tree)
            for name in ("admin", "channels", "chat", "jail", "manage", "sanctions"):
                group = bot.tree.get_command(name)
                assert group.default_permissions.administrator, name
            for name in ("wallet", "daily", "apply", "tools", "services"):
                member = bot.tree.get_command(name)
                assert not getattr(member.default_permissions, "administrator", False), name

            from prime_ai import local_slash
            from tests.p1_option_cases import direct_values, service_values
            doc = Path(__file__).resolve().parents[1] / "docs" / "P1_COMMANDS_AR.md"
            examples = {}
            for row in doc.read_text(encoding="utf-8").splitlines():
                if row.startswith("| `/"):
                    parts = row.replace("&#124;", "|").split("`")
                    examples[parts[1][1:]] = (parts[3], parts[5])
            registered = {cmd.qualified_name: cmd for cmd in bot.tree.walk_commands() if not hasattr(cmd, "commands")}
            # These destructive commands are Discord-only, with independent
            # coverage in test_clean_command.py, not exposed to P1 natural text.
            discord_only = {"clean amount", "clean all"}
            assert discord_only <= registered.keys()
            assert registered.keys() - discord_only == examples.keys(), (registered.keys() - discord_only) ^ examples.keys()

            from prime_ai import slash_edits, slash_phrases
            from routed_command_tree import LEGACY_SLASH_PATHS
            options = optional = choices = 0
            for current_path in sorted(registered.keys() - discord_only):
                path = LEGACY_SLASH_PATHS.get(current_path, current_path)
                direct = path in local_slash.ALL_ROUTES
                command = local_slash.registered(bot, path) if direct else registered[current_path]
                accepted = {p.name for p in command.parameters}
                if direct:
                    route = local_slash.ALL_ROUTES[path]
                    required = {p.name for p in command.parameters if p.required}
                    supplied = (route.parameters if hasattr(route, "parameters")
                                else {route.argument} if route.argument else set())
                    assert required <= supplied <= accepted, (path, required, supplied, accepted)
                    extra = slash_phrases.EXTRA_FIELDS.get(path, set()) | slash_edits.FIELDS.get(path, set())
                    assert extra <= accepted - required, (path, extra)
                options += len(accepted)
                optional += sum(not p.required for p in command.parameters)
                expected = {(p.name, choice.value) for p in command.parameters for choice in p.choices}
                choices += len(expected)
                seen, selected = set(), set()
                cases = direct_values if direct else service_values
                for values in cases(path, examples[current_path]):
                    inspect.signature(command.callback).bind(command.binding, None, **values)
                    seen.update(values)
                    for param in command.parameters:
                        if param.name not in values:
                            continue
                        value = values[param.name]
                        if param.choices:
                            selected.add((param.name, value))
                        if param.type == discord.AppCommandOptionType.integer:
                            assert type(value) is int, (path, param.name, value)
                            assert param.min_value is None or param.min_value <= value, path
                            assert param.max_value is None or value <= param.max_value, path
                        if param.type == discord.AppCommandOptionType.boolean:
                            assert type(value) is bool, path
                        if param.type == discord.AppCommandOptionType.string:
                            assert isinstance(value, str) or (param.name == "members" and isinstance(value, tuple)), path
                # The action engine owns confirmation for these service calls.
                # service_values checks its policy instead of inventing a chat argument.
                if path in {"channels delete_channel", "channels summon"}:
                    confirm = next(p for p in command.parameters if p.name == "confirm")
                    assert confirm.default is False and confirm.type == discord.AppCommandOptionType.boolean
                    assert "confirm" not in seen
                    seen.add("confirm")
                assert accepted == seen, (path, accepted ^ seen)
                assert selected == expected, (path, expected ^ selected)

            print("Parameter slots", options, "optional", optional, "choice values", choices)
            print("Direct slash bindings", len(local_slash.ALL_ROUTES),
                  "specialized services", sum(LEGACY_SLASH_PATHS.get(path, path) not in local_slash.ALL_ROUTES
                                              for path in registered))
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
