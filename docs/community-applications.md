# PRIME Community Applications

PRIME already has a dedicated ticket CRM, CAPTCHA verification, welcome/onboarding,
self-role panels, suggestions, polls, and a legacy clan application workflow. This
module adds reusable, server-scoped application forms without replacing those systems.

## Discord workflow

- /application_form_create: administrators choose a name, description, private
  review channel, optional acceptance role, and cooldown. A follow-up modal accepts
  one question per line.
- Question format: Question label | paragraph | required. The style can be
  short or paragraph; the final token can be required or optional.
- /application_forms: list the server's forms.
- /application_form_toggle: enable or disable a form without deleting its history.
- /apply: members choose an active form and answer it inside Discord.
- /applications_pending: administrators list pending submissions.
- /applications_export: export up to 100 submissions in the selected status to UTF-8 CSV (spreadsheet formula cells are escaped).
- /application_view: reopen a saved pending request in a private review interaction
  when the configured review-channel message could not be delivered.
- The PRIME web dashboard includes a form builder, per-status review queue,
  approve/reject controls, form activation controls, and CSV export.
- A private review-channel message contains the answers and persistent Accept/Reject
  controls. A successful acceptance can grant the configured role automatically.

Each form supports 1–5 questions because Discord modals have a five-input limit.
Question text can be short or paragraph style. Each server's forms and submissions
are isolated by guild ID. Submissions are protected against duplicate pending
requests and optional re-application cooldowns.

## Permissions and setup

The bot needs View Channel, Send Messages, and Embed Links in the review channel.
When an accepted role is configured, PRIME also needs Manage Roles and its highest
role must be above the configured role. The form-creation commands require Manage
Server. Only members with Administrator or Manage Server can approve or reject
requests in this first release.

Review channels should be private to the responsible reviewers. Application answers
may contain personal information; do not expose review messages to ordinary members.

## Dashboard API and permissions

The dashboard uses the existing authenticated guild session, live administrator
authorization, same-origin checks, and CSRF protection for every write operation.
Review-channel and acceptance-role IDs are validated against the selected Discord
guild, and bot role hierarchy is checked before an acceptance role can be configured
or assigned. CSV is generated server-side and spreadsheet formula cells are escaped.

## Data and compatibility

The module uses additive community_application_forms and community_applications
tables through PRIME's existing shared SQLite connection manager. Existing
clan_applications rows are not migrated, renamed, or modified. A failed review-channel
delivery does not delete a submission; administrators can recover it from the pending
queue with /application_view. The initial release is operated through Discord slash
commands; a visual form-builder section in the web dashboard is a follow-up integration.
Existing tickets,
welcome settings, CAPTCHA settings, roles, Profile, and Rank remain on their
current implementations.
