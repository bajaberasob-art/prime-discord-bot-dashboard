# AIGES link previews

The public login page and the signed-in dashboard share the same title,
description, favicon, Open Graph and Twitter card metadata. The HTML is
server-rendered, so link crawlers do not need JavaScript or Discord login.

- The 48×48 PNG favicon and conventional multi-size /favicon.ico are public.
- The 1200×630 PNG share card is served from /static/aiges-share-v1.png.
- The existing PWA icon remains unchanged.

Production URLs are taken from DASHBOARD_PUBLIC_URL (optional public origin,
e.g. https://aiges.example), Render's RENDER_EXTERNAL_URL or
RENDER_EXTERNAL_HOSTNAME, then the configured Discord REDIRECT_URI origin.
DASHBOARD_BASE_PATH determines the externally mounted path; the default is /.
The metadata never derives its canonical domain from request Host or forwarded
headers. If there is no configured public origin, local development uses
relative image metadata.

If the public URL changes, set DASHBOARD_PUBLIC_URL and restart the service.
When replacing a preview image, version the asset URL in both HTML documents
and the server allowlist. Sharing apps may cache earlier previews even after
deployment; the display format is ultimately controlled by the sharing app.

The editable share card vector is dashboard/aiges-share-v1.svg. It uses the
existing AIGES gold star mark from web_server.py, and can be exported at
1200×630 using Inkscape with DejaVu Sans and Noto Sans Arabic installed.
