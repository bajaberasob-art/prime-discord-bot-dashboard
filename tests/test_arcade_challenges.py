import unittest
from prime_games.registry import registry
from prime_games import math_duel,sequence_rush,color_cipher

class ChallengeTests(unittest.TestCase):
    def test_generated_puzzles_have_unique_valid_answers(self):
        for module in (math_duel,sequence_rush,color_cipher):
            for _ in range(30):
                puzzle=module.puzzle()
                self.assertEqual(len(set(puzzle["options"])),4)
                self.assertIn(puzzle["correct"],range(4))

    def test_rounds_are_fair_and_terminal(self):
        for key in ("math","sequence","color"):
            game=registry.get(key)
            for count in (2,3,4):
                players=list(range(1,count+1))
                state=game.initial_state(players)
                for index in range(len(state["puzzles"])):
                    actor=players[index%count]
                    answer=state["puzzles"][index]["correct"]
                    if actor!=players[0]:
                        answer=(answer+1)%4
                    result=game.reduce_action(state,players,actor,{"answer":answer})
                    state=result.state
                self.assertEqual(result.winner_id,players[0])
                self.assertEqual(state["scores"][str(players[0])],3)
                self.assertIsNone(result.next_player_id)
