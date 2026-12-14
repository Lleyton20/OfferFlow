# Automatic application sync

OfferFlow applications used to change only when the user edited them by hand or
captured a job page with the extension. The sync engine is the single path by
which *automatic* observations — a recruiting email, a spreadsheet import, a
webhook, a future mailbox connector — update the pipeline, so every producer
gets the same dedupe, conflict, and audit behavior instead of reimplementing it.

```
producer ──▶ SyncEventData ──▶ sync_service.apply_sync_event ──▶ Application
(pasted email,                    │  idempotency check              + status history
 CSV/JSON import,                 │  identity match / create        + sync_events log row
 extension, webhook,              │  gap-fill merge
 Gmail connector later)           │  forward-only status transition
                                  ▼
                            outcome: created / updated / merged /
                                     noop / blocked / duplicate
```

## Endpoints

All routes authenticate with the session cookie **or** a personal access token
(`Authorization: Bearer of_...`, created in Settings → API tokens), so scripts,
the extension, and webhook relays can push events without a browser session.
Outcomes are reported in the response body, not via HTTP status codes: a
`blocked` transition is a successful sync call with a refused change.

### `POST /sync/events` — one event or a batch

```json
{
  "company": "Stripe",
  "role": "Software Engineer Intern",
  "status": "Online Assessment",
  "event_type": "oa_invite",
  "source": "webhook",
  "idempotency_key": "greenhouse-12345",
  "job_url": "https://stripe.com/jobs/123",
  "deadline": "2027-01-15"
}
```

A JSON list applies a batch in order. The response is always
`{"results": [...]}` with one result per event: `outcome`, human-readable
`detail`, `application_id`, the application's `company`/`role`/`status` after
the event, `sync_event_id`, and `prior_outcome` for duplicates. `role` may be
omitted when the producer only knows the company (see identity matching).
`force: true` authorizes an otherwise-refused transition (backwards, out of a
terminal stage, or an unrecognized status stored verbatim) — it exists for
user-confirmed corrections, and producers should not set it on their own.

### `POST /sync/import` — CSV or JSON

Body: `{"format": "csv" | "json", "content": "<file text>"}`. JSON content is a
list of objects (a `{"applications": [...]}` wrapper is also accepted). Headers
and keys are mapped tolerantly:

| Field | Accepted names |
| --- | --- |
| company | `company`, `employer`, `organization` |
| role | `role`, `title`, `job title`, `position`, `job` |
| status | `status`, `stage` (aliases like `OA`, `phone screen` work) |
| date applied | `date_applied`, `date applied`, `applied date`, `date` |
| deadline | `deadline`, `due date` |
| job URL | `job_url`, `url`, `link`, `job link` |
| location | `location`, `city` |
| notes | `notes`, `note`, `comments` |

Dates may be ISO (`2027-01-15`), `MM/DD/YYYY`, or `January 15, 2027`. Rows
missing a company or role are skipped and reported in `errors` with their row
number; an unrecognized date is ignored with a warning rather than losing the
row. The response carries per-row `results`, `errors`, and an outcome
`summary`. Re-importing the same file is a no-op (see idempotency); editing a
row — say, advancing its status — makes it a new event that applies normally.

### `POST /sync/email` — paste a recruiting email

Body: `{"subject": "...", "body": "...", "from": "..."}` (`sender` is accepted
instead of `from`). The email is parsed deterministically
(`backend/app/services/email_parser.py`, no model calls) into an event type —
`confirmation`, `oa_invite`, `interview_invite`, `offer`, `rejection`, or
`other` — plus company, role, implied status, and deadline where they can be
extracted, a confidence score, and the matched signal phrases so the UI can
show *why*. Unknown fields are `null`; the parser never invents them (mail
sent through an ATS such as greenhouse.io yields no company from the sender
domain, because the domain names the ATS, not the employer).

`POST /sync/email?dry_run=true` returns the parse preview with `result: null`
and applies nothing — the intended UI flow is preview, then confirm. Without
`dry_run`, a recognized email is applied as a sync event with source `email`;
an `other` email returns a `blocked` result and changes nothing. Pasting the
same email twice is a `duplicate` (the default idempotency key hashes the
email). Deadline dates without a year ("complete by January 15") resolve to
the next occurrence of that month/day, so read in December they mean the
coming January; a date only counts as a deadline next to a cue like "by",
"before", "deadline", or "expires" — an interview *scheduled on* a date is not
a deadline.

### `GET /sync/log?limit=50`

The user's recent sync events, newest first (max 200): source, event type,
company/role/status requested, outcome, detail, and the application touched.
This is the audit trail behind "why did this card move?".

## Transition and conflict rules

Standard stages are ranked; sync may only move a card forward:

| Rank | Stage |
| --- | --- |
| 0 | Applied |
| 1 | Online Assessment |
| 2 | Recruiter Screen |
| 3 | Technical Interview |
| 4 | Final Round |
| 5 | Offer (terminal) |
| 6 | Rejected (terminal) |

- Forward moves are allowed, including skipping stages (Applied → Technical
  Interview) and moving to Rejected from any non-terminal stage.
- **Offer and Rejected are terminal.** Leaving either, moving backwards, or
  applying an unrecognized status is `blocked`: the status is left untouched,
  the reason is logged, and only an explicit `force: true` overrides it. This
  is what stops a late-arriving confirmation email from resurrecting a
  rejected application, or a stale import from dragging a card backwards.
- Same status is a merge/no-op and never writes a duplicate status-history row.
- A free-text current status outside the standard stages is unranked: a
  standard incoming status may replace it; an unrecognized incoming status may
  not replace anything without `force`.

Identity matching, in order: normalized `job_url` (tracking parameters
stripped, same normalization as extension capture), then case-insensitive
company + role created within the last 180 days (a full recruiting cycle;
older than that, the same company + role is a new application season). An
event with a company but no role matches only when the user has exactly one
recent application at that company — otherwise it is `blocked` rather than
guessed. No match creates a new application with the event's status (or
`Applied`), its deadline, and `source` set to the producer.

Field merging is **gap-fill only**: `job_url`, `location`, `notes`, and
`date_applied` are filled when empty and never overwrite what the user typed.
Two deliberate exceptions: `deadline` is set whenever an event provides one (a
newer OA/interview deadline supersedes the old one — it is operational data
owned by the process, not user prose), and `last_synced_at` always records
that sync touched the application. A status change also appends to the
application's status history, exactly like a manual edit.

Outcomes: `created` (new application), `updated` (status changed), `merged`
(fields filled, status unchanged), `noop` (nothing to change), `blocked`
(refused, with the reason in `detail`; gap-fill and deadline still merge), and
`duplicate` (idempotent replay).

## Idempotency

Every event carries an idempotency key, unique per user
(`sync_events` has a `(user_id, idempotency_key)` unique constraint). A replay
returns the original outcome as `duplicate` with `prior_outcome` set, writes
no new log row, and re-applies nothing — producers can retry safely after
timeouts. Key sources, by producer:

- API/webhook/extension events: the producer's own key if supplied, else a
  generated UUID (each call is then a distinct event).
- CSV/JSON import rows: a SHA-256 content hash of the normalized row, so
  re-importing a file is a no-op and editing a row makes a new event.
- Pasted email: a SHA-256 hash of sender + subject + body, so re-pasting the
  same email is a no-op.

## Producers

- **Browser extension** — captures already dedupe and gap-fill via
  `/capture`; status-bearing observations (e.g. a confirmation page after
  applying) should POST to `/sync/events` with the personal access token it
  already holds, `source: "extension"`, and a stable key such as the
  normalized job URL + observed status.
- **Webhooks / scripts** — POST to `/sync/events` with a personal access
  token, `source: "webhook"` (or the relay's name), and the upstream system's
  event ID as the idempotency key. Batch lists are applied in order; each
  event commits independently, so one blocked event does not roll back its
  neighbors.
- **Import UI** — read the file client-side and POST its text to
  `/sync/import`; show the `summary` and `errors` back to the user.
- **Email paste UI** — POST to `/sync/email?dry_run=true`, render the parse
  (including matched signals), and only apply on confirm.

## Gmail connector (design, not implemented)

The paste-an-email flow is the manual version of a mailbox connector. The
planned design, deliberately **not** built yet and with no scraping of any
kind:

- **Auth**: Google OAuth 2.0 authorization-code flow per user, scope
  `https://www.googleapis.com/auth/gmail.readonly` only — read access is all
  sync needs; nothing is sent, labeled, or modified. Refresh tokens are stored
  encrypted at rest, and disconnecting revokes the grant and deletes them.
- **Discovery**: an initial bounded search (e.g. `newer_than:180d` with
  recruiting keywords) seeds the pipeline; afterwards the Gmail **History
  API** (`users.history.list` from a stored `historyId`, with a Pub/Sub
  `users.watch` push as the low-latency option and periodic polling as the
  fallback) delivers only new message IDs. A full re-scan happens only if the
  stored `historyId` expires (Gmail returns 404), and idempotency makes that
  re-scan safe.
- **Processing**: each candidate message is fetched (`users.messages.get`,
  metadata + plain-text body), run through the same deterministic
  `email_parser`, and — only when it classifies as a recruiting event with an
  identified company — applied via `apply_sync_event` with
  `source: "gmail"` and the Gmail message ID as the idempotency key
  (`gmail:<message-id>`), so history replays and overlapping polls are
  duplicates, never double-applies. `other` mail is ignored without a log
  row; ambiguous matches surface as `blocked` in `/sync/log` for the user to
  resolve rather than being guessed.
- **Privacy**: message bodies are parsed in memory and not stored; the sync
  log keeps only the extracted company/role/status/outcome. The connector is
  opt-in per user and off until they connect it.

## Schema

Migration `0005_sync_engine` adds `applications.deadline` (ISO date string,
nullable), `applications.last_synced_at` (nullable timestamp), and the
`sync_events` audit table. `deadline` and `last_synced_at` are exposed on
application reads; `deadline` is also accepted on create/update so the user
can set it by hand.
