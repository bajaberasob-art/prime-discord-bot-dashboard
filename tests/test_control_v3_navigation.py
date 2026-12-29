"""Navigation coverage for PRIME CONTROL 3.0. Browser testing is separate."""
import re
import unittest
from pathlib import Path

import web_server

ROOT = Path(__file__).resolve().parents[1]


class ControlV3NavigationTests(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "dashboard/app.js").read_text("utf-8")
        self.css = (ROOT / "dashboard/control-v3.css").read_text("utf-8")

    def test_every_existing_view_occurs_once_in_task_groups(self):
        labels = self.app.split("const viewLabels = {", 1)[1].split("\n  };", 1)[0]
        expected = set(re.findall(r"^    (\w+): \{", labels, re.M))
        groups = self.app.split("const workspaceGroups = [", 1)[1].split("\n  ];", 1)[0]
        grouped = [view for row in re.findall(r"views: \[([^\]]*)\]", groups)
                   for view in re.findall(r'"(\w+)"', row)]
        self.assertEqual(len(grouped), len(set(grouped)))
        self.assertEqual(set(grouped), expected)
        self.assertEqual(len(re.findall(r"\{ id:", groups)), 8)

    def test_desktop_and_mobile_share_grouped_navigation(self):
        self.assertIn("...groupedNavigation()", self.app)
        self.assertIn("...groupedNavigation(primary)", self.app)
        self.assertIn("profileStoreAdminLink() : null", self.app)
        self.assertIn('data-pc3-favorite', self.app)

    def test_command_tabs_hide_inactive_panels_without_changing_handlers(self):
        for key in ("commands", "policy", "responders", "audit"):
            self.assertIn('panel("' + key + '"', self.app)
        self.assertIn('panel.hidden = panel.dataset.commandPanel !== key;', self.app)
        self.assertIn('.pc3-command-panel[hidden]', self.css)
        self.assertIn("commandRegistrationPanel()", self.app)

    def test_stylesheet_is_versioned_without_worker_caching(self):
        html = (ROOT / "dashboard/index.html").read_text("utf-8")
        asset = re.search(r'href="(static/control-v3\.css\?v=[^"]+)"', html)
        self.assertIsNotNone(asset)
        self.assertNotIn('"./' + asset.group(1) + '"', web_server.service_worker_source())
        self.assertIn("@media (max-width: 720px)", self.css)
        self.assertIn("prefers-reduced-motion: reduce", self.css)
        self.assertIn(".pc3-shell", self.css)
