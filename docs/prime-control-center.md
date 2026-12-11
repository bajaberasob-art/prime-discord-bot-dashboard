# PRIME Control Center and Member Trust

## Control Center

The Control Center is a unified read-only operational view over PRIME's existing services. It aggregates server metadata, ticket CRM metrics, application status counts, private report queue counts, AI knowledge-source counts, recent warnings, bot latency, and support-team ticket outcomes. It does not create replacement moderation, ticket, analytics, or knowledge databases.

Staff performance indicators are descriptive only. A low average rating with a sufficient number of closed tickets is labelled for human review; it is not an automated finding of misconduct and never triggers discipline. The first-response watch lists open tickets with no first response after a 60-minute baseline and sorts them by priority and age. It is read-only; it does not close tickets or silently change assignments.

## Member reputation

`member_reputation.py` stores an explicit guild-scoped reputation score and immutable adjustment events. A staff adjustment requires:
- A real non-bot member in the target guild.
- A non-zero change between -1,000 and +1,000.
- A reason between 4 and 300 characters.
- A unique idempotency key.

Scores are bounded between -10,000 and +10,000. SQLite `BEGIN IMMEDIATE` serializes concurrent adjustments. Replaying the same key with the same target and delta returns the prior event without applying the score twice; reusing it for a different target or delta is rejected. Every event records actor, reason, delta, score after the operation, and timestamp. The API requires the PRIME admin management tier for writes and staff tier for read access.

## Cross-server settings templates

`guild_templates.py` stores private or explicitly shared templates. A template contains only an allowlist of portable, non-secret settings. Channel IDs, role IDs, credentials, user data, tickets, messages, and other operational records are excluded. Applying a template:
1. Requires the target server's admin management tier and a valid CSRF-protected dashboard write.
2. Loads only templates owned by the actor or explicitly shared.
3. Revalidates the portable allowlist against `SETTINGS_SCHEMA`.
4. Uses the existing settings revision to reject stale writes rather than overwriting concurrent edits.
5. Returns the exact applied key list and reminds the administrator to reselect server-specific channels and roles.

Shared templates are visible to other authorized staff, but only the creator can delete them.

## AI reviewer assistance

Application reviewers can request an optional PRIME AI analysis for pending or in-review submissions after an explicit confirmation that question text and answers will be sent to the configured PRIME AI provider. The prompt contains only question labels and answers, omits applicant identifiers, disables memory retrieval, and explicitly treats applicant content as untrusted data. The assistant can summarize evidence, highlight gaps, and suggest interview questions. It cannot accept/reject a request, assign a role, change status, or modify scores. The generated analysis is recorded in the application audit log. A human reviewer remains responsible for every decision.

## Existing workflow and knowledge systems

- The application workflow builder provides conditional multi-step forms, reviewer assignment, internal scoring, interviews, acceptance/rejection, audit history, and export. PRIME AI reviewer assistance is optional and remains separate from the human decision.
- The ticket smart queue uses the existing CRM's priority/escalation, claim/transfer, member management, internal notes, transcripts, ratings, staff metrics, and safe idle auto-close. The Control Center adds a read-only first-response watch for open tickets that exceed the 60-minute baseline.
- PRIME AI's existing knowledge base provides guild-scoped source management and cited retrieval. The Control Center reports its status; it does not create a second knowledge store.

## API and storage

- `GET /api/guild/{guild_id}/control-center`
- `GET /api/guild/{guild_id}/reputation`
- `GET /api/guild/{guild_id}/reputation/{user_id}`
- `POST /api/guild/{guild_id}/reputation`
- `GET|POST /api/guild/{guild_id}/templates`
- `POST|DELETE /api/guild/{guild_id}/templates/{template_id}` (apply/delete respectively)
- `POST /api/guild/{guild_id}/applications/{application_id}/assist`

The reputation and template tables are additive and use PRIME's existing SQLite connection manager. The new views are mounted in the existing dashboard shell and cleaned up when navigating away.
