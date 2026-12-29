"""Exercise the real Service Worker in a minimal browser API mock."""
import ast
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "web_server.py"

@unittest.skipUnless(shutil.which("node"), "Node is required for worker tests")
class DashboardServiceWorkerTests(unittest.TestCase):
    def test_network_only_worker(self):
        module = ast.parse(SOURCE.read_text(encoding="utf-8"))
        worker = next(node for node in module.body
                      if isinstance(node, ast.FunctionDef)
                      and node.name == "service_worker_source")
        code = ast.literal_eval(worker.body[0].value)
        harness = """
const assert = require("node:assert/strict");
const listeners = {};
const deleted = [];
let claimed = false, skipped = false, fail = false;
const calls = [];
global.self = {
  registration: {scope: "https://prime.test/"},
  addEventListener: (name, handler) => listeners[name] = handler,
  skipWaiting: async () => { skipped = true; },
  clients: {claim: async () => { claimed = true; }}
};
global.caches = {
  keys: async () => ["aiges-dashboard-shell-v101", "aiges-dashboard-shell-v99", "unrelated"],
  delete: async key => { deleted.push(key); }
};
global.fetch = async (req, opts) => {
  calls.push([req.url, opts]);
  if (fail) throw new Error("offline");
  return new Response("fresh page");
};
""" + code + """
async function run() {
  let promise;
  listeners.install({waitUntil: p => promise = p});
  await promise;
  assert.ok(skipped);
  listeners.activate({waitUntil: p => promise = p});
  await promise;
  assert.deepEqual(deleted.sort(), ["aiges-dashboard-shell-v101","aiges-dashboard-shell-v99"]);
  assert.ok(claimed);
  const request = (path, mode = "navigate", method = "GET") => {
    let handled;
    listeners.fetch({
      request: {url: new URL(path, "https://prime.test").href, mode, method},
      respondWith: p => handled = p
    });
    return handled;
  };
  for (const path of ["/login", "/callback", "/callback/", "/api/auth/callback", "/logout",
      "/api/me", "/privacy", "/static/app.js", "https://discord.com/"]) {
    assert.equal(request(path), undefined, path);
  }
  assert.equal(request("/", "navigate", "POST"), undefined);
  assert.equal(request("/static/app.js", "cors"), undefined);
  assert.equal(calls.length, 0);
  assert.equal(await (await request("/")).text(), "fresh page");
  assert.equal(await (await request("/dashboard")).text(), "fresh page");
  assert.ok(calls.every(([, opts]) => opts.cache === "no-store"));
  fail = true;
  const offline = await request("/");
  assert.equal(offline.status, 503);
  assert.equal(offline.headers.get("cache-control"), "no-store");
  assert.match(offline.headers.get("content-type"), /text\\/plain/);
  assert.ok(!(await offline.text()).includes("fresh page"));
}
run().catch(e => { console.error(e); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", harness], capture_output=True,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
