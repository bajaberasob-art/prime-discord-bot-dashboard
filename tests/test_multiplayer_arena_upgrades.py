import random
import unittest
from types import SimpleNamespace

from cogs.uno_visual import UNOState, UNOCard
from cogs.connect4_power import Connect4State, apply_move
from cogs.bank_heist import HeistPlayer, HeistState, resolve_heist_stage
from cogs.mafia import MafiaDayView
from cogs.roulette_royale import RouletteRoyaleGame, RoyalePlayer
from cogs.blind_vaults import BlindVaultsGame


def member(uid):
    return SimpleNamespace(id=uid, name=f"P{uid}", display_name=f"P{uid}")


class MultiplayerArenaRules(unittest.TestCase):
    def test_uno_swap_once_preserves_deck_and_hand(self):
        state = UNOState.new_game([member(i) for i in (1,2,3)],random.Random(3))
        player = state.current_player
        total = len(state.draw_pile)+len(state.discard_pile)+sum(len(p.hand) for p in state.players)
        rev = state.revision
        state.swap_card(player.user_id)
        self.assertEqual(len(player.hand),7)
        self.assertEqual(total,len(state.draw_pile)+len(state.discard_pile)+sum(len(p.hand) for p in state.players))
        self.assertGreater(state.revision,rev)
        with self.assertRaisesRegex(ValueError,"swap_unavailable"):
            state.swap_card(player.user_id)

    def test_uno_wild_four_penalizes_and_skips(self):
        state = UNOState.new_game([member(i) for i in (1,2,3)],random.Random(3))
        player = state.current_player
        player.hand = [UNOCard(None,"wild4"), UNOCard("red","1")]
        victim = state.players[1]
        before = len(victim.hand)
        state.play_card(player.user_id,0,chosen_color="blue")
        self.assertEqual(len(victim.hand),before+4)
        self.assertEqual(state.current_index,2)

    def test_power_connect4_gravity(self):
        state=Connect4State()
        apply_move(state,1,0)
        used=set()
        apply_move(state,2,1,power="gravity_shift",used_powers=used)
        self.assertEqual(state.gravity,"up")
        self.assertEqual(state.board[0][0],1)
        self.assertIn("gravity_shift",used)
        apply_move(state,1,0)
        self.assertEqual(state.board[1][0],1)
        with self.assertRaisesRegex(ValueError,"power_already_used"):
            apply_move(state,2,1,power="gravity_shift",used_powers=used)

    def test_heist_support_reduces_alert(self):
        a=HeistState([HeistPlayer(member(i)) for i in (1,2,3)])
        b=HeistState([HeistPlayer(member(i)) for i in (1,2,3)])
        b.players[0].role="support"
        resolve_heist_stage(a,{1:"cooperate",2:"cooperate",3:"cooperate"},stage_success=True)
        resolve_heist_stage(b,{1:"support",2:"cooperate",3:"cooperate"},stage_success=True)
        self.assertLess(b.heat,a.heat)

    def test_mafia_tie_or_abstention_blocks_nomination(self):
        players={i:SimpleNamespace(alive=True) for i in (1,2,3)}
        view=SimpleNamespace(game=SimpleNamespace(by_id=players),votes={1:2,2:1,3:0})
        self.assertIsNone(MafiaDayView.top_candidate(view))
        view.votes={1:2,2:2,3:0}
        self.assertEqual(MafiaDayView.top_candidate(view),2)

    def test_fate_link_removes_survivor_and_expires(self):
        players={i:RoyalePlayer(member(i)) for i in (1,2,3)}
        players[1].alive=False
        game=SimpleNamespace(players=players,alive_ids=[2,3],_fate_pair=(1,2),_fate_round=1,round_number=2,_last_eliminated=[])
        RoyaleRoulette=RouletteRoyaleGame
        RoyaleRoulette._apply_fate_link(game)
        self.assertEqual(game.alive_ids,[3])
        self.assertIsNone(game._fate_pair)


class VaultArenaTests(unittest.IsolatedAsyncioTestCase):
    async def test_vault_selection_is_leader_and_round_scoped(self):
        game=BlindVaultsGame(SimpleNamespace(),[member(i) for i in (1,2,3)],random.Random(3))
        await game.place_bid(1,100)
        await game.choose_vault(1,2,expected_round=1)
        self.assertEqual(game.round.chosen_vault,2)
        with self.assertRaises(ValueError):
            await game.choose_vault(2,1)
        await game.place_bid(2,100)
        self.assertIsNone(game.round.chosen_vault)
        with self.assertRaises(ValueError):
            await game.choose_vault(2,1,expected_round=0)
        game.view.stop()
