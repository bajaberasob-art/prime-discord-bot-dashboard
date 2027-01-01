"""Public landing routes: test real handlers with no Discord or database connection."""
import ast
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[1]
MODULE = ast.parse((ROOT / "web_server.py").read_text(encoding="utf-8"))
NAMES = {"public_bot_invite", "bot_invite_url", "static_asset"}
ROUTES = web.RouteTableDef()
ENV = {
    "web": web, "routes": ROUTES, "DASHBOARD_DIR": ROOT / "dashboard",
    "C_ID": "123456789012345678", "BOT_INVITE_PERMISSIONS": "8",
    "DISCORD_AUTHORIZE": "https://discord.com/oauth2/authorize", "urlencode": urlencode,
}
exec(compile(ast.Module(
    body=[node for node in MODULE.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in NAMES],
    type_ignores=[],
),str(ROOT / "web_server.py"),"exec"),ENV)


class PublicLandingTests(unittest.IsolatedAsyncioTestCase):
    async def test_invite_uses_the_existing_bot_install_config(self):
        app = web.Application()
        app.add_routes(ROUTES)
        async with TestClient(TestServer(app)) as client:
            response = await client.get("/invite?client_id=attacker&redirect_uri=https://attacker.example", allow_redirects=False)
            self.assertEqual(response.status, 302)
            parsed = urlsplit(response.headers["Location"])
            self.assertEqual((parsed.scheme, parsed.netloc, parsed.path),("https","discord.com","/oauth2/authorize"))
            self.assertEqual(parse_qs(parsed.query),{
                "client_id": ["123456789012345678"], "scope": ["bot applications.commands"], "permissions": ["8"]
            })
            self.assertEqual(response.cookies, {})
            original = ENV["C_ID"]
            try:
                ENV["C_ID"] = ""
                self.assertEqual((await client.get("/invite",allow_redirects=False)).status,503)
            finally:
                ENV["C_ID"] = original

    async def test_landing_styles_and_script_are_public(self):
        app = web.Application()
        app.add_routes(ROUTES)
        async with TestClient(TestServer(app)) as client:
            for name, content_type in (("landing.css?v=3","text/css"),("login.js?v=3","application/javascript"),("experience.css?v=1","text/css"),("experience.js?v=1","application/javascript")):
                with self.subTest(name=name):
                    response = await client.get("/static/"+name)
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.content_type,content_type)
                    self.assertGreater(len(await response.read()),1000)
            names = ["aiges-a1-hero-v1.webp", "aiges-a1-hero-v2.webp", "aiges-portal-v1.webp"] + [
                f"aiges-scene-{key}-v1.webp" for key in
                ("welcome", "security", "tickets", "levels", "economy", "voice", "applications", "announcements")
            ]
            for name in names:
                response = await client.get("/static/" + name)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.content_type, "image/webp")
                data = await response.read()
                self.assertEqual(data[:4], b"RIFF")
                self.assertEqual(data[8:12], b"WEBP")
                self.assertGreater(len(data), 1000)
            emblem = await client.get("/static/aiges-emblem-v1.png")
            self.assertEqual(emblem.status, 200)
            self.assertEqual(emblem.content_type, "image/png")
            self.assertTrue((await emblem.read()).startswith(b"\x89PNG"))
            self.assertEqual((await client.get("/static/aiges-portal-private.webp")).status,404)
            self.assertEqual((await client.get("/static/aiges-scene-private-v1.webp")).status,404)
            self.assertEqual((await client.get("/static/private.js")).status,404)

    def test_landing_keeps_public_and_authenticated_routes_distinct(self):
        page = (ROOT / "dashboard" / "login.html").read_text(encoding="utf-8")
        self.assertIn('href="./login"',page)
        self.assertIn('href="./invite"',page)
        self.assertIn('href="./privacy"',page)
        self.assertNotRegex(page,r"<\s*(form|input)\b")
        self.assertIn('id="aiges-intro"',page)
        self.assertIn('id="mission-stage"',page)
        self.assertIn('id="demo"',page)
        self.assertIn('id="status"',page)
        self.assertIn('id="language"',page)
        self.assertIn("discord.com",page)
        self.assertIn('data-en="Add AIGES to Discord"',page)
        self.assertIn("بيانات محاكاة",page)


if __name__ == "__main__":
    unittest.main()
