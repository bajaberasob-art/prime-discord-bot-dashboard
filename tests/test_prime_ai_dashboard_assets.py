"""Shipping checks for the production AI dashboard and its optional React island."""

import re
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import web_server


class PrimeAIDashboardAssetContracts(unittest.TestCase):
    def test_ai_assets_versioned_without_worker_caching(self):
        html = (web_server.DASHBOARD_DIR / "index.html").read_text("utf-8")
        worker = web_server.service_worker_source()
        paths = re.findall(
            r'(?:src|href)="(static/p1-agent\.(?:js|css)\?[^"]+)"', html,
        )
        self.assertEqual(len(paths), 2)
        for path in paths:
            self.assertNotIn(f'"./{path}"', worker)
        self.assertNotIn("ai-magic-island.js", worker)
        self.assertTrue((web_server.DASHBOARD_DIR / "ai-magic-island.js").is_file())

    def test_replaced_dashboard_cannot_load_the_old_controller(self):
        for file in ("app.js", "index.html", "announcement-space.js", "p1-agent.js"):
            source = (web_server.DASHBOARD_DIR / file).read_text("utf-8")
            for token in ("PrimeAIControl", "ai-control.js", "ai-control.css", 'view === "talk"'):
                self.assertNotIn(token, source)
        self.assertNotIn("ai-control.", web_server.service_worker_source())

    def test_mount_releases_drafts_and_navigation_guards(self):
        source = (web_server.DASHBOARD_DIR / "p1-agent.js").read_text()
        for token in ("guardNavigation(null)", "removeEventListener", "state.disposed=true", "root.remove()"):
            self.assertIn(token, source)


class PrimeAIDashboardStaticAssets(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Only static routes are exercised. No bot, database, OAuth or provider
        # is started or called by this app.
        app = web.Application()
        app.add_routes(web_server.routes)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_real_magic_ui_bundle_is_served(self):
        response = await self.client.get("/static/ai-magic-island.js")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, "application/javascript")
        source = await response.text()
        self.assertGreater(len(source), 20000)
        self.assertIn("PrimeAIMagic", source)

    async def test_static_allowlist_still_rejects_other_files(self):
        response = await self.client.get("/static/nonexistent-private-file.py")
        self.assertEqual(response.status, 404)

    async def test_new_assets_and_removed_local_engine_routes(self):
        for suffix in ("js", "css"):
            self.assertEqual((await self.client.get("/static/p1-agent." + suffix)).status, 200)
            self.assertEqual((await self.client.get("/static/ai-control." + suffix)).status, 404)
        for endpoint in ("sandbox", "test", "p1-neural-status", "p1-lab", "p1-feedback-dismiss", "p1-card-preview"):
            for method in ("GET", "POST"):
                response = await self.client.request(method, "/api/guild/123/ai/" + endpoint)
                self.assertEqual(response.status, 404)
