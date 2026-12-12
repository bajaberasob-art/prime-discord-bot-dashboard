"""Local XO practice: no network provider, no currency or ranked rewards."""
from __future__ import annotations

import random

LINES = ((0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6))


def outcome(board):
    for a,b,c in LINES:
        if board[a] and board[a]==board[b]==board[c]:
            return board[a]
    return "draw" if all(board) else None


def _score(board,turn,depth):
    result=outcome(board)
    if result:
        return 10-depth if result=="O" else depth-10 if result=="X" else 0
    values=[]
    for i,value in enumerate(board):
        if value is None:
            next_board=list(board)
            next_board[i]=turn
            values.append(_score(next_board,"X" if turn=="O" else "O",depth+1))
    return max(values) if turn=="O" else min(values)


def ai_move(board,difficulty="hard",rng=None):
    if difficulty not in {"easy","medium","hard"}:
        raise ValueError("invalid_difficulty")
    if outcome(board):
        return None
    rng=rng or random
    available=[i for i,value in enumerate(board) if value is None]
    if difficulty=="easy":
        return rng.choice(available)
    if difficulty=="medium":
        for mark in ("O","X"):
            for i in available:
                probe=list(board);probe[i]=mark
                if outcome(probe)==mark:
                    return i
        return 4 if 4 in available else rng.choice(available)
    scores={}
    for i in available:
        probe=list(board);probe[i]="O"
        scores[i]=_score(probe,"X",1)
    best=max(scores.values())
    return rng.choice([i for i,v in scores.items() if v==best])


def play_turn(board,index,difficulty):
    if type(index) is not int or not 0<=index<9 or board[index] is not None or outcome(board):
        raise ValueError("invalid_move")
    next_board=list(board);next_board[index]="X"
    if not outcome(next_board):
        move=ai_move(next_board,difficulty)
        if move is not None:
            next_board[move]="O"
    return next_board
