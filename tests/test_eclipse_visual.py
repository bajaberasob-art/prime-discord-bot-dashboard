import io
import unittest
from PIL import Image, ImageChops

from prime_games.registry import registry
from prime_games.classic_v2 import local_state
from prime_games.xo_tactical import initial_state
from prime_games.visual_kit import WIDTH, HEIGHT, THEMES, _backdrop, victory_gif
from prime_games.eclipse_boards import RENDERERS


class EclipseVisualTests(unittest.TestCase):
    def session(self,key,state):
        return {"id":7,"game_key":key,"players":[1,2],"state":state,
                "current_player_id":1,"status":"active","winner_id":None}

    def test_all_first_phase_modes_render(self):
        cases=[("xo",registry.get("xo").initial_state([1,2])),
               ("xo",initial_state("tactical")),("xo",initial_state("grand")),
               ("connect4",local_state(registry.get("connect4"),[1,2])),
               ("memory",local_state(registry.get("memory"),[1,2]))]
        for key,state in cases:
            with self.subTest(key=key,state=state.get("xo_mode")):
                session=self.session(key,state)
                image=RENDERERS[key](session,["اسم عربي طويل جدا جدا","Player Two"],[])
                self.assertEqual(image.size,(WIDTH,HEIGHT))
                self.assertEqual(image.mode,"RGBA")
                buffer=io.BytesIO()
                image.save(buffer,"PNG")
                self.assertGreater(len(buffer.getvalue()),1000)

    def test_closed_memory_cards_never_render_their_values(self):
        state=registry.get("memory").initial_state([1,2])
        a=RENDERERS["memory"](self.session("memory",state),["A","B"],[])
        state["cards"]=list(reversed(state["cards"]))
        b=RENDERERS["memory"](self.session("memory",state),["A","B"],[])
        self.assertIsNone(ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox())

    def test_theme_background_cache_not_mutated(self):
        before=_backdrop("xo").copy()
        RENDERERS["xo"](self.session("xo",initial_state("grand")),["A","B"],[])
        self.assertIsNone(ImageChops.difference(before.convert("RGB"),_backdrop("xo").convert("RGB")).getbbox())

    def test_victory_gif_has_bounded_frames_and_size(self):
        image=RENDERERS["xo"](self.session("xo",initial_state("tactical")),["A","B"],[])
        data=victory_gif(image)
        self.assertIsNotNone(data)
        self.assertLessEqual(len(data),3*1024*1024)
        with Image.open(io.BytesIO(data)) as gif:
            self.assertEqual(gif.format,"GIF")
            self.assertGreater(gif.n_frames,1)
            self.assertLessEqual(gif.n_frames,6)
        self.assertIsNone(victory_gif(image,max_bytes=10))
