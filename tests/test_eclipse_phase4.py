import unittest
from types import SimpleNamespace
from PIL import ImageChops
from cogs.mafia import MafiaPlayer, render_mafia_board
from cogs.roulette_royale import RoyalePlayer, render_roulette_board, render_royale_victory
from cogs.bank_heist import HeistPlayer, render_heist_board
from cogs.blind_vaults import VaultPlayer, render_vault_board
from cogs.connect4_power import Connect4Player, Connect4State, render_connect4_board

def member(i):
    return SimpleNamespace(id=i,name=f"P{i}",display_name=f"لاعب {i}")

def different(a,b):
    return ImageChops.difference(a.convert("RGB"),b.convert("RGB")).getbbox() is not None

class EclipsePhaseFourTests(unittest.TestCase):
    def test_mafia_max_players_and_role_privacy(self):
        ps=[MafiaPlayer(member(i)) for i in range(1,16)]
        a=render_mafia_board(ps,phase="night")
        ps[0].role="godfather"
        self.assertFalse(different(a,render_mafia_board(ps,phase="night")))
        self.assertEqual(a.size,(1200,800))
        b=render_mafia_board(ps,phase="reveal")
        ps[0].role="detective"
        self.assertTrue(different(b,render_mafia_board(ps,phase="reveal")))

    def test_roulette_spin_and_champion(self):
        ps={i:RoyalePlayer(member(i)) for i in range(1,11)}
        a=render_roulette_board(ps,alive_ids=list(ps),round_number=2)
        b=render_roulette_board(ps,alive_ids=list(ps),round_number=2,spin_angle=17)
        self.assertTrue(different(a,b))
        self.assertEqual(render_royale_victory(ps,1,2).size,(1240,760))

    def test_heist_private_roles_and_decisions(self):
        ps=[HeistPlayer(member(i)) for i in range(1,9)]
        args=dict(stage=1,loot=1000,heat=35)
        a=render_heist_board(ps,**args)
        ps[0].role="support";ps[0].decision="withdraw"
        self.assertFalse(different(a,render_heist_board(ps,**args)))
        self.assertEqual(a.size,(1200,820))

    def test_vault_reveal_and_timer(self):
        ps=[VaultPlayer(member(i)) for i in range(1,9)]
        args=dict(round_number=1,current_bid=100,leader_id=1,seconds_left=4)
        a=render_vault_board(ps,**args)
        b=render_vault_board(ps,**args,result={"vault":2,"content":"legendary"})
        self.assertTrue(different(a,b))
        self.assertEqual(a.size,(1200,790))

    def test_power_board_gravity_and_used_ability(self):
        ps=[Connect4Player(member(1),1),Connect4Player(member(2),2)]
        s=Connect4State()
        a=render_connect4_board(ps,s)
        s.gravity="up";ps[0].used_powers.add("gravity_shift")
        s.frozen_column=2
        self.assertTrue(different(a,render_connect4_board(ps,s)))
        self.assertEqual(a.size,(1200,850))
