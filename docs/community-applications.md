# PRIME Community Applications

PRIME already has a dedicated ticket CRM, CAPTCHA verification, welcome/onboarding,
self-role panels, suggestions, polls, and a legacy clan application workflow. This
module adds reusable, server-scoped application forms without replacing those systems.

## Discord workflow

- /application_form_create: administrators choose a name, description, private
  review channel, optional acceptance role, and cooldown. A follow-up modal accepts
  one question per line; longer forms are completed through a multi-step wizard.
- Question format: Question label | paragraph | required. Supported answer types are
  short, paragraph, choice, yes_no, and attachment_url (a validated HTTP(S) file link); the final token can be required or optional.
  Choice questions add a fourth token with 2–10 semicolon-separated options, e.g.
  `Preferred role | choice | required | Moderator; Helper; Event Host`. Conditional questions add a fifth token such as `depends_on=q1:نعم`; the referenced question must appear earlier in the form. A conditional required answer is enforced only when the parent answer matches.
- /application_forms: list the server's forms.
- The dashboard form builder can edit an existing form's questions, review channel, acceptance role, and cooldown without deleting previous submissions. Existing requests keep snapshots of their original form name, questions, review channel, and acceptance role.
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

Each form supports 1–25 questions. Discord's five-input modal limit is handled by a multi-step wizard, with no more than five questions shown in each step. Conditional questions whose parent answer was given in an earlier step are shown only when their condition matches. The wizard keeps answers while the interaction is active; if it times out, the member can restart /apply.
Short/paragraph text, validated choice answers, and yes/no answers are supported. Each server's forms and submissions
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
tables through PRIME's existing shared SQLite connection manager. Form edits preserve historical submission snapshots; a one-time additive migration backfills snapshots for older requests before edits are applied. Existing
clan_applications rows are not migrated, renamed, or modified. A failed review-channel
delivery does not delete a submission; administrators can recover it from the pending
queue with /application_view. The workflow is available through Discord slash commands
and the PRIME dashboard's visual form builder and review queue.
Existing tickets,
welcome settings, CAPTCHA settings, roles, Profile, and Rank remain on their
current implementations.


## Reviewer workflow extensions

- Reviewers can be assigned to an active application from the dashboard. The assigned reviewer must be a current guild member with Administrator or Manage Server permission.
- Each authorized reviewer can save a private 1–5 score and internal feedback. Scores are stored per reviewer and never shown in the applicant-facing result message.
- Staff can schedule an interview with an ISO-8601 date/time, location or meeting link, and private notes. Scheduled interviews can be marked completed or cancelled.
- The workflow panel shows reviewer scores, interview entries, and a per-application audit trail.
- Application statistics are calculated from the full guild-scoped table, not only the visible queue page. Approval rate is based on decided applications (approved + rejected).
- The new workflow data is stored in additive tables; existing submissions and form history are preserved.


## Service event channels and embed templates

Each service can configure four optional notification channels in its dashboard editor: staff scoring, accepted applicants, rejected applicants, and operations. Each has independent title, description, color, footer, thumbnail and banner. Supported placeholders: `{member}`, `{service}`, `{request_id}`, `{event}`, `{score}`. The dashboard preview uses sample values. Image URLs must use HTTPS. Score, rejected and operations destinations must be private; accepted announcements may be public by explicit administrator selection. Applicant answers, private notes and payment references are never automatically inserted. The current service settings apply at the time an event is emitted. Discord permissions are checked again before delivery. Notifications are best-effort and a failed announcement never reverses a persisted decision; a durable retry queue is not yet provided.
