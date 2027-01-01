# AIGES CONTROL public landing

Unauthenticated visitors receive the AIGES landing page at / and /dashboard.
Authenticated sessions still receive the existing dashboard shell. Discord
OAuth login, session validation, permissions and private APIs are unchanged.

- `/invite` redirects to the existing bot install URL configured by CLIENT_ID
  and BOT_INVITE_PERMISSIONS; it returns 503 if the ID is not set.
- The public page is Arabic by default. The EN/AR control and `?lang=en`
  switch the UI language locally, including the nine interactive demo examples.
- Welcome, tickets, protection, leveling, economy, voice, applications,
  announcements and A1 examples use local simulated data.
  They never send mutations or AI requests. No real guild is accessed.
- A cinematic first-visit introduction uses the existing AIGES emblem and an
  original gold/obsidian portal. The 3.4-second presentation transitions into
  the anonymous landing, supports Skip/Enter/Escape, and can be replayed.
  Session storage prevents forced repeated intros on reload; deep links and
  OS reduced-motion preferences bypass automatic playback.
- The panoramic A1 hero reacts to pointer movement. Original illustrated system
  scenes form an eight-chapter mission gallery, with next/previous controls,
  matching demo links and bilingual descriptive steps. Canvas embers and
  visual transitions run locally; canvas drawing pauses offscreen, in hidden
  tabs and with reduced motion. A motion switch is provided. No new server API
  or Discord calls are introduced.
- Welcome message content, template variables, color and display mode update
  locally. Save/undo are in-memory only (no storage or network writes).
  A1 conversations are scripted, not live model calls.
- Public counts and status use the pre-existing /api/login/status endpoint.
  Automatic status requests occur at most once per minute, pause when the tab
  is hidden, and have an eight-second timeout. Manual refresh is rate-limited
  on the client. Unknown counts remain unknown.
- The existing public preview metadata, PWA and site verification stay intact.

Run `node tests/aiges_landing_smoke.cjs` for fast offline behavior checks,
`python -m unittest discover -s tests -p 'test_dashboard_landing.py'` for
public routes, and `node tests/aiges_landing_browser.cjs` with Playwright and
Chromium installed for real responsive layout and browser interaction tests.
Set LANDING_SCREENSHOTS to an existing directory for mobile and desktop
screenshots and the actual opening animation as a WebM video. The browser CI job captures them automatically.
