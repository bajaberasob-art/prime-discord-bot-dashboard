# PRIME Community Operations

This release extends the existing PRIME community modules rather than creating parallel copies of ticketing, verification, welcome, roles, suggestions, polls, giveaways, moderation, or economy.

## Community events

- `/event_create`: publish a scheduled event with a timezone-aware ISO-8601 date, optional description/location, and optional attendee capacity.
- Members use a persistent RSVP button to register or cancel.
- Capacity overflow is handled with a waitlist. When a confirmed attendee cancels, the oldest waitlisted member is promoted. Cancelling a waitlisted entry does not incorrectly promote another person.
- `/events`: list upcoming events and attendee counts.
- `/event_cancel`: cancel an event and disable its RSVP controls.
- `/event_reward`: after the event, pay the same configured PRIME economy currency to confirmed attendees. Payout is recorded in a unique event ledger and performed in one database transaction; the same event cannot be paid twice.
- Event records and RSVP state are isolated by guild ID. Persistent views are restored after bot restart.

## Ticket idle auto-close

- The existing ticket CRM keeps its category-specific intake fields, claim/transfer,
  member management, priority/escalation, internal notes, HTML/TXT transcripts,
  staff metrics, and member ratings.
- The existing `auto_close_minutes` setting is now enforced by a five-minute worker.
  It only targets tickets explicitly waiting for the member; active tickets and tickets
  waiting for staff are never selected.
- Before closing, PRIME builds the transcript and performs an atomic database update
  that rechecks the waiting status and idle cutoff. If a member replies during transcript
  generation, the close loses the race and the ticket stays open.
- Successful auto-close saves HTML/TXT transcripts, records an audit event, sends the
  transcript to the member when DMs are available, and exposes the existing rating view.
- A value of zero disables automatic closure. The supported range is 1–10,080 minutes.

## Private member reports

- `/report_member`: members can report another member with a reason and optional HTTP(S) evidence link.
- Reports are sent only to the existing moderation log channel configured in PRIME. Submission is blocked if that channel is missing or visible to @everyone.
- A reporter can have at most three open reports created in a rolling 24-hour window.
- Authorized staff can mark a report as resolved or dismissed using persistent review controls.
- `/reports_pending` lists open reports; `/report_view` recovers a saved report if the original review message is unavailable.
- Report records are guild-scoped and keep the reporter, target, evidence, status, reviewer, and timestamps.

## Reused PRIME systems

- Existing Tickets remain the support conversation and escalation channel.
- Existing CAPTCHA / rules verification and Welcome / Roles onboarding remain unchanged.
- Existing Suggestions, Polls, and Giveaways remain unchanged.
- Event rewards reuse PRIME's existing economy wallet and economy audit log; no second currency or balance store is introduced.
- Existing moderation and analytics logs remain the source for moderation audit events.

## Privacy and permissions

- Reports contain potentially sensitive member information and are routed only to a private moderation log channel.
- Event creation, cancellation, and rewards require Manage Server.
- Report review requires Manage Messages (or higher).
- Reward payouts are atomic and one-time per event. A failed payout is rolled back rather than partially credited.
