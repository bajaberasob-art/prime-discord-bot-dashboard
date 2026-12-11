import random
import unittest
from prime_games.ai_academy import TrainingMatch,KEYS,capacity
from prime_games.studio import defaults
from prime_games.studio_rules import defaults as rules_defaults


class AcademyTests(unittest.TestCase):
    def test_every_game_with_maximum_bots_uses_legal_actions(self):
        self.assertEqual(len(KEYS),13)
        for key in KEYS:
            with self.subTest(game=key):
                m=TrainingMatch(key,capacity(key)-1,"hard",rng=random.Random(17))
                self.assertEqual(len(m.players),capacity(key))
                self.assertEqual(m.current,1)
                self.assertEqual(len(m.names),len(m.players))
                for _ in range(50):
                    if m.finished:break
                    self.assertEqual(m.current,1)
                    actions=m.actions()
                    self.assertTrue(actions)
                    # Prefer ordinary legal moves; no private answer selection by the human.
                    a=next((a for _,a in actions if not any(k in a for k in ("arena_power","power","kind","ability","hint","trap","swap","call","reroll"))),actions[0][1])
                    m.step(a)
                    m.run_ai()
                    self.assertTrue(m.finished or m.current==1)
                self.assertGreater(m.moves,0)
                self.assertGreaterEqual(m.image().width,900)

    def test_bot_counts_reject_overflow_and_zero(self):
        for key in KEYS:
            for count in (0,capacity(key),True):
                with self.assertRaises(ValueError):TrainingMatch(key,count,"easy")
        self.assertEqual(capacity("uno_visual")-1,7)
        self.assertEqual(capacity("crystal")-1,5)
        for key in ("math","sequence","color"):
            self.assertEqual(capacity(key)-1,3)

    def test_three_levels_and_grand_mode(self):
        for level in ("easy","medium","hard"):
            m=TrainingMatch("xo",1,level,{"mode":"grand","rules":rules_defaults("xo")},rng=random.Random(4))
            self.assertEqual(len(m.state["board"]),25)
            m.step({"index":12});m.run_ai()
            self.assertTrue(m.finished or m.current==1)
            self.assertEqual(len(m.state["board"]),25)

    def test_disabled_power_and_health(self):
        settings=defaults("dice")
        settings["rules"]={**rules_defaults("dice"),"health":6,"double":False}
        m=TrainingMatch("dice",1,"hard",settings)
        self.assertEqual(m.state["hp"],{"1":6,"2":6})
        self.assertNotIn({"ability":"double"},[a for _,a in m.actions()])
        with self.assertRaises(ValueError):m.step({"ability":"double"})

    def test_memory_only_records_opened_cards(self):
        m=TrainingMatch("memory",1,"hard",rng=random.Random(9))
        self.assertEqual(m.memory,{})
        m.step({"index":0})
        self.assertEqual(set(m.memory),{0})
        m.step({"index":1})
        self.assertEqual(set(m.memory),{0,1})

    def test_rps_pending_choice_not_read_by_policy(self):
        m=TrainingMatch("rps",1,"medium",rng=random.Random(11))
        m.step({"choice":"rock"})
        first=m.ai_action()
        m.rng.seed(11)
        m.state["choices"]["1"]="paper"
        self.assertEqual(first,m.ai_action())

    def test_uno_ai_uses_only_legal_hand(self):
        m=TrainingMatch("uno_visual",7,"hard",rng=random.Random(18))
        for _ in range(12):
            if m.finished:break
            if m.current!=1:
                a=m.ai_action()
                self.assertIn(a,[a for _,a in m.actions()])
            else:a=m.actions()[0][1]
            m.step(a)
