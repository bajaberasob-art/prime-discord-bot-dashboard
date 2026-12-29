import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from PIL import Image

import cogs.profile as cog
from profile_card_generator import generate_profile_card
from profile_store_public import _apply_preview_item


class PrimeProfile(unittest.IsolatedAsyncioTestCase):
    async def test_default_card_and_cosmetics(self):
        cfg = {"template": {"builtin_prime": True}}
        member = SimpleNamespace(display_avatar=None)
        data = dict(display_name="عبدالله PRIME " * 6, username="prime", xp=0)
        plain = await generate_profile_card(member, data, cfg)
        with Image.open(plain) as image:
            self.assertEqual(image.size, (1200, 620))
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getpixel((800, 390))[:3], (40, 51, 77))
        cfg.update(xp_color="#ee7722")
        full = await generate_profile_card(member, dict(data, xp=900, required_xp=900), cfg)
        self.assertEqual(Image.open(full).getpixel((800, 390))[:3], (238, 119, 34))
        preview = _apply_preview_item(cfg, {"item_type": "card_template", "item_id": 17})
        self.assertNotIn("builtin_prime", preview["template"])
        self.assertTrue(cfg["template"]["builtin_prime"])

    async def test_private_renewal_and_actual_expiration(self):
        interaction = SimpleNamespace(user=SimpleNamespace(id=8), guild=SimpleNamespace(id=9),
                                      response=AsyncMock(), edit_original_response=AsyncMock())
        with patch.object(cog.profile_store_db, "create_profile_store_session", new_callable=AsyncMock) as issue, \
                patch.object(cog, "send_interaction_message", new_callable=AsyncMock) as send, \
                patch.object(cog, "PROFILE_STORE_URL", "https://example.org/profile-store?token=old"):
            issue.return_value = ("new", "2030-01-01T00:00:00Z")
            await cog._issue_link(interaction, 8, 9)
            interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
            response = interaction.edit_original_response.await_args.kwargs
            self.assertIn("<t:1893456000:R>", response["content"])
            view = response["view"]
            self.assertIn("https://example.org/profile-store?token=new", [b.url for b in view.children])
            await view.renew.callback(interaction)
            issue.assert_awaited_with(9, 8, replace_hash=cog.profile_store_db.hash_session_token("new"))
            interaction.user.id = 7
            await view.renew.callback(interaction)
            interaction.user.id, interaction.guild.id = 8, 10
            await view.renew.callback(interaction)
            self.assertEqual(issue.await_count, 2)
            self.assertEqual(send.await_count, 2)
            self.assertTrue(send.await_args.kwargs["ephemeral"])

    def test_no_token_over_public_http(self):
        with patch.object(cog, "PROFILE_STORE_URL", "http://example.org/profile-store"):
            with self.assertRaises(ValueError):
                cog._session_url("test")
