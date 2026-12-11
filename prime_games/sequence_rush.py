"""Sequence Rush: infer the next value in a generated number sequence."""
import random
from prime_games.challenge_core import initial_challenge, options_for, reduce_challenge


def puzzle():
    start=random.randint(2,12)
    step=random.randint(2,9)
    if random.choice((True,False)):
        values=[start+step*i for i in range(4)]
        answer=start+4*step
    else:
        values=[start+step*i*(i+1)//2 for i in range(4)]
        answer=start+step*10
    options,correct=options_for(answer,[answer+d for d in (-2*step,-step,-2,-1,1,2,step,2*step)])
    return {"prompt":"   ".join(str(v) for v in values)+"   ?","options":[str(v) for v in options],"correct":correct}


def initial_state(players):
    return initial_challenge(players,puzzle)


reduce_action=reduce_challenge
