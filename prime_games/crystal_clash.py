"""Crystal Clash: a tactical, turn-based 2–6 player arcade game."""
from __future__ import annotations

import random


def initial_state(players):
    values = [1,1,1,1,2,2,2,2,3,3,3,3,4,4,5,5]
    random.shuffle(values)
    return {"values":values,"owners":[None]*16,
            "scores":{str(uid):0 for uid in players},
            "moves":0,"max_moves":16//len(players)*len(players)}


def reduce_action(state, players, actor_id, action):
    # Import lazily: the registry owns the shared transition contract.
    from prime_games.registry import GameTransition
    if actor_id not in players:
        raise ValueError("not_a_player")
    index = action.get("index")
    if type(index) is not int or not 0 <= index < 16:
        raise ValueError("invalid_square")
    owners = list(state["owners"])
    values = list(state["values"])
    scores = dict(state["scores"])
    if len(owners) != 16 or len(values) != 16 or owners[index] is not None:
        raise ValueError("square_taken")
    r,c = divmod(index,4)
    adjacent = [rr*4+cc for rr,cc in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)) if 0<=rr<4 and 0<=cc<4]
    bonus = sum(owners[i] == actor_id for i in adjacent)
    points = values[index]+bonus
    owners[index] = actor_id
    scores[str(actor_id)] += points
    moves = int(state["moves"])+1
    updated = {**state,"owners":owners,"scores":scores,"moves":moves,
               "last_move":{"player":actor_id,"index":index,"points":points,"bonus":bonus}}
    if moves >= state["max_moves"]:
        best = max(scores.values())
        winners = [uid for uid in players if scores[str(uid)]==best]
        return GameTransition(updated,None,winner_id=winners[0] if len(winners)==1 else None,is_draw=len(winners)>1)
    return GameTransition(updated,players[(players.index(actor_id)+1)%len(players)])
