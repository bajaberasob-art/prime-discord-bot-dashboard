import copy
import io
import unittest
from PIL import Image, ImageChops
from prime_games.registry import registry
from prime_games.classic_v2 import local_state
from prime_games.eclipse_phase2 import RENDERERS, PIPS
from prime_games.visual_kit import victory_gif


class EclipsePhaseTwoTests(unittest.TestCase):
    def session(self,key,modern=True):
        game=registry.get(key)
        return {"id":18,"game_key":key,"players":[1,2],
                "state":local_state(game,[1,2]) if modern else game.initial_state([1,2]),
                "current_player_id":1,"winner_id":None,"status":"active"}

    def render(self,session):
        return RENDERERS[session["game_key"]](session,["لاعب عربي طويل الاسم","Player Two"],[])

    def assert_same(self,a,b):
        self.assertIsNone(ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox())

    def test_all_modes_and_terminal_states(self):
        for key in RENDERERS:
            for modern in (True,False):
                s=self.session(key,modern)
                original=copy.deepcopy(s)
                image=self.render(s)
                self.assertEqual(s,original)
                self.assertEqual(image.size,(1200,760))
                for status in ("finished","cancelled"):
                    s.update(status=status,current_player_id=None,winner_id=1 if status=="finished" else None)
                    image=self.render(s)
                    buf=io.BytesIO()
                    image.save(buf,"PNG")
                    self.assertGreater(len(buf.getvalue()),1000)

    def test_rps_pending_choice_never_changes_pixels(self):
        s=self.session("rps")
        s["state"]["choices"]={"1":"rock"}
        a=self.render(s)
        s["state"]["choices"]={"1":"spock"}
        self.assert_same(a,self.render(s))

    def test_quiz_correct_index_never_changes_pixels(self):
        s=self.session("quiz")
        a=self.render(s)
        s["state"]["questions"][0]["correct"]=(s["state"]["questions"][0]["correct"]+1)%4
        self.assert_same(a,self.render(s))

    def test_word_answer_key_never_changes_pixels(self):
        s=self.session("word")
        a=self.render(s)
        s["state"]["puzzles"][0]["options"]=["private"]*4
        s["state"]["puzzles"][0]["correct"]=3
        self.assert_same(a,self.render(s))

    def test_dice_pips_and_victory_animation(self):
        self.assertEqual([len(PIPS[n]) for n in range(1,7)],list(range(1,7)))
        s=self.session("dice")
        s["state"]["round_rolls"]={"1":6}
        a=self.render(s)
        s["state"]["round_rolls"]={"1":1}
        self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),self.render(s).convert("RGB")).getbbox())
        s.update(status="finished",winner_id=1)
        data=victory_gif(self.render(s))
        self.assertIsNotNone(data)
        with Image.open(io.BytesIO(data)) as gif:
            self.assertGreater(gif.n_frames,1)

    def test_quiz_removed_option_and_word_hint_change_pixels(self):
        for key in ("quiz","word"):
            s=self.session(key)
            a=self.render(s)
            if key=="quiz":
                s["state"]["removed_options"]={"0":[1,2]}
            else:
                s["state"]["hints"]={"0":"م"}
            self.assertIsNotNone(ImageChops.difference(a.convert("RGB"),self.render(s).convert("RGB")).getbbox())
