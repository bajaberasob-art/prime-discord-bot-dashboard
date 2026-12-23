# PRIME P1 Agent V2 dashboard

## Entry point

The signed-in AI section mounts `dashboard/p1-agent.js` and
`dashboard/p1-agent.css`. The host in `dashboard/app.js` supplies the guild,
authenticated requests, navigation guard and notifications. The overview and
page selector share a map of 16 pages. Only the current page is mounted.
The former AI controller, Talk page and local lab are retired.

## Activation and rollback

1. Check provider availability in the engine page. The status reports the
   host configuration. Use the playground to verify an actual response.
2. Select a text channel in **القنوات**, explicitly enable P1 and allow
   natural requests. Check the channel and role lists in **الصلاحيات**.
3. Turn on the guild-wide switch in **إعداد التشغيل** when ready. Existing
   installations with the old single-channel flag alone stay inactive.
4. Only staff can make hands-free requests in the selected channel. In
   other allowed channels members must invoke P1. The slash aliases use
   the same V2 dispatcher and ephemeral replies. Explicit opt-in content
   moderation is a separate policy under **الحماية**.
5. Use the emergency pause to cancel pending P1 operations. Disabling
   routing stops P1 reception. Neither option redirects traffic to the
   legacy engine. Review outstanding jobs and reminders before rollout.

The old runtime source remains in Git for rollback until live acceptance.
Reverting the cutover requires reviewing pending work and backing up the
current database before changing the deployed revision. Old local digests
and personal reminders are suspended. Their records are preserved and
are never replayed as V2 jobs. Keep the shared validators, persistence,
permissions and provider clients available to other PRIME modules.

## Backend contracts

- GET /ai/control projects the actual tool registry, saved configuration,
  deployment availability, model labels, media limits and defaults. The engine
  allows guilds to narrow the deployment's routes in Groq, OpenRouter, Gemini
  order. A guild cannot turn on a provider that the host has disabled.
- POST /ai/control uses optimistic revisions. Only an explicit security change
  with a fresh admin check can replace protected IDs or the emergency pause.
  Resetting a page edits its draft. It does not erase stored memories, jobs,
  operations or custom commands.
- POST /ai/agent/{operation} uses the dashboard session, origin, CSRF, rate
  limits and a fresh guild membership check. The server resolves all identities
  and reloads stored revisions. Commands and schedules call the same commit
  paths as Discord. Preview only generates a response with a draft personality.
  A build preview compiles a local layout. Sending the layout for review still
  requires the requester to approve each batch in the Discord channel.
- The editor permits literal {user}, {id}, {server} substitutions. The optional
  cooldown is per user and command revision and resets on process restart.
  A command may offer up to four private replies as buttons or a select,
  alongside the existing membership button. Dynamic component IDs bind the
  guild-local revision. The server rechecks current member roles and command
  policy on use. Replies are literal data and cannot launch actions.
- The diagnostics adapter re-identifies an existing finding server-side and
  reuses P1's authorized repair path. Issue descriptions and proposed targets
  from the browser cannot define a repair.

## Assets

The AI workspace is plain JavaScript and uses scoped styles. Other sections
including subscriptions and announcements still load `ai-magic-island.js`.
Keep this shared bundle in the static allowlist. When changing asset versions,
update both HTML and the service worker precache in `web_server.py`.

```sh
node --check dashboard/p1-agent.js
node --check dashboard/app.js
```

## Verification without live data changes

`tests.test_prime_ai_dashboard_assets` covers bundle shipping, service-worker
URL consistency, cleanup contracts and the static allowlist. It is included in
the isolated `tests/run_prime_ai.py` runner.

For interactive checks, the existing `tests/dashboard_harness.py` can serve the
real dashboard/backend routes with a fake Discord guild and a temporary SQLite
database. Always disable durable storage and explicitly use a temporary database
when running that harness. Its `/__test_login` route is strictly for that isolated
test server; never add it to the production app or leave the test server public.

## Browser regression

With the Python dependencies, Playwright and Chromium installed, run
`PYTHONPATH=. python tests/check_p1_dashboard_browser.py`. Set
`CHROMIUM_PATH` for a different executable. Set `P1_SCREENSHOTS` to keep
captures. The test starts a loopback server with simulated Discord and a
temporary database. It exercises all 16 pages and their subpages, compares
the mobile navigation and save dock bounds, checks unsaved edits, saves channel and budget settings, and
previews a build at 1450, 390 and 320 CSS pixels. This does not validate any
live bot or provider behavior. It also exercises both interactive reply
previews. The [P1 verification notes](p1-agent-v2-validation.md) include
the upgrade rehearsal, local command inventory and activity-log measurements.
