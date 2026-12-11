import io
import random
import unittest
from types import SimpleNamespace
from PIL import Image, ImageChops
from cogs.uno_visual import UNOState, UNOCard, render_uno_board
from cogs.musical_chairs import render_musical_chairs_image, render_musical_chairs_victory
from cogs.buckshot import BuckshotPlayer, render_buckshot_board
from prime_games.eclipse_multiplayer import uno_snapshot, frame_file


def member(uid):
    return SimpleNamespace(id=uid,name=f"P{uid}",display_name=f"لاعب {uid}")


def differs(a,b):
    return ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox() is not None


class EclipseMultiplayerTests(unittest.TestCase):
    def test_uno_all_eight_players_and_hidden_hand_faces(self):
        s=UNOState.new_game([member(i) for i in range(1,9)],random.Random(3))
        a=render_uno_board(s)
        self.assertEqual(a.size,(1240,820))
        p=s.players[0]
        p.hand=[UNOCard("red","1") for _ in p.hand]
        self.assertFalse(differs(a,render_uno_board(s)))
        snapshot=uno_snapshot(s)
        self.assertFalse(hasattr(snapshot.players[0],"hand"))
        s.current_color="blue" if s.current_color!="blue" else "red"
        self.assertTrue(differs(a,render_uno_board(s)))

    def test_chairs_decoys_match_phase_and_max_players(self):
        ps=[member(i) for i in range(1,11)]
        args=dict(alive_ids=list(range(1,11)),chair_count=9,active_chair_indices={0,1,2})
        a=render_musical_chairs_image(ps,phase="seating",**args)
        b=render_musical_chairs_image(ps,phase="seating",decoy_indices={20,21},**args)
        self.assertTrue(differs(a,b))
        a=render_musical_chairs_image(ps,phase="music",**args)
        b=render_musical_chairs_image(ps,phase="music",decoy_indices={20,21},**args)
        self.assertFalse(differs(a,b))
        self.assertEqual(a.size,(1200,944))

    def test_chairs_victory_gif(self):
        image=render_musical_chairs_victory([member(1),member(2)],1,4)
        file=frame_file(image,"champion.png",victory=True)
        try:
            self.assertEqual(file.filename,"champion.gif")
            with Image.open(file.fp) as gif:
                self.assertEqual(gif.format,"GIF")
                self.assertGreater(gif.n_frames,1)
        finally:file.close()

    def test_buckshot_empty_round_and_max_players(self):
        ps=[BuckshotPlayer(member(i)) for i in range(1,7)]
        ps[0].inventory={"magnifier"}
        a=render_buckshot_board(ps,shells_left=0,live_left=0,round_number=1,current_id=1)
        self.assertEqual(a.size,(1200,760))
        b=render_buckshot_board(ps,shells_left=6,live_left=3,round_number=1,current_id=2)
        self.assertTrue(differs(a,b))
        buf=io.BytesIO()
        b.save(buf,"PNG")
        self.assertGreater(len(buf.getvalue()),1000)
