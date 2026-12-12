import random
import unittest
from prime_games.practice import ai_move,outcome,play_turn


class ArcadePracticeTests(unittest.TestCase):
    def test_tactical_ai_blocks_or_wins(self):
        self.assertEqual(ai_move(["X","X",None,None,"O",None,None,None,None],"medium"),2)
        self.assertEqual(ai_move(["O","O",None,"X","X",None,None,None,None],"hard"),2)

    def test_hard_ai_cannot_lose(self):
        def visit(board):
            if outcome(board):
                self.assertNotEqual(outcome(board),"X")
                return
            for i,mark in enumerate(board):
                if mark is None:
                    probe=list(board);probe[i]="X"
                    if not outcome(probe):
                        probe[ai_move(probe,"hard",random.Random(0))]="O"
                    visit(probe)
        visit([None]*9)

    def test_turn_and_invalid_move(self):
        board=play_turn([None]*9,4,"easy")
        self.assertEqual(board.count("X"),1)
        self.assertEqual(board.count("O"),1)
        with self.assertRaises(ValueError):
            play_turn(board,4,"easy")
