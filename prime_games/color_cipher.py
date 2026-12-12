"""Color Cipher: choose the code of the requested color in a shuffled legend.

Color names accompany swatches so the game remains usable without color vision.
"""
import random
from prime_games.challenge_core import initial_challenge, reduce_challenge

COLORS=(("أحمر","#FF6482"),("أزرق","#5B9BFF"),("أخضر","#47D8A1"),
        ("ذهبي","#FFD365"),("بنفسجي","#B58CFF"),("برتقالي","#FF9254"))


def puzzle():
    legend=random.sample(COLORS,4)
    codes=random.sample(["A1","B2","C3","D4","E5","F6"],4)
    target=random.randrange(4)
    options=list(codes)
    random.shuffle(options)
    return {"prompt":f"اختر رمز اللون {legend[target][0]}",
            "legend":[{"name":name,"color":color,"code":code} for (name,color),code in zip(legend,codes)],
            "options":options,"correct":options.index(codes[target])}


def initial_state(players):
    return initial_challenge(players,puzzle)


reduce_action=reduce_challenge
