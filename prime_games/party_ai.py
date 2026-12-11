"""Simulated party contestants use explicitly labeled, bounded puzzle accuracy."""
import asyncio
import random
from prime_games.computer_seats import seat,actor_label
from prime_games.party_data import COUNTRIES

def participants(count,level):
    return [seat(i,level) for i in range(1,count+1)]

async def answer_round(round_,bots,seconds):
    async def attempt(bot):
        accuracy={"easy":.35,"medium":.60,"hard":.83}[bot.difficulty]
        delay={"easy":.70,"medium":.48,"hard":.30}[bot.difficulty]
        await asyncio.sleep(max(1.5,seconds*(delay+random.uniform(0,.18))))
        if round_.closed:return
        puzzle=round_.puzzle
        if puzzle.location:
            # A simulated guess, not image recognition or exact location access.
            code=puzzle.location[0] if random.random()<accuracy else random.choice(tuple(COUNTRIES))
            guess=COUNTRIES[code][0]
        elif puzzle.answers and random.random()<accuracy:guess=puzzle.answers[0]
        else:return
        round_.accept(bot.id,guess,round_.message_id+1)
    jobs=[asyncio.create_task(attempt(bot)) for bot in bots]
    try:await asyncio.gather(*jobs)
    finally:
        for task in jobs:task.cancel()
        await asyncio.gather(*jobs,return_exceptions=True)
