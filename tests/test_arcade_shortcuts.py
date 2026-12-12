import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from prime_games.shortcuts import GROUPS,resolve_shortcut,shortcut_sections
from prime_games.registry import registry
from prime_games.party_data import GAMES,puzzles_for
from prime_games.legacy_library import LEGACY_GAMES
from prime_games.launch_context import LaunchContext
from prime_games.party_core import Round
from cogs.games import Games


class ShortcutTests(unittest.IsolatedAsyncioTestCase):
    def test_every_real_game_has_shortcut(self):
        self.assertEqual(set(GROUPS["room"]),{game.key for game in registry.all()})
        self.assertEqual(set(GROUPS["party"]),set(GAMES))
        self.assertEqual(set(GROUPS["live"]),set(LEGACY_GAMES))
        for family,games in GROUPS.items():
            for key,aliases in games.items():
                for alias in aliases:self.assertEqual(resolve_shortcut("."+alias),(family,key))
        self.assertTrue(all(len(lines)<=1024 for _,lines in shortcut_sections()))

    def test_exact_arabic_english_and_unknown_messages(self):
        for alias,target in ((".مافيا",("live","mafia")),(".أعلام",("party","flag")),(".خمن",("party","geo")),(".XO",("room","xo")),(".فكك",("party","split"))):
            self.assertEqual(resolve_shortcut(alias),target)
        for text in ("مافيا",".مافيا الآن",".unknown","مرحبا","..مافيا"):
            self.assertIsNone(resolve_shortcut(text))

    def test_split_requires_spaced_letters(self):
        puzzle=puzzles_for("split",1)[0]
        r=Round(puzzle,100,10)
        self.assertFalse(r.accept(1,puzzle.image_text,11,now=1))
        self.assertTrue(r.accept(2,puzzle.answers[0],12,now=1))

    def message(self,content):
        user=SimpleNamespace(id=1,bot=False)
        channel=SimpleNamespace(id=2,send=AsyncMock(),permissions_for=lambda _:SimpleNamespace(manage_messages=False))
        return SimpleNamespace(content=content,guild=SimpleNamespace(id=3),channel=channel,author=user,webhook_id=None)

    async def test_shortcut_dispatch_and_denied_policy(self):
        from command_policy_service import CommandPolicyDenied
        legacy=SimpleNamespace(launch_arcade=AsyncMock())
        cog=Games(SimpleNamespace(get_cog=lambda _:legacy))
        cog.party.open=AsyncMock()
        cog._open_room=AsyncMock()
        with patch("cogs.games.resolve_guild_shortcut",new=AsyncMock(side_effect=lambda guild,content:resolve_shortcut(content))),patch("cogs.games.game_entry",new=AsyncMock(return_value={"enabled":True})),patch("cogs.games.ensure_command_policy",new=AsyncMock()):
            self.assertTrue(await cog.handle_shortcut(self.message(".مافيا")))
            self.assertIsInstance(legacy.launch_arcade.await_args.args[0],LaunchContext)
            await cog.handle_shortcut(self.message(".اعلام"))
            self.assertEqual(cog.party.open.await_args.args[1],"flag")
            await cog.handle_shortcut(self.message(".xo"))
            self.assertEqual(cog._open_room.await_args.args[1],"xo")
            self.assertFalse(await cog.handle_shortcut(self.message("فرنسا")))
        legacy.launch_arcade.reset_mock()
        with patch("cogs.games.resolve_guild_shortcut",new=AsyncMock(return_value=("live","mafia"))),patch("cogs.games.ensure_command_policy",new=AsyncMock(side_effect=CommandPolicyDenied("disabled"))):
            self.assertTrue(await cog.handle_shortcut(self.message(".مافيا")))
            legacy.launch_arcade.assert_not_awaited()

    async def test_chat_context_uses_real_channel_and_no_fake_ephemeral(self):
        message=self.message(".مافيا")
        ctx=LaunchContext(message=message)
        await ctx.ack()
        await ctx.notify("notice")
        self.assertNotIn("ephemeral",message.channel.send.await_args.kwargs)
        await ctx.publish(content="game")
        self.assertEqual(message.channel.send.await_args.kwargs,{"content":"game"})
