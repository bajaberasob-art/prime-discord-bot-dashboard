# PRIME AI dashboard

## Production surface

The signed-in dashboard's AI/Talk surfaces are rendered by
`dashboard/ai-control.js` and styled by `dashboard/ai-control.css`.
`dashboard/app.js` supplies the authenticated request adapter and guild identity.
The React artifact's home page is not the signed-in AI administration interface.

The P1 workspace has 16 destinations. The desktop rail and compact selector
share one map. Standalone Talk still uses the same control record. Chat and
the old local engine remain available while the new agent is being verified.
Choose a text channel, enable the selected channel and enable P1 V2 routing
to opt in. Configuring a provider does not test its connectivity.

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

## Magic UI enhancement

The small React island lives in
`artifacts/prime-dashboard/src/ai-island/`. It uses registry Magic UI components
for numbers, entrance transitions and a restrained border effect.

- It is built to `dashboard/ai-magic-island.js`, a self-contained production IIFE.
- AI lazily loads it using the same base URL and cache version as its own script.
- It receives actual loaded counters, not fabricated usage figures.
- Static status tiles remain usable if the optional bundle does not load.
- Roots and the island's injected style are disposed on rerender/navigation.
- Reduced motion disables the moving border and animated counters.
- AI styles use the existing PRIME theme variables; do not apply the island's
  Tailwind reset or theme globally to unrelated dashboard pages.

## Build

From the workspace root:

```sh
PORT=8099 BASE_PATH=/ pnpm --filter @workspace/prime-dashboard run build
pnpm --filter @workspace/prime-dashboard run typecheck
node --check dashboard/ai-control.js
```

The regular artifact build regenerates the island before building the artifact.
The standalone `build:ai-island` command also regenerates just the optional
dashboard enhancement.

The Python server intentionally uses a static-file allowlist. Register any new
dashboard bundle there; do not replace it with unrestricted filesystem serving.
Keep HTML asset versions, the lazy-load URL and service-worker precache URLs in
sync when changing assets.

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
the mobile navigation and save dock bounds, saves channel settings and
previews a build at 1450, 390 and 320 CSS pixels. This does not validate any
live bot or provider behavior. It also exercises both interactive reply
previews. The [P1 verification notes](p1-agent-v2-validation.md) include
the upgrade rehearsal, local command inventory and activity-log measurements.
