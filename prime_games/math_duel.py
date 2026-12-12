"""Math Duel: generated arithmetic puzzles with no repeated option."""
import random
from prime_games.challenge_core import initial_challenge, options_for, reduce_challenge


def puzzle():
    a,b=random.randint(3,15),random.randint(2,9)
    operation=random.choice(("+","−","×"))
    answer={"+":a+b,"−":a-b,"×":a*b}[operation]
    options,correct=options_for(answer,[answer+d for d in (-5,-3,-2,-1,1,2,3,5)])
    return {"prompt":f"{a} {operation} {b} = ?","options":[str(v) for v in options],"correct":correct}


def initial_state(players):
    return initial_challenge(players,puzzle)


reduce_action=reduce_challenge
