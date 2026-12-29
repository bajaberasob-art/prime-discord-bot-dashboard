# Python Discord Bot

A starter Discord bot built with Python and `discord.py`. It currently includes:

- `/ping` for gateway latency
- `/hello` for a user greeting
- `/serverinfo` for basic server details
- Moderation commands: `/timeout`, `/untimeout`, `/warn`, `/warnings`, `/clear`, and
  `/lockdown`
- Automatic invite detection, mass-mention protection, duplicate-message detection, and
  timed spam protection
- CAPTCHA verification, account-age gating, scam-link blocking, and anti-nuke audit-log
  monitors
- Slash-command syncing for either one development server or all servers
- Structured logs and clear startup errors

## Run it

The bot reads its token from the `DISCORD_BOT_TOKEN` Replit Secret.

```bash
python main.py
```

The configured project workflow runs `python main.py` automatically.

## Dashboard access

The Discord bot serves its dashboard on port `8099`, and the API service exposes
it through the public project domain at `/api/dashboard/`.

Open:

```text
https://<REPLIT_DEV_DOMAIN>/api/dashboard/
```

The root URL redirects there automatically. Select **تسجيل الدخول عبر ديسكورد**
and sign in with an account that owns the server or has the Administrator
permission.

For Discord OAuth login, add this exact callback URL under **OAuth2 → Redirects**:

```text
https://<REPLIT_DEV_DOMAIN>/api/dashboard/api/auth/callback
```

The dashboard uses `CLIENT_ID`, `CLIENT_SECRET`, and `REDIRECT_URI` for OAuth
login. `CLIENT_SECRET` must be stored as a Replit Secret; never put it in the
bot invite URL or source code.

## Discord setup

1. Create an application in the [Discord Developer Portal](https://discord.com/developers/applications).
2. Open **Bot**, create the bot user, and copy its raw token into the `DISCORD_BOT_TOKEN` Replit Secret. Do not use the Application ID, public key, client secret, or an OAuth URL.
3. In **Bot → Privileged Gateway Intents**, enable **Server Members Intent** and
   **Message Content Intent**, then save the change. The security cog uses the members
   intent for account-age gating and ban/join events, and the message-content intent for
   scam-link blocking. Presence Intent is not required.
4. Open **OAuth2 → URL Generator**.
5. Select the `bot` and `applications.commands` scopes.
6. Select the permissions the bot needs, including **View Channel**, **Send Messages**,
   **Embed Links**, **Add Reactions**, **Read Message History**, **Manage Messages**,
   and **Manage Channels**. The community commands use Embed Links for suggestions and
   polls, Add Reactions for suggestion voting, and Manage Channels for live counters.
   Add these security permissions where the corresponding feature is enabled:

   | Permission | Used by |
   | --- | --- |
   | View Audit Log | Anti-nuke channel, role, and mass-ban monitors |
   | Moderate Members | Scam-link timeout |
   | Manage Roles | CAPTCHA role assignment and anti-nuke quarantine |
   | Kick Members | Account-age gate for accounts younger than three days |
   | Mention Everyone | Emergency anti-nuke alert in the system channel |

   Do not grant these permissions to unrelated bots or roles. The bot must also be
   above the verified CAPTCHA role and any roles it may quarantine.
7. Open the generated URL and add the bot to your server.

Existing installations must grant **Embed Links** and **Add Reactions** to the bot role
in the channels where community commands are used, or reauthorize the bot with an
updated OAuth URL containing those permissions.

For fast slash-command updates during development, add a non-secret `DISCORD_GUILD_ID`
environment variable containing the server ID. Without it, commands sync globally, which
can take longer to appear.

After the bot connects and commands finish syncing, an administrator can run
`/setup_captcha` and choose the role that verified members should receive. The CAPTCHA
button remains active while the bot is running and each server's button is bound to its
own selected role.

## AIGES audit directory

1. Create a regular text channel and deny **View Channel** to `@everyone`. Review
   every role and member override. Anyone with access to the parent can see the
   public threads inside it, including previously posted records.
2. Give the bot **View Channel**, **Read Message History**, **Send Messages**,
   **Embed Links**, **Create Public Threads**, **Send Messages in Threads** and
   **Pin Messages**. **View Audit Log** enables moderator attribution when available.
3. Open **السجلات** in the dashboard, select the channel, review the event filters
   and choose **حفظ وإنشاء الفهرس**. Existing destinations stay active until setup
   succeeds. Use **اختبار الثريد** to send a sample even if a category is disabled.

The bot pins links to 12 threads. Saving again reuses the thread IDs and repairs
the directory. New events reopen archived threads and replace missing threads.
Unlock locked threads manually. Moving the directory leaves old records in place.
If the parent becomes visible to `@everyone`, delivery stops. Restore the channel's
privacy immediately to protect existing messages.

Deleted and edited message text is opt-in. Enable the Message Content intent in
Discord and the corresponding event filters to include available text. Uncached
deletions only include the channel and message ID.

## Extend the bot

Add additional slash commands next to the starter commands in the loaded cogs. Keep
privileged intents disabled unless a feature explicitly needs them, and request only the
permissions required by that feature. The security and moderation cogs are loaded from
`main.py` before slash commands are synced.

## PRIME Leveling

The leveling system is managed from the authenticated dashboard at `/api/dashboard/`. PRIME separates lifetime leveling from scheduled Daily/Weekly/Monthly TOP periods.

Manual commands include `/rank`, `/lvl`, `لفل`, and `rank`; `/rank` defaults to a single PRIME PNG card. `/top` and `توب` show the lifetime server leaderboard with Text/Voice modes. Scheduled Daily/Weekly/Monthly TOP use only XP earned inside their configured period and do not reset lifetime XP or levels.

Dashboard notification settings are stored in PRIME controls and are applied through the leveling settings API. Legacy leveling fields remain as compatibility storage for existing installations.

Runtime SQLite files are ignored by Git via `*.db`, `*.sqlite`, and `*.sqlite3`. Existing deployments that intentionally use a tracked legacy database should migrate that data to their persistent `DB_PATH` before removing the legacy file from the repository; do not delete a live production database blindly.


## Discloud deployment verification

After a change is merged into `main`, verify the deployed revision in the Discloud app details before testing dashboard features. The latest GitHub commit and the latest deployed commit are separate states; a successful rebuild or restart alone does not prove that the newest revision was deployed. If the displayed revision is stale, refresh the GitHub repository list and inspect the deployment event/log before retrying the build.


## Profile customization store administration

The profile-store API is served by the existing authenticated dashboard backend. Catalog writes require the dashboard's CSRF/session checks, the live admin management tier for the selected guild, and bot-owner authorization. The application owner is detected from discord.py when available; otherwise configure one of these comma-separated environment variables with Discord **user IDs**: `PROFILE_STORE_ADMIN_IDS`, `BOT_OWNER_IDS`, or `BOT_OWNER_ID`.

Uploaded catalog images are validated server-side and accept PNG, JPEG/JPG, WebP, and bounded animated GIFs. GIF uploads preserve animation with a maximum of 60 frames, 32 million aggregate frame pixels, and a 5MB sanitized output limit; APNG and animated WebP remain rejected. Static files are re-encoded to strip source metadata and stored outside the public dashboard directory beside the configured database volume, under `profile_store_assets/catalog/`. Set `PROFILE_STORE_ASSET_DIR` to an alternate private persistent directory if needed; paths inside `dashboard/` are rejected. The profile-card output remains a static PNG and uses the first GIF frame.

The custom-upload toggle and price are global store settings, but the member-facing custom-upload workflow is not yet wired into the public storefront routes. The shop does have a separate `user_profile_gem_wallets` table and transactional gem debiting in the existing purchase service; do not treat the custom-upload toggle as proof that the member upload purchase flow is implemented.

## PRIME AI: Groq-first free provider stack

PRIME AI uses the pinned Groq model `qwen/qwen3.8-27b` as its primary text provider. Configure `GROQ_API_KEY` as a Discloud secret. When Groq is unavailable, text-only requests can use OpenRouter's free router; configure `OPENROUTER_API_KEY`. The OpenRouter adapter rejects model IDs unless they are `openrouter/free` or end in `:free`. The Groq adapter pins the model ID and rejects unapproved overrides.

Provider order is Groq → OpenRouter Free → Gemini. Gemini is deliberately **disabled as an automatic fallback by default** to honor the no-unexpected-cost preference. Enable the third route explicitly with `PRIME_AI_ALLOW_GEMINI_FALLBACK=1` and `GEMINI_API_KEY`; Gemini API usage may be billable depending on the account, model and current quota. This switch is an explicit operator choice, not a claim that Gemini is always free. The third route is also the path for audio and other binary media that the first two providers cannot safely process. Groq can process supported PNG/JPEG/WebP images; OpenRouter remains text-only.

The runtime uses bounded provider timeouts, isolated request payloads, actual-provider/model audit telemetry, and skips providers that cannot process the request's media rather than silently discarding attachments. Existing guild provider settings migrate to the pinned Groq model. AI action plans continue through PRIME's server-side action registry, permission checks, requester-bound confirmations for dangerous operations, and audit trail; provider output is never executed as trusted code.

The separate image-generation command remains on its existing Gemini image path and may incur charges. Provider free-tier quotas and availability are not guaranteed. Keep provider keys in Discloud secrets and never paste them into Discord or source code.
