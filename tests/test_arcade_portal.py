import io
import unittest

import discord
from PIL import Image

from prime_games.portal import (
    ArcadePortalView,
    build_portal_embed,
    games_for_category,
    render_arcade_banner,
)
from prime_games.registry import registry


class PrimeArcadePortalTests(unittest.TestCase):
    def test_categories_cover_the_existing_registry_without_duplicates(self):
        all_keys = {game.key for game in games_for_category("all")}
        strategy_keys = {game.key for game in games_for_category("strategy")}
        mind_keys = {game.key for game in games_for_category("mind")}

        self.assertEqual(all_keys, {game.key for game in registry.all()})
        self.assertEqual(strategy_keys | mind_keys, all_keys)
        self.assertFalse(strategy_keys & mind_keys)

    def test_portal_embed_reflects_selected_game_and_existing_reward(self):
        game = registry.get("memory")
        embed = build_portal_embed("mind", "memory")

        self.assertEqual(embed.title, "PRIME ARCADE")
        self.assertIn(game.name, embed.fields[0].name)
        self.assertIn(str(game.reward_coins), embed.fields[2].value)
        self.assertEqual(embed.image.url, "attachment://prime-arcade-portal.png")

    def test_portal_view_exposes_category_game_opponent_and_start_controls(self):
        async def start_game(interaction, opponent, game_key):
            return None

        view = ArcadePortalView(start_game)
        self.assertEqual(view.timeout, 300)
        self.assertEqual(len(view.children), 4)
        self.assertEqual(
            {option.value for option in view.category_select.options},
            {"all", "strategy", "mind"},
        )
        self.assertEqual(
            {option.value for option in view.game_select.options},
            {game.key for game in registry.all()},
        )
        self.assertIsInstance(view.opponent_select, discord.ui.UserSelect)
        self.assertEqual(view.opponent_select.min_values, 1)
        self.assertEqual(view.opponent_select.max_values, 1)
        self.assertEqual(view.children[-1].custom_id, "prime:arcade:start")

    def test_portal_banner_is_a_valid_wide_png(self):
        banner = render_arcade_banner()
        try:
            self.assertEqual(banner.filename, "prime-arcade-portal.png")
            image = Image.open(banner.fp)
            self.assertEqual(image.format, "PNG")
            self.assertIn(image.size, ((1200, 520), (1280, 720)))
            image.verify()
        finally:
            banner.close()


if __name__ == "__main__":
    unittest.main()
