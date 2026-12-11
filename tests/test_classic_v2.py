import unittest
from prime_games.registry import registry
from prime_games.classic_v2 import local_state, normalize_word


class ClassicArenaTests(unittest.TestCase):
    players=[11,22]

    def run_move(self,key,state,actor,**action):
        return registry.get(key).reduce_action(state,self.players,actor,action)

    def state(self,key):
        return local_state(registry.get(key),self.players)

    def test_gravity_flip_and_drop(self):
        s=self.run_move("connect4",self.state("connect4"),11,column=0).state
        s=self.run_move("connect4",s,22,arena_power="flip").state
        self.assertEqual(s["board"][0],"R")
        self.assertEqual(s["gravity"],"up")
        s=self.run_move("connect4",s,11,column=0).state
        self.assertEqual(s["board"][7],"R")
        with self.assertRaisesRegex(ValueError,"ability_used"):
            self.run_move("connect4",s,22,arena_power="flip")

    def test_memory_boost(self):
        s=self.state("memory")
        s["cards"]=["A","A"]+s["cards"][2:]
        s=self.run_move("memory",s,11,arena_power="boost").state
        s=self.run_move("memory",s,11,index=0).state
        s=self.run_move("memory",s,11,index=1).state
        self.assertEqual(s["scores"]["11"],2)
        self.assertIsNone(s["boost_for"])

    def test_elemental_sealed_and_heal(self):
        s=self.state("rps")
        s=self.run_move("rps",s,11,choice="spock").state
        self.assertEqual(s["choices"],{"11":"spock"})
        s=self.run_move("rps",s,22,choice="rock").state
        self.assertEqual(s["hp"]["22"],3)
        s=self.run_move("rps",s,22,arena_power="heal").state
        self.assertEqual(s["hp"]["22"],4)

    def test_dice_critical(self):
        s=self.state("dice")
        s["round_rolls"]={"11":6,"22":1};s["committed"]=["11"]
        s=self.run_move("dice",s,22,lock=True).state
        self.assertEqual(s["hp"]["22"],2)
        self.assertEqual(s["last_round"]["damage"],2)

    def test_quiz_fifty(self):
        s=self.state("quiz")
        s=self.run_move("quiz",s,11,arena_power="fifty").state
        removed=s["removed_options"]["0"]
        self.assertEqual(len(removed),2)
        self.assertNotIn(s["questions"][0]["correct"],removed)
        with self.assertRaisesRegex(ValueError,"invalid_answer"):
            self.run_move("quiz",s,11,answer=removed[0])

    def test_word_normalization_and_streak(self):
        self.assertEqual(normalize_word("أَلِف"),"الف")
        s=self.state("word")
        s["streaks"]["11"]=1
        p=s["puzzles"][0]
        s=self.run_move("word",s,11,answer_text=p["options"][p["correct"]]).state
        self.assertEqual(s["scores"]["11"],2)

    def test_legacy_unmodified(self):
        for key in ("connect4","memory","rps","dice","quiz","word"):
            self.assertNotIn("arena_v2",registry.get(key).initial_state(self.players))
