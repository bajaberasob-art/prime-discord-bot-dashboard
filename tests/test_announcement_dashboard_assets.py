"""Checks the existing dashboard ships and cleans up the new destination."""
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import web_server


ROOT = Path(__file__).resolve().parents[1]


class AnnouncementAssets(unittest.IsolatedAsyncioTestCase):
    async def test_new_styles_and_script_are_allowed(self):
        for name, content_type in (
            ("announcement-space.css", "text/css"),
            ("announcement-space.js", "application/javascript"),
            ("interactive-info-panel.css", "text/css"),
            ("interactive-info-panel.js", "application/javascript"),
            ("welcome-editor.css", "text/css"),
            ("welcome-editor.js", "application/javascript"),
        ):
            result = await web_server.static_asset(SimpleNamespace(match_info={"name": name}))
            self.assertEqual(result.status, 200)
            self.assertEqual(result.content_type, content_type)

    def test_html_assets_are_versioned_and_not_worker_cached(self):
        html = (ROOT / "dashboard/index.html").read_text()
        worker = web_server.service_worker_source()
        for name in ("announcement-space.css", "announcement-space.js", "interactive-info-panel.css", "interactive-info-panel.js", "welcome-editor.css", "welcome-editor.js", "app.js"):
            asset = re.search(rf'static/{re.escape(name)}\?v=[^"]+', html)
            self.assertIsNotNone(asset)
            self.assertNotIn("./" + asset.group(), worker)

    async def test_dashboard_channels_uses_gateway_cache_without_rest_fetch(self):
        async def unexpected_fetch():
            raise AssertionError("cached channels must not trigger Discord REST calls")

        channel = SimpleNamespace(
            id=123,
            name="general",
            type="text",
            position=0,
            category=None,
        )
        guild = SimpleNamespace(id=987654321, channels=[channel], fetch_channels=unexpected_fetch)
        with patch.object(web_server, "MESSAGE_CHANNEL_TYPES", (SimpleNamespace,)):
            channels = await web_server.dashboard_channels(guild)
        self.assertEqual([item["id"] for item in channels], ["123"])

    def test_navigation_teardown_and_legible_action_colors(self):
        source = (ROOT / "dashboard/app.js").read_text()
        self.assertRegex(source, r'views:\s*\[[^\]]*"announcements"[^\]]*\]')
        self.assertIn("...groupedNavigation(primary)", source)
        self.assertIn("window.PrimeAnnouncements.mount(host", source)
        self.assertIn("state.announcementCleanup();", source)
        self.assertIn("window.PrimeInteractiveInfoPanel?.mount", source)
        self.assertIn("تعذّر تحميل منشئ لوحة الأزرار", source)
        styles = (ROOT / "dashboard/announcement-space.css").read_text()
        button = re.search(r"\.announcement-space \.as-btn \{([^}]+)\}", styles).group(1)
        self.assertIn("color: var(--as-text)", button)
        self.assertIn("background: var(--as-raised)", button)
