"""Versioned tactical XO rules; legacy games retain their original rules."""
from __future__ import annotations

MODES = {"tactical": 3, "grand": 5}


def initial_state(mode):
    if mode not in MODES:
        raise ValueError("invalid_xo_mode")
    size = MODES[mode]
    return {"xo_mode": mode, "board": [None] * (size * size),
            "pieces": {"X": [], "O": []}, "freeze_used": [],
            "blocked": None, "blocked_for": None, "moves": 0,
            "last_move": None, "winning_line": []}


def winning_line(board, size, mark, target):
    for row in range(size):
        for col in range(size):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                end_r, end_c = row + (target - 1) * dr, col + (target - 1) * dc
                if not (0 <= end_r < size and 0 <= end_c < size):
                    continue
                line = [(row + i * dr) * size + col + i * dc for i in range(target)]
                if all(board[i] == mark for i in line):
                    return line
    return []


def reduce_action(state, players, actor_id, action):
    from prime_games.registry import GameTransition
    size = MODES.get(state.get("xo_mode"))
    if size is None or len(state.get("board", [])) != size * size:
        raise ValueError("invalid_game_state")
    if len(players) != 2 or actor_id not in players:
        raise ValueError("not_a_player")
    mark = "X" if actor_id == players[0] else "O"
    other = players[1] if actor_id == players[0] else players[0]
    board = list(state["board"])
    used = list(state.get("freeze_used", []))
    blocked = state.get("blocked")
    pieces = {m: list(state["pieces"][m]) for m in ("X", "O")}
    kind = action.get("kind", "place")
    if kind not in ("place", "freeze"):
        raise ValueError("invalid_square")
    index = action.get("index")
    if type(index) is not int or not 0 <= index < len(board):
        raise ValueError("invalid_square")
    if board[index] is not None:
        raise ValueError("square_taken")
    if kind == "freeze":
        if state.get("studio_rules",{}).get("freeze") is False:
            raise ValueError("ability_disabled")
        if mark in used:
            raise ValueError("ability_used")
        if blocked is not None:
            raise ValueError("freeze_active")
        if board.count(None) < 2:
            raise ValueError("no_freeze_targets")
        return GameTransition({**state, "freeze_used": [*used, mark],
                               "blocked": index, "blocked_for": other}, actor_id)
    if index == blocked:
        raise ValueError("square_frozen")
    target = 3 if size == 3 else 4
    if len(pieces[mark]) >= target:
        board[pieces[mark].pop(0)] = None
    board[index] = mark
    pieces[mark].append(index)
    line = winning_line(board, size, mark, target)
    moves = int(state.get("moves", 0)) + 1
    next_state = {**state, "board": board, "pieces": pieces, "moves": moves,
                  "last_move": index, "winning_line": line}
    if state.get("blocked_for") == actor_id:
        next_state.update(blocked=None, blocked_for=None)
    if line:
        return GameTransition(next_state, None, winner_id=actor_id)
    if moves >= (state.get("studio_rules",{}).get("move_cap") or (60 if size == 3 else 100)):
        return GameTransition(next_state, None, is_draw=True)
    return GameTransition(next_state, other)
