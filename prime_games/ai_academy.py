"""Local AI academy. No Discord impersonation, provider, wallet or ranking writes."""
from __future__ import annotations
import copy
import random
from types import SimpleNamespace
from prime_games.registry import registry

EXTRA={"uno_visual":("UNO",8),"connect4_power":("Connect 4 Power",2)}
KEYS=tuple(g.key for g in registry.all())+tuple(EXTRA)
LEVELS=("easy","medium","hard")
POWER_LABELS={"freeze":"تجميد","flip":"قلب الجاذبية","boost":"مضاعفة","heal":"علاج","double":"ضربة مزدوجة","shield":"درع","reroll":"إعادة الرمي","trap":"خلط","fifty":"حذف إجابتين","hint":"تلميح","reveal":"كشف حرفين"}


def capacity(key):
    return EXTRA[key][1] if key in EXTRA else registry.get(key).max_players


def label(key):
    return EXTRA[key][0] if key in EXTRA else registry.get(key).name


class TrainingMatch:
    """One human, selected number of simulated seats, original reducers."""
    def __init__(self,key,count,difficulty,settings=None,rng=None,*,humans=None):
        humans=list(humans or ["أنت"])
        if key not in KEYS or difficulty not in (*LEVELS,"mixed") or type(count) is not int or not 1<=count or not 2<=len(humans)+count<=capacity(key):
            raise ValueError("invalid_training_config")
        self.key=key;self.count=count;self.difficulty=difficulty;self.settings=settings or {};self.rng=rng or random.Random()
        from prime_games.computer_seats import seat
        self.human_count=len(humans)
        self.players=list(range(1,len(humans)+count+1))
        self.computers={uid:seat(i,difficulty) for i,uid in enumerate(self.players[self.human_count:],1)}
        self.names=humans+[m.name for m in self.computers.values()]
        self.current=1;self.winner=None;self.finished=False;self.moves=0;self.memory={}
        self.members=[SimpleNamespace(id=i,display_name=name,name=name) for i,name in zip(self.players,self.names)]
        if key=="uno_visual":
            from cogs.uno_visual import UNOState
            self.state=UNOState.new_game(self.members,self.rng)
        elif key=="connect4_power":
            from cogs.connect4_power import Connect4State,Connect4Player
            self.state=Connect4State()
            self.power_players=[Connect4Player(m,i) for i,m in enumerate(self.members,1)]
        else:
            game=registry.get(key)
            if key=="xo" and self.settings.get("mode","tactical")!="classic":
                from prime_games.xo_tactical import initial_state
                self.state=initial_state(self.settings.get("mode","tactical"))
            elif key in {"connect4","memory","dice","rps","quiz","word"} and self.settings.get("mode","modern")=="modern":
                from prime_games.classic_v2 import local_state
                self.state=local_state(game,self.players)
            else:self.state=game.initial_state(self.players)
            if self.settings.get("rules"):
                from prime_games.studio_rules import snapshot
                self.state=snapshot(key,self.state,self.settings["rules"])

    def rule(self,key,default=True):
        return self.settings.get("rules",{}).get(key,default)

    def actions(self):
        if self.finished:return []
        k=self.key;s=self.state;uid=str(self.current)
        if k=="uno_visual":
            p=s.current_player
            result=[]
            for i in s.playable_indices(self.current):
                card=p.hand[i]
                for color in (("red","blue","green","yellow") if card.color is None else (None,)):
                    result.append((card.label+(" / "+color if color else ""),{"card":i,"color":color}))
            if not result:result.append(("سحب ورقة",{"draw":True}))
            if self.rule("swap") and self.current not in s.swap_used and len(p.hand)>=2:
                result.append(("تبديل تكتيكي",{"swap":True}))
            if len(p.hand)==1 and not p.uno_called:result.append(("UNO!",{"call":True}))
            return result
        if k=="connect4_power":
            from cogs.connect4_power import landing_row,POWERS,POWER_LABELS as labels
            p=self.power_players[self.current-1]
            cols=[i for i in range(7) if (s.frozen_column!=i or s.freeze_owner==self.current) and landing_row(s.board,i,s.gravity) is not None]
            result=[(f"عمود {i+1}",{"column":i}) for i in cols]
            for power in POWERS:
                if power in p.used_powers or not self.rule(power):continue
                if power=="freeze_column" and (s.frozen_column is not None or len(cols)<2):continue
                valid=cols[:1] if power=="gravity_shift" else cols
                result.extend((f"{labels[power]} / {i+1}",{"column":i,"power":power}) for i in valid)
            return result
        result=[]
        def power(name,action,available=True):
            if available and self.rule(name) and name not in s.get("arena_used",{}).get(uid,[]):
                result.append((POWER_LABELS[name],action))
        if k=="xo":
            available=[i for i,v in enumerate(s["board"]) if v is None and i!=s.get("blocked")]
            result=[(f"خانة {i+1}",{"index":i}) for i in available]
            mark="X" if self.current==1 else "O"
            if s.get("xo_mode") and self.rule("freeze") and mark not in s.get("freeze_used",[]) and s.get("blocked") is None and len(available)>1:
                result.extend((f"تجميد {i+1}",{"kind":"freeze","index":i}) for i in available)
        elif k=="connect4":
            result=[(f"عمود {i+1}",{"column":i}) for i in range(7) if any(s["board"][r*7+i] is None for r in range(6))]
            power("flip",{"arena_power":"flip"},s.get("arena_v2"))
        elif k=="crystal":
            result=[(f"بلورة {i+1} · {s['values'][i]}",{"index":i}) for i,v in enumerate(s["owners"]) if v is None]
        elif k=="memory":
            result=[(f"بطاقة {i+1}",{"index":i}) for i in range(16) if i not in s["matched"] and i!=s.get("pending_index")]
            power("boost",{"arena_power":"boost"},s.get("arena_v2") and s.get("pending_index") is None)
            power("trap",{"trap":True},not s.get("trap_used",{}).get(uid) and s.get("pending_index") is None and sum(i not in s["matched"] and i not in s.get("revealed",[]) for i in range(16))>=2)
        elif k in {"rps","dice"}:
            used=s.get("abilities_used",{}).get(uid,[])
            if k=="rps":
                choices=["rock","paper","scissors"]+(["lizard","spock"] if s.get("arena_v2") else [])
                result=[(name,{"choice":name}) for name in choices]
            else:
                rolled=uid in s["round_rolls"]
                result=[("تثبيت الرمية",{"lock":True})] if rolled else [("ارم النرد",{"roll":"roll"})]
                power("reroll",{"reroll":True},rolled and "reroll" not in used)
            for a in ("double","shield"):
                power(a,{"ability":a},a not in used)
            power("heal",{"arena_power":"heal"},s.get("arena_v2") and s["hp"][uid]<s.get("max_hp",4))
        else:
            if k=="quiz":index=s["question_index"];puzzle=s["questions"][index]
            elif k=="word":index=s["round_index"];puzzle=s["puzzles"][index]
            else:index=s["round"];puzzle=s["puzzles"][index]
            removed=s.get("removed_options",{}).get(str(index),[])
            result=[(str(option),{"answer":i}) for i,option in enumerate(puzzle["options"]) if i not in removed]
            if k=="quiz":power("fifty",{"arena_power":"fifty"},s.get("arena_v2"))
            if k=="word":
                available=str(index) not in s.get("hints",{})
                power("hint",{"hint":True},available)
                power("reveal",{"arena_power":"reveal"},available and s.get("arena_v2"))
        return result

    def step(self,action):
        if self.finished or not any(action==a for _,a in self.actions()):
            raise ValueError("invalid_training_action")
        k=self.key;actor=self.current;s=self.state
        if k=="uno_visual":
            if "card" in action:
                s.play_card(actor,action["card"],chosen_color=action.get("color"))
                if actor in self.computers and not s.finished and len(s.player(actor).hand)==1:s.call_uno(actor)
            elif action.get("draw"):
                from cogs.uno_visual import can_play
                drawn=s.draw_cards(actor)
                if not drawn or not can_play(drawn[0],s.top_card,s.current_color):s._advance()
            elif action.get("swap"):s.swap_card(actor)
            elif action.get("call"):s.call_uno(actor)
            self.current=s.current_player.user_id;self.finished=s.finished;self.winner=s.winner_id
        elif k=="connect4_power":
            from cogs.connect4_power import apply_move
            apply_move(s,actor,action["column"],power=action.get("power"),used_powers=self.power_players[actor-1].used_powers)
            self.current=s.current_player;self.finished=bool(s.winner or s.draw);self.winner=s.winner
        else:
            # Record only successfully turned cards, never inspect unknown faces.
            result=registry.get(k).reduce_action(s,self.players,actor,action)
            if k=="memory":
                if action.get("trap"):self.memory.clear()
                elif "index" in action:self.memory[action["index"]]=s["cards"][action["index"]]
            self.state=result.state;self.current=result.next_player_id
            self.finished=self.current is None or result.winner_id is not None or result.is_draw
            self.winner=result.winner_id
        self.moves+=1
        if self.moves>=400 or not self.finished and not self.actions():
            self.finished=True
        return self

    def ai_action(self):
        if self.current not in self.computers or self.finished:raise ValueError("not_ai_turn")
        computer=self.computers[self.current]
        level=computer.difficulty
        actions=[a for _,a in self.actions()]
        if not actions:raise ValueError("no_actions")
        k=self.key;s=self.state;actor=self.current;uid=str(actor)
        normal=[a for a in actions if not any(x in a for x in ("arena_power","ability","trap","hint","reroll","swap","call","power","kind"))] or actions
        if k=="uno_visual":
            cards=[a for a in actions if "card" in a]
            if not cards:return next((a for a in actions if a.get("draw")),actions[0])
            if level=="easy":return self.rng.choice(cards)
            hand=s.current_player.hand
            def rank(a):
                card=hand[a["card"]]
                return (3 if card.value in {"skip","reverse","draw2","wild4"} else 0)+(sum(c.color==a["color"] for c in hand) if a["color"] else 1)
            return max(cards,key=rank)
        if k in {"quiz","word","math","sequence","color"}:
            # Simulated knowledge at configurable accuracy, not a network LLM.
            p=s["questions"][s["question_index"]] if k=="quiz" else s["puzzles"][s["round_index"] if k=="word" else s["round"]]
            correct={"answer":p["correct"]}
            probability={"easy":.35,"medium":.65,"hard":.88}[level]
            return correct if correct in normal and self.rng.random()<probability else self.rng.choice([a for a in normal if a!=correct] or normal)
        if level=="easy" or computer.style=="random" and self.rng.random()<.35:return self.rng.choice(normal)
        if k in {"xo","connect4","connect4_power"}:
            def sim(a,who):
                try:
                    if k=="connect4_power":
                        from cogs.connect4_power import apply_move
                        p=copy.deepcopy(s);apply_move(p,who,a["column"],power=a.get("power"),used_powers=set(self.power_players[who-1].used_powers));return p.winner
                    return registry.get(k).reduce_action(copy.deepcopy(s),self.players,who,a).winner_id
                except ValueError:return None
            for a in (actions if level=="hard" else normal):
                if sim(a,actor)==actor:return a
            rival=1
            if k!="connect4_power":
                for a in normal:
                    if sim(a,rival)==rival:return a
            center=12 if k=="xo" and len(s["board"])==25 else 4 if k=="xo" else 3
            return min(normal,key=lambda a:abs(a.get("index",a.get("column",center))-center)+self.rng.random())
        if k=="memory":
            pending=s.get("pending_index")
            available=[a["index"] for a in normal if "index" in a]
            if pending is not None and pending in self.memory:
                matches=[i for i in available if self.memory.get(i)==self.memory[pending]]
                if matches:return {"index":self.rng.choice(matches)}
            if pending is None:
                for i in available:
                    if i in self.memory and any(j!=i and self.memory.get(j)==self.memory[i] for j in available):return {"index":i}
            return {"index":self.rng.choice([i for i in available if i not in self.memory] or available)}
        if k=="crystal":
            def points(a):
                i=a["index"];row,col=divmod(i,4)
                return s["values"][i]+sum(s["owners"][r*4+c]==actor for r,c in ((row-1,col),(row+1,col),(row,col-1),(row,col+1)) if 0<=r<4 and 0<=c<4)
            return max(normal,key=points)
        if k=="dice":
            if uid not in s["round_rolls"]:return {"roll":"roll"}
            if s["round_rolls"][uid]<=2 and {"reroll":True} in actions:return {"reroll":True}
            if level=="hard":
                for a in ({"arena_power":"heal"},{"ability":"double"},{"ability":"shield"}):
                    if a in actions:return a
            return {"lock":True}
        if k=="rps" and level=="hard":
            for a in ({"arena_power":"heal"},{"ability":"shield"},{"ability":"double"}):
                if a in actions:return a
        return self.rng.choice(normal)

    def run_ai(self,limit=100):
        for _ in range(limit):
            if self.finished or self.current not in self.computers:return
            self.step(self.ai_action())
        if self.current in self.computers:self.finished=True

    def image(self):
        from PIL import Image,ImageDraw
        from prime_games.studio import profile_call
        from prime_games.eclipse_boards import RENDERERS
        from prime_games.challenge_renderer import render_challenge
        from prime_games.crystal_renderer import render_crystal_clash
        avatars=[]
        for i in self.players:
            if i in self.computers:
                from prime_games.computer_seats import ai_avatar
                avatars.append(ai_avatar(self.computers[i],92));continue
            im=Image.new("RGBA",(92,92),"#243E60")
            from prime_games.visual_kit import text
            text(ImageDraw.Draw(im),(46,46),f"P{i}",24,"#E7F0FF",width=80,bold=True)
            avatars.append(im)
        if self.key=="uno_visual":
            from prime_games.eclipse_multiplayer import render_uno,uno_snapshot
            return profile_call(self.settings,render_uno,uno_snapshot(self.state),dict(zip(self.players,avatars)))
        if self.key=="connect4_power":
            from prime_games.eclipse_phase4 import connect_power
            return profile_call(self.settings,connect_power,self.power_players,self.state,dict(zip(self.players,avatars)))
        session={"id":"AI","game_key":self.key,"players":self.players,"state":self.state,"status":"finished" if self.finished else "active","current_player_id":self.current,"winner_id":self.winner}
        renderer=RENDERERS.get(self.key) or (render_crystal_clash if self.key=="crystal" else render_challenge)
        return profile_call(self.settings,renderer,session,self.names,avatars)
