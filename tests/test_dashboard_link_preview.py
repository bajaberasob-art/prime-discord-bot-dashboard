"""Check public AIGES link metadata and assets without a Discord connection."""
import ast
import io
import os
import re
import unittest
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MODULE = ast.parse((ROOT / "web_server.py").read_text(encoding="utf-8"))
NAMES = {
    "_public_share_base", "_share_document", "_login_document", "index",
    "static_asset", "favicon_ico",
}
HELPERS = ast.Module(
    body=[node for node in MODULE.body
          if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in NAMES],
    type_ignores=[],
)
ROUTES = web.RouteTableDef()
ENV = {
    "web": web, "routes": ROUTES, "DASHBOARD_DIR": ROOT / "dashboard",
    "DASHBOARD_BASE_PATH": "/", "R_URI": "", "os": os, "re": re,
    "escape": escape, "urlsplit": urlsplit, "lru_cache": lru_cache,
    "current_session": lambda req: None, "sync_session_guilds": AsyncMock(),
}
exec(compile(HELPERS, str(ROOT / "web_server.py"), "exec"), ENV)


class Metadata(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.meta = {}
        self.links = {}
        self.title = ""
        self.in_title = False
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and ("name" in attrs or "property" in attrs):
            key = attrs.get("name") or attrs["property"]
            if key in self.meta:
                raise AssertionError(f"duplicate metadata: {key}")
            self.meta[key] = attrs.get("content")
        elif tag == "link" and "rel" in attrs:
            self.links[attrs["rel"]] = attrs
        elif tag == "title":
            self.in_title = True

    def handle_data(self, data):
        if self.in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False


class LinkPreviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ENV["_login_document"].cache_clear()

    def tearDown(self):
        ENV["_login_document"].cache_clear()

    def test_configured_origins_and_base_path(self):
        cases = [
            ({"RENDER_EXTERNAL_URL": "https://aiges.onrender.com"}, "", "/", "https://aiges.onrender.com/"),
            ({"RENDER_EXTERNAL_HOSTNAME": "aiges.onrender.com"}, "", "/", "https://aiges.onrender.com/"),
            ({"DASHBOARD_PUBLIC_URL": "https://aiges.example", "RENDER_EXTERNAL_URL": "https://other.example"},
             "", "/api/dashboard/", "https://aiges.example/api/dashboard/"),
            ({}, "https://host.example/api/auth/callback?x=1", "/", "https://host.example/"),
            ({"DASHBOARD_PUBLIC_URL": 'https://invalid.example"><script>', "RENDER_EXTERNAL_URL": "javascript:alert(1)"},
             "https://safe.example/callback", "/", "https://safe.example/"),
            ({"DASHBOARD_PUBLIC_URL": "https://user:pass@invalid.example"}, "", "/", ""),
        ]
        for settings, redirect, prefix, expected in cases:
            with self.subTest(settings=settings), patch.dict(os.environ, settings, clear=True), patch.dict(
                ENV, {"R_URI": redirect, "DASHBOARD_BASE_PATH": prefix}
            ):
                self.assertEqual(ENV["_public_share_base"](), expected)

    def assert_metadata(self, document, origin):
        meta = Metadata(document)
        title = "AIGES — إيجوس | بوت ديسكورد بلوحة تحكم متكاملة"
        self.assertEqual(meta.title, title)
        self.assertEqual(meta.meta["og:title"], title)
        self.assertEqual(meta.meta["twitter:title"], title)
        self.assertEqual(meta.meta["og:site_name"], "AIGES — إيجوس")
        self.assertEqual(meta.meta["og:type"], "website")
        self.assertEqual(meta.meta["description"], meta.meta["og:description"])
        self.assertEqual(meta.meta["description"], meta.meta["twitter:description"])
        self.assertEqual(meta.meta["og:url"], origin)
        self.assertEqual(meta.links["canonical"]["href"], origin)
        self.assertEqual(meta.meta["og:image"], origin + "static/aiges-share-v1.png")
        self.assertEqual(meta.meta["twitter:image"], meta.meta["og:image"])
        self.assertEqual(meta.meta["twitter:card"], "summary_large_image")
        self.assertEqual(meta.meta["og:image:type"], "image/png")
        self.assertEqual(meta.meta["og:image:width"], "1200")
        self.assertEqual(meta.meta["og:image:height"], "630")
        self.assertEqual(meta.links["icon"]["href"], "static/aiges-favicon-v1.png")
        self.assertEqual(meta.links["icon"]["sizes"], "48x48")
        self.assertEqual(meta.links["icon"]["type"], "image/png")

    async def test_public_crawlers_and_signed_in_dashboard(self):
        app = web.Application()
        app.add_routes(ROUTES)
        with patch.dict(os.environ, {"RENDER_EXTERNAL_URL": "https://aiges.example", "GOOGLE_SITE_VERIFICATION": "test-token"}, clear=True):
            async with TestClient(TestServer(app)) as client:
                for path in ("/", "/dashboard?lang=ar"):
                    response = await client.get(path, headers={
                        "User-Agent": "Discordbot/2.0",
                        "Host": "host-override.invalid",
                        "X-Forwarded-Host": "forwarded-override.invalid",
                    })
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.content_type, "text/html")
                    document = await response.text()
                    self.assert_metadata(document, "https://aiges.example/")
                    self.assertNotIn("override.invalid", document)
                    self.assertIn('name="google-site-verification" content="test-token"', document)
                    self.assertIn('href="./login"', document)
                with patch.dict(ENV, {"current_session": lambda req: {"id": "1"}, "sync_session_guilds": AsyncMock()}):
                    response = await client.get("/")
                    document = await response.text()
                    self.assert_metadata(document, "https://aiges.example/")
                    self.assertIn('id="app"', document)

    async def test_images_are_public_get_and_head(self):
        app = web.Application()
        app.add_routes(ROUTES)
        async with TestClient(TestServer(app)) as client:
            for path, media, sizes in (
                ("/static/aiges-share-v1.png", "image/png", {(1200, 630)}),
                ("/static/aiges-favicon-v1.png", "image/png", {(48, 48)}),
                ("/favicon.ico", "image/x-icon", {(16, 16), (32, 32), (48, 48), (64, 64)}),
            ):
                with self.subTest(path=path):
                    response = await client.get(path)
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.content_type, media)
                    data = await response.read()
                    with Image.open(io.BytesIO(data)) as img:
                        actual = img.ico.sizes() if img.format == "ICO" else {img.size}
                        self.assertEqual(actual, sizes)
                        self.assertLess(len(data), 300_000)
                    response = await client.head(path)
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.content_type, media)
                    self.assertEqual(await response.read(), b"")
            self.assertEqual((await client.get("/static/not-a-public-file.png")).status, 404)


if __name__ == "__main__":
    unittest.main()
