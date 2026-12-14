# WhatsApp companion

OfferFlow's students live in WhatsApp — that is where family, classmates,
and campus groups already are. A WhatsApp companion puts the few messages
that actually matter (a deadline tomorrow, an OA invite, a fresh F-1-open
role) where they will be seen in time, instead of in an inbox checked once
a day.

**Status update (Dec 2026): the Cloud API integration is now built**
— sending, webhook opt-in verification, digest and Flow alerts, all
env-gated. Setup steps live in `docs/whatsapp-live.md`. Until the Meta
credentials are set there, the original status below still applies:

**Status: design + preferences only. Nothing is sent.** There is no
WhatsApp provider configured, no business number, and no approved message
templates. What ships today is the notification-preferences surface
(Settings → Notifications, `GET/PUT /notifications/preferences`, migration
`0014`): channels, categories, quiet hours, and a phone number with an
opt-in status that can only reach `pending`. The UI says so plainly —
"WhatsApp sending is not live yet" — and the API returns
`whatsapp_sending_live: false`. `verified` is reserved for the real
verification flow below and cannot be set by a client.

## Use cases

In priority order; each maps to a preference category that already exists:

1. **Deadline nudges** (`category_deadlines`) — "Your Stripe OA closes
   tomorrow at 11:59 PM CT." The highest-value message: a missed OA
   deadline is unrecoverable, and email is too slow for it.
2. **OA / interview alerts** (`category_deadlines`) — a status change the
   sync engine just detected: "Acme moved you to Online Assessment."
3. **Live F-1-open matches** (`category_new_matches`) — a fresh posting
   that explicitly sponsors / is F-1-open and matches the student's
   interests, while it is still fresh. Capped hard (see guardrails) so it
   never becomes a job-board spam channel.
4. **Weekly agent summary** (`category_weekly_summary`) — one message a
   week: pipeline counts, deadlines this week, one suggested next action.
   The WhatsApp version of the in-app agent's summary, with a link back.
5. **Visa news** (`category_visa_news`) — only policy changes that affect
   the student's situation, extractive and sourced, with the standing
   "not legal advice — check with your DSO" line. Never rumors.
6. **Referral requests** (`category_referral_requests`) — "A Grambling
   student asked about a referral at Acme" with a link to respond in-app.
   No contact details are ever put in the message itself.

Explicitly **not** use cases: marketing blasts, streaks/gamification,
recruiter outreach on the student's behalf, or anything that auto-applies.
The agent drafts; the student approves — that rule does not change on
WhatsApp.

## Provider options

Two real routes to the WhatsApp Business Platform. Both sit behind the
same internal adapter (below), so this choice is reversible.

### A. WhatsApp Business Platform Cloud API (direct with Meta)

- **What it is**: Meta's hosted API. You register a WhatsApp Business
  Account (WABA) under a Meta Business portfolio, add a phone number,
  create message templates, and call `graph.facebook.com` to send; Meta
  calls your webhook for inbound messages and delivery statuses.
- **Pros**: no middleman markup — you pay Meta's per-message/conversation
  fees only; full control of templates, quality rating, and limits;
  nothing extra to learn beyond Meta's docs.
- **Cons**: you own the operational surface — business verification,
  template approvals, webhook signature checks, token management, quality
  monitoring, and Meta's occasionally opaque review process.

### B. Twilio (or another BSP — business solution provider)

- **What it is**: Twilio wraps the same platform: you get a Twilio sender
  (or bring your own number/WABA), send via Twilio's API, and receive
  inbound/status callbacks on Twilio webhooks. Template creation still
  goes through Meta approval, via Twilio's console/API.
- **Pros**: faster to first message, good docs and debugging tools,
  delivery/status handling and number management are more forgiving;
  easier if SMS fallback is ever wanted from the same account.
- **Cons**: Twilio adds its own per-message fee on top of Meta's fees;
  one more vendor holding student phone numbers; some platform features
  lag behind Meta's API.

**Recommendation**: start with **Twilio for the pilot** if speed matters
more than unit cost at small volume, but build the adapter boundary so
moving to the Cloud API direct is a config change, not a rewrite. At
student scale the cost difference is small (see estimates); the deciding
factor is operational time. Revisit once volume makes the markup real.

## Platform rules that shape the design

These are Meta's rules, not preferences — violating them gets the number
restricted or banned, which would kill the feature for every student.

### Template messages

- Outside an open conversation window (below), businesses may only send
  **pre-approved template messages**: fixed text with `{{1}}`-style
  variables, submitted to Meta for review before first use.
- Templates have categories — **utility** (transactional: deadline
  reminders, status alerts), **marketing** (promotional: new-match
  digests may land here), and **authentication** (one-time codes).
  Category affects price and approval scrutiny. Mislabeling marketing as
  utility to save money risks template rejection and quality penalties;
  label honestly.
- Approval is per template per language, typically hours to a day or two,
  and can be rejected for vague variables, missing opt-out language, or
  content that reads as spam. Budget iteration time; keep variables
  concrete (company, date) and never put a whole free-form paragraph in
  one variable.
- Draft templates to submit first (utility unless noted):
  - `deadline_nudge`: "Hi {{1}}, your {{2}} {{3}} deadline is {{4}}.
    Open OfferFlow to prepare: {{5}} Reply STOP to opt out."
  - `status_alert`: "Hi {{1}}, {{2}} moved your application to {{3}}.
    Details: {{4}} Reply STOP to opt out."
  - `weekly_summary`: "Hi {{1}}, your week: {{2}} active applications,
    {{3}} deadlines coming up. Next step: {{4}} {{5}} Reply STOP to
    opt out."
  - `new_match` (likely marketing): "Hi {{1}}, a fresh role that fits
    you and is open to F-1 students: {{2}} at {{3}}. {{4}} Reply STOP to
    opt out."
  - `visa_news` (likely marketing/utility — submit and see): "Hi {{1}},
    a policy update that may affect F-1 students: {{2}} Source: {{3}}
    Not legal advice — check with your DSO. Reply STOP to opt out."

### The 24-hour window

- When a student messages the business number, a **24-hour customer
  service window** opens. Inside it, free-form (non-template) replies are
  allowed — that is where a conversational agent could later live.
- Outside the window, only template messages may be sent. Every use case
  above is business-initiated, so plan on templates for all of them; the
  window is a bonus for replies ("snooze", "details"), not the delivery
  mechanism.
- Windows, template sends, and delivery statuses all arrive via webhook;
  the backend must track window expiry per user before choosing free-form
  vs template.

### Opt-in and opt-out

- **Opt-in must be explicit and recorded** before any template send:
  who, when, what they agreed to, and the exact copy they saw. Today's
  preferences save is step one of that record (`pending` +
  `whatsapp_opted_in_at`); the verification flow below completes it.
  Never message a number just because it exists in a profile, a resume,
  or a contact list.
- **Opt-out is absolute**: `STOP` (and obvious variants) immediately sets
  status back to `not_opted_in`, cancels queued messages for that user,
  and is honored even mid-campaign. `START` re-opts-in only through the
  same verification path. `HELP` returns a short explanation + link.
  Turning the WhatsApp toggle off in Settings is equivalent to STOP.
- Meta also shows users a block/report option on every business chat;
  quality rating drops (from blocks/reports) reduce sending limits and
  can restrict the number. Low volume, high relevance, and quiet hours
  are quality protection, not just politeness.

### Phone verification flow (future — not built, not faked)

1. Student turns WhatsApp on in Settings and enters a number → status
   `pending` (this is where the shipped code stops).
2. Once a provider exists, OfferFlow sends an **authentication template**
   with a 6-digit code (or a click-to-chat deep link: the student taps
   "Verify on WhatsApp", which opens WhatsApp with a prefilled code they
   send to the business number — this also opens the 24-hour window and
   proves control of the number without an OTP cost).
3. Correct code (or inbound message matching the pending code) within a
   short expiry → status `verified`, timestamp recorded. Wrong/expired
   codes are rate-limited; a changed number resets to `pending` and must
   re-verify (the shipped code already drops `verified` on number change).
4. Only `verified` users are ever enqueued a template send.

## Privacy

- **Dates, not documents** — the standing rule applies doubly here.
  Messages carry company names, stages, and dates. Never passport/SEVIS
  numbers, document photos, visa status details beyond what the student
  opted to hear news about, offer compensation, or anything a lock-screen
  preview shouldn't show. Assume every message is visible on a lock
  screen and possibly a shared/family phone.
- **Phone numbers are private**: stored only on the owner's preference
  row, returned only to that owner, never in public/shared/aggregate
  responses, never in logs, never sold or shared. Deleting the number in
  Settings (or STOP) ends all WhatsApp processing for it.
- Message content is generated from the student's own tracked data; the
  outbox (below) stores the minimum needed to send and audit (template
  name, variables, status), not a copy of their pipeline.
- The provider (Meta and/or Twilio) necessarily sees numbers and message
  content — say so in the opt-in copy, in plain language.

## Architecture (when sending is built)

```text
events (sync engine, deadlines, job refresh, news, referrals)
        |
        v
notification service  -- checks prefs: channel + category + quiet hours
        |                + verified status + caps/dedupe
        v
outbox queue (DB table) -- one row per intended message, idempotency key,
        |                  scheduled_for (quiet-hours aware), status
        v
provider adapter (env-gated) -- WHATSAPP_PROVIDER=none|meta|twilio
        |                        none = adapter refuses, rows stay queued
        v
Meta Cloud API  OR  Twilio  -->  student's WhatsApp
        |
        v
webhook (signature-verified): delivery statuses, STOP/START/HELP,
24-hour window tracking
```

Design points:

- **Env-gated like the Gmail connector**: with no provider env vars set
  (`WHATSAPP_PROVIDER` unset/`none`, plus provider credentials), the
  adapter is inert, the API keeps reporting `whatsapp_sending_live:
  false`, and the UI keeps its "not live yet" copy. Proposed variables
  (not read by any code yet): `WHATSAPP_PROVIDER`,
  `WHATSAPP_META_ACCESS_TOKEN`, `WHATSAPP_META_PHONE_NUMBER_ID`,
  `WHATSAPP_META_WABA_ID`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`,
  `WHATSAPP_TWILIO_ACCOUNT_SID`, `WHATSAPP_TWILIO_AUTH_TOKEN`,
  `WHATSAPP_TWILIO_FROM`. Secrets live in the host's env, never the repo.
- **Outbox, not direct sends**: producers enqueue; a worker drains.
  That gives retries with backoff, idempotency (same deadline nudge
  enqueued twice sends once), quiet-hours deferral, STOP-cancels-queued,
  and an audit trail — the same shape as the sync engine's event log.
- **Guardrails in the notification service**, before enqueue: verified
  only, category + channel on, quiet hours respected (urgent deadline
  nudges still wait unless the deadline itself falls inside quiet hours —
  decide explicitly, default to waiting), per-user caps (e.g. new-match
  alerts at most 1/day, everything at most a few/day), dedupe windows.
- **Webhook security**: verify Meta's `X-Hub-Signature-256` HMAC (or
  Twilio's request signature) on every callback; treat inbound text as
  untrusted input; only `STOP`/`START`/`HELP`/verification codes are
  acted on in v1 — no free-form agent over WhatsApp until guardrails
  exist for it.
- **Failure honesty**: provider errors surface in an admin/log view and
  the outbox row, never as a fake "sent" state in the UI. If the number
  gets quality-restricted, sending pauses and Settings copy says so.

## Cost estimates

**Estimates only — verify current pricing with Meta/Twilio at setup time;
rates vary by country, category, and change over time.**

- Meta charges per message (newer model) or per 24-hour conversation
  (older model), by category and recipient country. For US recipients,
  utility messages are on the order of **fractions of a cent to ~1–2¢**;
  marketing is higher, roughly **1–3¢**; authentication similar to
  utility. International numbers (students keeping a home-country
  number) vary widely by country.
- Twilio adds roughly **~0.5¢ per message** (estimate) on top of Meta's
  fee, plus number rental (~$1–2/month, estimate).
- Worked example (estimate): 100 opted-in students × ~8 messages/month
  (4 deadline/status + 4 weekly summaries) = 800 messages → roughly
  **$5–25/month** all-in at the rates above. 1,000 students at the same
  rate → roughly **$50–250/month**. The weekly summary and new-match
  alerts dominate volume; deadline nudges are cheap because they are
  rare and only fire when real.
- Also budget: a dedicated phone number for the business (must not be
  registered on consumer WhatsApp), and time for Meta business
  verification.

## Rollout phases

1. **Now (shipped)**: design doc + preferences UI/API. Opt-in intent is
   recorded as `pending`; nothing sends; copy is honest about it.
2. **Provider setup**: Lleyton completes the checklist below; templates
   submitted and approved; adapter + outbox + webhook built behind
   `WHATSAPP_PROVIDER`, tested against Meta/Twilio test numbers only.
3. **Pilot**: verification flow on; deadline nudges + status alerts only
   (utility, highest value, lowest spam risk); a small opt-in cohort
   (e.g. Grambling ASA pilot); watch quality rating, block rate, STOP
   rate, and whether nudges actually save deadlines.
4. **Expand**: weekly summary, then capped new-match alerts; visa news
   last (highest trust bar). Each category launches only if pilot
   quality metrics stay healthy.
5. **Conversational (maybe)**: free-form replies inside the 24-hour
   window ("what's due this week?") using the existing agent tools —
   only with the same no-invention guardrails as the in-app agent.

## What Lleyton must set up (operator checklist)

Nothing here is code; it is accounts, identity verification, and choices
only the account owner can make:

1. **Meta Business portfolio** at business.facebook.com, with business
   details; complete **business verification** (documents Meta asks for)
   — unverified accounts have low sending limits.
2. **A dedicated phone number** for OfferFlow on WhatsApp. It must be
   able to receive an SMS/voice verification code and must **not** be
   actively registered on the consumer WhatsApp app. A cheap VoIP/second
   line works; do not use a personal number you chat from.
3. **Choose the provider route**: direct Cloud API (create a Meta app,
   add the WhatsApp product, register the number, generate a permanent
   access token) **or** Twilio (create account, enable WhatsApp sender,
   connect/bring the number and WABA).
4. **Submit the message templates** above for approval in each language
   offered at launch; iterate on rejections.
5. **Set the env vars** on the backend host (names in Architecture) and
   point the provider webhook at the backend's webhook URL once it
   exists. Until then, leave them unset — the feature stays honestly off.
6. **Decide the pilot cohort and caps** (who gets invited first, max
   messages/day) before the first real send.

Until step 5 is done and templates are approved, Settings keeps saying
"WhatsApp sending is not live yet" — because it isn't.
