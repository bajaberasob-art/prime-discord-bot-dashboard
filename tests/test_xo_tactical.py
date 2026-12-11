import unittest
from prime_games.registry import registry
from prime_games.xo_tactical import initial_state, winning_line


class TacticalXOTests(unittest.TestCase):
    players = [11, 22]
    game = registry.get("xo")

    def act(self, state, actor, index, kind="place"):
        return self.game.reduce_action(state, self.players, actor, {"index": index, "kind": kind})

    def test_freeze_survives_own_move_and_clears_after_opponent(self):
        state = initial_state("tactical")
        first = self.act(state, 11, 4, "freeze")
        self.assertEqual(first.next_player_id, 11)
        self.assertIsNone(state["blocked"])
        with self.assertRaisesRegex(ValueError, "square_frozen"):
            self.act(first.state, 11, 4)
        second = self.act(first.state, 11, 0)
        self.assertEqual(second.state["blocked"], 4)
        with self.assertRaisesRegex(ValueError, "square_frozen"):
            self.act(second.state, 22, 4)
        with self.assertRaisesRegex(ValueError, "freeze_active"):
            self.act(second.state, 22, 5, "freeze")
        third = self.act(second.state, 22, 1)
        self.assertIsNone(third.state["blocked"])
        with self.assertRaisesRegex(ValueError, "ability_used"):
            self.act(third.state, 11, 5, "freeze")

    def test_grand_win_and_rolling_limit(self):
        state = initial_state("grand")
        for actor,index in [(11,0),(22,5),(11,1),(22,6),(11,2),(22,7),(11,3)]:
            transition = self.act(state, actor, index)
            state = transition.state
        self.assertEqual(transition.winner_id, 11)
        self.assertEqual(state["winning_line"], [0,1,2,3])
        state = initial_state("grand")
        for index in (0, 2, 8, 11, 19):
            state = self.act(state, 11, index).state
        self.assertIsNone(state["board"][0])
        self.assertEqual(len(state["pieces"]["X"]), 4)

    def test_draw_limit_and_old_sessions(self):
        state = initial_state("tactical")
        state["moves"] = 59
        self.assertTrue(self.act(state, 11, 0).is_draw)
        classic = self.game.initial_state(self.players)
        self.assertNotIn("xo_mode", classic)
        self.assertEqual(self.act(classic, 11, 0).state["board"][0], "X")

    def test_diagonal_no_wrap_and_bad_input(self):
        board = [None]*25
        for i in (4,5,6,7):
            board[i] = "X"
        self.assertEqual(winning_line(board,5,"X",4), [])
        board = [None]*25
        for i in (4,8,12,16):
            board[i] = "O"
        self.assertEqual(winning_line(board,5,"O",4), [4,8,12,16])
        with self.assertRaisesRegex(ValueError, "invalid_square"):
            self.act(initial_state("grand"), 11, 25)
