"""New local classic modes; existing World, tournament and saved games retain v1."""
from __future__ import annotations

import random
import unicodedata
from dataclasses import replace

KEYS = {"connect4", "memory", "dice", "rps", "quiz", "word"}
ELEMENTS = {
    "rock": {"scissors", "lizard"},
    "paper": {"rock", "spock"},
    "scissors": {"paper", "lizard"},
    "lizard": {"spock", "paper"},
    "spock": {"scissors", "rock"},
}
TITLES = {"connect4": "GRAVITY WARS", "memory": "MIND ARENA",
          "dice": "DICE WARRIORS", "rps": "ELEMENTAL FIGHT",
          "quiz": "MILLIONAIRE ARENA", "word": "SECRET VAULT"}


def local_state(game, players):
    state = game.initial_state(players)
    if game.key not in KEYS:
        return state
    state.update(arena_v2=True, arena_used={}, arena_event="")
    if game.key == "connect4":
        state.update(gravity="down", winning_line=[], moves=0)
    elif game.key in {"dice", "rps"}:
        state["hp"] = {str(p): 4 for p in players}
    elif game.key == "quiz":
        extra = [
            {"question":"أي عنصر رمزه Fe؟","options":["ذهب","حديد","فضة","نحاس"],"correct":1},
            {"question":"ما عاصمة الأرجنتين؟","options":["ليما","سانتياغو","بوينس آيرس","مونتيفيديو"],"correct":2},
            {"question":"كم عدد أضلاع المضلع العشاري؟","options":["8","9","10","12"],"correct":2},
            {"question":"أي غاز يشكل معظم الغلاف الجوي؟","options":["أكسجين","نيتروجين","هيدروجين","هيليوم"],"correct":1},
            {"question":"ما الكوكب ذو أقصر سنة؟","options":["عطارد","المريخ","الأرض","زحل"],"correct":0},
            {"question":"ما وحدة قياس المقاومة الكهربائية؟","options":["واط","أوم","فولت","أمبير"],"correct":1},
        ]
        first = list(state["questions"])
        # Equal difficulty distribution for alternating turns.
        state["questions"] = [q for pair in zip(first[:4], random.sample(extra, 4)) for q in pair]
        state["questions"] = [dict(q, value=1 if i < 4 else 2) for i,q in enumerate(state["questions"])]
        state["removed_options"] = {}
    elif game.key == "word":
        state["streaks"] = {str(p): 0 for p in players}
    return state


def _transition(state, next_id=None, winner=None, draw=False):
    from prime_games.registry import GameTransition
    return GameTransition(state, next_id, winner_id=winner, is_draw=draw)


def _use(state, actor, power):
    used = {k: list(v) for k,v in state.get("arena_used", {}).items()}
    key = str(actor)
    if power in used.get(key, []):
        raise ValueError("ability_used")
    used.setdefault(key, []).append(power)
    return used


def _other(players, actor):
    return players[1] if actor == players[0] else players[0]


def _lines(board, mark):
    for row in range(6):
        for col in range(7):
            for dr,dc in ((0,1),(1,0),(1,1),(1,-1)):
                if 0 <= row+3*dr < 6 and 0 <= col+3*dc < 7:
                    cells = [(row+n*dr)*7+col+n*dc for n in range(4)]
                    if all(board[i]==mark for i in cells):
                        return cells
    return []


def gravity_move(state, players, actor, action):
    board = list(state["board"])
    if len(board) != 42:
        raise ValueError("invalid_game_state")
    mark = "R" if actor == players[0] else "Y"
    gravity = state["gravity"]
    used = state.get("arena_used", {})
    power = action.get("arena_power")
    event = ""
    last = None
    if power and power!="flip":
        raise ValueError("ability_unavailable")
    if power == "flip":
        used = _use(state, actor, power)
        gravity = "up" if gravity == "down" else "down"
        for col in range(7):
            values = [board[row*7+col] for row in range(6) if board[row*7+col] is not None]
            values = values + [None]*(6-len(values)) if gravity=="up" else [None]*(6-len(values))+values
            for row,value in enumerate(values):
                board[row*7+col] = value
        event = "انقلبت الجاذبية"
    else:
        column = action.get("column")
        if type(column) is not int or not 0<=column<7:
            raise ValueError("invalid_column")
        rows = range(6) if gravity=="up" else range(5,-1,-1)
        row = next((row for row in rows if board[row*7+column] is None),None)
        if row is None:
            raise ValueError("column_full")
        board[row*7+column] = mark
        last = {"row":row,"column":column}
    a,b = _lines(board,"R"),_lines(board,"Y")
    next_state = {**state,"board":board,"gravity":gravity,"arena_used":used,
                  "arena_event":event,"last_move":last,"winning_line":a+b,
                  "moves":state.get("moves",0)+1}
    if a and b:
        return _transition(next_state,draw=True)
    if a or b:
        return _transition(next_state,winner=players[0] if a else players[1])
    if all(board):
        return _transition(next_state,draw=True)
    return _transition(next_state,_other(players,actor))


def normalize_word(value):
    text = unicodedata.normalize("NFKC",str(value)).casefold()
    return "".join(c for c in text if not c.isspace() and c!="ـ" and unicodedata.category(c)!="Mn").translate(str.maketrans("أإآٱى","ااااي"))


def reduce_v2(key, state, players, actor, action, legacy):
    if actor not in players:
        raise ValueError("not_a_player")
    uid = str(actor)
    power = action.get("arena_power")
    if key == "connect4":
        return gravity_move(state,players,actor,action)
    if power:
        used = _use(state,actor,power)
        next_state = {**state,"arena_used":used,"arena_event":""}
        if key in {"dice","rps"} and power=="heal":
            hp = dict(state["hp"])
            if hp[uid]>=state.get("max_hp",4) or uid in state.get("committed",[]) or uid in state.get("choices",{}):
                raise ValueError("ability_unavailable")
            hp[uid]+=1
            next_state.update(hp=hp,arena_event="استعادة قلب")
        elif key=="memory" and power=="boost":
            if state.get("pending_index") is not None:
                raise ValueError("ability_unavailable")
            next_state.update(boost_for=uid,arena_event="مضاعف الزوج التالي")
        elif key=="quiz" and power=="fifty":
            idx=state["question_index"]
            q=state["questions"][idx]
            removed=[i for i in range(len(q["options"])) if i!=q["correct"]][:2]
            next_state.update(removed_options={**state.get("removed_options",{}),str(idx):removed},arena_event="حذف إجابتين خاطئتين")
        elif key=="word" and power=="reveal":
            idx=state["round_index"]
            p=state["puzzles"][idx]
            if str(idx) in state.get("hints",{}):
                raise ValueError("hint_used")
            word=p["options"][p["correct"]]
            next_state.update(hints={**state.get("hints",{}),str(idx):word[:2]},
                              hint_costs={**state.get("hint_costs",{}),str(idx):False},
                              arena_event="كشف حرفين مقابل نقطة الجولة")
        else:
            raise ValueError("ability_unavailable")
        return _transition(next_state,actor)
    state={**state,"arena_event":""}
    if key=="quiz":
        idx=state["question_index"]
        if action.get("answer") in state.get("removed_options",{}).get(str(idx),[]):
            raise ValueError("invalid_answer")
    if key=="rps" and "choice" in action:
        choice=action["choice"]
        if choice not in ELEMENTS:
            raise ValueError("invalid_choice")
        choices=dict(state.get("choices",{}))
        if uid in choices:
            raise ValueError("already_chose")
        choices[uid]=choice
        if len(choices)<2:
            return _transition({**state,"choices":choices},_other(players,actor))
        first,second=(choices[str(p)] for p in players)
        winner=None if first==second else players[0] if second in ELEMENTS[first] else players[1]
        hp=dict(state["hp"]);scores=dict(state["scores"]);damage=0
        if winner is not None:
            loser=_other(players,winner)
            active=state.get("active_abilities",{})
            damage=2 if "double" in active.get(str(winner),[]) else 1
            if "shield" in active.get(str(loser),[]):damage=0
            hp[str(loser)]=max(0,hp[str(loser)]-damage)
            scores[str(winner)]+=1
        ns={**state,"choices":{},"hp":hp,"scores":scores,"active_abilities":{},
            "round":state["round"]+1,"last_round":{"choices":choices,"winner_id":winner,"damage":damage}}
        if winner is not None and hp[str(_other(players,winner))]==0:
            return _transition(ns,winner=winner)
        if ns["round"]>state.get("studio_rules",{}).get("round_cap",20):
            return _transition(ns,winner=players[0] if hp[str(players[0])]>hp[str(players[1])] else players[1] if hp[str(players[1])]>hp[str(players[0])] else None,draw=hp[str(players[0])]==hp[str(players[1])])
        return _transition(ns,players[(ns["round"]-1)%2])
    if key=="word" and "answer_text" in action:
        p=state["puzzles"][state["round_index"]]
        correct=p["options"][p["correct"]]
        action={**action,"answer_text":correct if normalize_word(action["answer_text"])==normalize_word(correct) else ""}
    result=legacy(state,players,actor,action)
    ns=result.state
    if key=="memory" and state.get("boost_for")==uid and action.get("index") is not None and state.get("pending_index") is not None:
        ns={**ns,"boost_for":None}
        if ns.get("last_match"):
            ns["scores"]={**ns["scores"],uid:ns["scores"][uid]+ns.get("combo_multiplier",1)}
            ns["arena_event"]="زوج مضاعف"
    if key=="quiz" and (ns.get("last_answer") or {}).get("correct") and not power:
        extra=state["questions"][state["question_index"]].get("value",1)-1
        ns["scores"]={**ns["scores"],uid:ns["scores"][uid]+extra}
    if key=="word" and "answer_text" in action:
        streaks=dict(state.get("streaks",{}))
        correct=ns.get("last_answer",{}).get("correct") and str(state["round_index"]) not in state.get("hints",{})
        streaks[uid]=streaks.get(uid,0)+1 if correct else 0
        ns["streaks"]=streaks
        if streaks[uid]>=2:
            ns["scores"]={**ns["scores"],uid:ns["scores"][uid]+1}
            ns["arena_event"]="مكافأة سلسلة الإجابات"
    if key=="dice" and action.get("lock") and not ns.get("committed") and ns.get("last_round"):
        lr=ns["last_round"]; winner=lr.get("winner_id")
        if state.get("studio_rules",{}).get("critical",True) and winner is not None and lr.get("damage",0)>0 and lr["rolls"][str(winner)]==6:
            loser=_other(players,winner)
            ns["hp"]={**ns["hp"],str(loser):max(0,ns["hp"][str(loser)]-1)}
            ns["last_round"]={**lr,"damage":lr["damage"]+1}
            ns["arena_event"]="ضربة حرجة"
            if ns["hp"][str(loser)]==0:
                return _transition(ns,winner=winner)
        if ns["round"]>state.get("studio_rules",{}).get("round_cap",20) and result.winner_id is None:
            a,b=(ns["hp"][str(p)] for p in players)
            return _transition(ns,winner=players[0] if a>b else players[1] if b>a else None,draw=a==b)
        if result.next_player_id is not None:
            return _transition(ns,players[(ns["round"]-1)%2])
    if key in {"memory","quiz","word"} and (result.winner_id is not None or result.is_draw):
        a,b=(ns["scores"].get(str(p),0) for p in players)
        return _transition(ns,winner=players[0] if a>b else players[1] if b>a else None,draw=a==b)
    return replace(result,state=ns)
