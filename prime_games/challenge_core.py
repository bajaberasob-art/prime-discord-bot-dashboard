"""Common fair, durable round engine for skill-based arcade challenges."""
from __future__ import annotations
import random

ROUNDS_PER_PLAYER=3


def options_for(answer, distractors):
    values=list(dict.fromkeys([answer,*distractors]))
    if len(values)<4:
        raise ValueError("not_enough_options")
    distractors=[v for v in values if v!=answer]
    options=[answer,*random.sample(distractors,3)]
    random.shuffle(options)
    return options,options.index(answer)


def initial_challenge(players,generator):
    puzzles=[generator() for _ in range(len(players)*ROUNDS_PER_PLAYER)]
    return {"puzzles":puzzles,"round":0,"scores":{str(uid):0 for uid in players},"last":None}


def reduce_challenge(state,players,actor_id,action):
    from prime_games.registry import GameTransition
    current=state["round"]
    if not 0<=current<len(state["puzzles"]):
        raise ValueError("invalid_game_state")
    if actor_id!=players[current%len(players)]:
        raise ValueError("not_your_turn")
    answer=action.get("answer")
    puzzle=state["puzzles"][current]
    if type(answer) is not int or not 0<=answer<len(puzzle["options"]):
        raise ValueError("invalid_answer")
    correct=answer==puzzle["correct"]
    scores=dict(state["scores"])
    scores[str(actor_id)]+=int(correct)
    following=current+1
    updated={**state,"round":following,"scores":scores,"last":{"actor":actor_id,"correct":correct}}
    if following==len(state["puzzles"]):
        highest=max(scores.values())
        winners=[uid for uid in players if scores[str(uid)]==highest]
        return GameTransition(updated,None,winner_id=winners[0] if len(winners)==1 else None,is_draw=len(winners)>1)
    return GameTransition(updated,players[following%len(players)])
