"""Exercise the real local command tree with no Discord login or command sync."""
import ast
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


async def run():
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
            reviewed = command_catalog.build_reviewed_command_catalog(bot)
            rows = agent_tools.inventory(bot, discord.Object(id=111111111111111111), reviewed)
            print("extensions", len(bot.extensions), "slash", sum(r.startswith("global /") for r in rows),
                  "prefix", len(list(bot.walk_commands())), "aliases", sum(len(c.aliases) for c in bot.walk_commands()),
                  "reviewed writes", len(reviewed))
            print("\n".join(rows))
            assert len(reviewed) == 12, "missing reviewed write commands"
            for entry in reviewed:
                assert f"global /{entry['qualified_name']} → {entry['tool']}" in rows


if __name__ == "__main__":
    with patch.dict(os.environ, DISCORD_TOKEN="offline-local-test", PRIME_AI_DISABLE_DURABLE_STORE="1"):
        asyncio.run(run())
