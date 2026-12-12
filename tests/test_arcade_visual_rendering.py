import unittest
from types import SimpleNamespace
from PIL import Image

from prime_games.arcade_art import render_game_cover
from prime_games.registry import registry
from prime_games.practice_ui import practice_art
from prime_games.lobby_ui import room_file,ArcadeLobbyView
from prime_games.classic_renderer import render_classic_game


class ArcadeVisualRenderingTests(unittest.IsolatedAsyncioTestCase):
    def check_png(self,file,size):
        try:
            with Image.open(file.fp) as image:
                self.assertIn(image.size, size if isinstance(size[0],tuple) else (size,))
                self.assertEqual(image.format,"PNG")
                image.verify()
        finally:
            file.close()

    def test_distinct_game_covers_and_training_png(self):
        for game in registry.all():
            self.check_png(render_game_cover(game.key),((1200,520),(1280,720)))
        self.check_png(practice_art([None]*9,"medium"),(1000,650))

    async def test_room_and_multiplayer_board_render(self):
        from unittest.mock import AsyncMock,patch
        guild=SimpleNamespace(id=1,get_member=lambda _:None)
        room={"id":"abc","game_key":"crystal","capacity":6,"players":[1,2,3],"host_id":1}
        with patch('prime_games.lobby_ui.game_entry',new=AsyncMock(return_value={'name':'صراع الكريستال'})):
            self.check_png(await room_file(room,guild),(1200,600))
        game=registry.get("crystal")
        players=[1,2,3,4,5,6]
        session={"id":1,"game_key":"crystal","players":players,"state":game.initial_state(players),"current_player_id":1,"status":"active","winner_id":None}
        image=await render_classic_game(session,guild)
        self.assertEqual(image.size,(1200,760))

    async def test_persistent_lobby_buttons(self):
        async def start(*args): pass
        view=ArcadeLobbyView("abc",start)
        self.assertIsNone(view.timeout)
        self.assertEqual(len(view.children),4)
        self.assertTrue(all(item.custom_id.startswith("prime:room:abc:") for item in view.children))
        self.assertIs(view.lock,ArcadeLobbyView("abc",start).lock)
