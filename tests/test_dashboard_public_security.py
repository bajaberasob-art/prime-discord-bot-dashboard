import ast
import os
import re
import unittest
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# Load the real pure helpers without opening Discord or requiring a bot token.
ROOT = Path(__file__).resolve().parents[1]
MODULE = ast.parse((ROOT / "web_server.py").read_text(encoding="utf-8"))
NAMES = {"running_on_render", "local_login_enabled", "_login_document"}
HELPERS = ast.Module(
    body=[node for node in MODULE.body if isinstance(node, ast.FunctionDef) and node.name in NAMES],
    type_ignores=[],
)
ENV = {"os": os, "re": re, "lru_cache": lru_cache, "DASHBOARD_DIR": ROOT / "dashboard"}
exec(compile(HELPERS, str(ROOT / "web_server.py"), "exec"), ENV)


class DashboardPublicSecurityTests(unittest.TestCase):
    def tearDown(self):
        ENV["_login_document"].cache_clear()

    def test_render_never_allows_local_login_even_with_spoofed_host(self):
        req = SimpleNamespace(host="localhost", headers={"X-Forwarded-Host": "localhost"})
        for render in ({"RENDER": "true"}, {"RENDER_EXTERNAL_HOSTNAME": "example.onrender.com"}):
            with self.subTest(render=render), patch.dict(os.environ, {"DASHBOARD_LOCAL_LOGIN": "1", **render}, clear=True):
                self.assertFalse(ENV["local_login_enabled"](req))
                self.assertFalse(ENV["local_login_enabled"]())

    def test_development_login_still_requires_explicit_flag(self):
        req = SimpleNamespace(host="localhost", headers={})
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(ENV["local_login_enabled"](req))
        with patch.dict(os.environ, {"DASHBOARD_LOCAL_LOGIN": "1"}, clear=True):
            self.assertTrue(ENV["local_login_enabled"](req))
            self.assertFalse(ENV["local_login_enabled"](SimpleNamespace(host="example.org", headers={})))

    def test_search_console_verification_is_optional_and_validated(self):
        for token in ("", '"><script>alert(1)</script>', "valid_test-token123"):
            with self.subTest(token=token), patch.dict(os.environ, {"GOOGLE_SITE_VERIFICATION": token}, clear=True):
                ENV["_login_document"].cache_clear()
                page = ENV["_login_document"]()
                if token.startswith("valid"):
                    self.assertIn(f'<meta name="google-site-verification" content="{token}">', page)
                else:
                    self.assertNotIn('name="google-site-verification"', page)
                self.assertNotIn("<script>alert(1)</script>", page)

    def test_login_page_has_no_credential_inputs(self):
        page = (ROOT / "dashboard" / "login.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"<\s*(form|input)\b")
        self.assertIn('href="./login"', page)
        self.assertIn("discord.com", page)


if __name__ == "__main__":
    unittest.main()
