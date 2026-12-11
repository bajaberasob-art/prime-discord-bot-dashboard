import unittest
from prime_games.registry import registry
from prime_games.crystal_clash import initial_state, reduce_action


class CrystalClashTests(unittest.TestCase):
    def test_balanced_moves_and_terminal_result(self):
        for count in range(2,7):
            players=list(range(1,count+1))
            state=initial_state(players)
            for index in range(state["max_moves"]):
                actor=players[index%count]
                result=reduce_action(state,players,actor,{"index":index})
                state=result.state
                if index+1<state["max_moves"]:
                    self.assertEqual(result.next_player_id,players[(index+1)%count])
                else:
                    self.assertTrue(result.is_draw or result.winner_id in players)
                    self.assertIsNone(result.next_player_id)
            self.assertEqual(len({state["owners"].count(uid) for uid in players}),1)

    def test_adjacency_and_claim_validation(self):
        players=[10,20]
        state=initial_state(players)
        first=reduce_action(state,players,10,{"index":0})
        second=reduce_action(first.state,players,20,{"index":15})
        third=reduce_action(second.state,players,10,{"index":1})
        self.assertEqual(third.state["last_move"]["bonus"],1)
        with self.assertRaisesRegex(ValueError,"square_taken"):
            reduce_action(third.state,players,20,{"index":0})
        self.assertEqual(registry.get("crystal").max_players,6)
