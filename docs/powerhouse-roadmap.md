# OfferFlow Powerhouse Roadmap

The full vision: one operating system for a student's entire path from first
application to signed offer — built for the students the big tools ignore,
international students first. Status key: **Built** = live in code, **Building**
= in progress now, **Queued** = designed, not started. Honest status only;
nothing here is claimed before it ships.

## Core pipeline

| Feature | Status | Notes |
|---|---|---|
| Application board + statuses + deadlines | Built | Deadline radar on dashboard |
| Browser extension auto-capture | Built | Greenhouse/Lever/Ashby/Workday/LinkedIn/Indeed |
| Auto-sync engine (email/import/API) | Built | Dedupe, forward-only transitions, audit log |
| Gmail sync (OAuth, readonly) | Queued | Designed in docs/sync.md; no scraping |
| Extension autofill | Queued | After capture reliability; user-reviewed fill only |
| Job discovery + ranked recommendations | Built | SimplifyJobs + Greenhouse/Lever/Ashby boards |
| Sponsorship intelligence (badges + F-1 filter) | Building | Posting classifier + H-1B employer seed + USCIS import |
| Live Openings feed (minute-level checks, SSE) | Building | Honest "checked every minute" copy |
| Alert rules (track + F-1-open + keywords) | Building | In-app + email digest; WhatsApp future |
| Daily/weekly email digest | Built | Opt-out in settings |

## Intelligence

| Feature | Status | Notes |
|---|---|---|
| Visa/policy news feed (Federal Register + official sources) | Building | Extractive summaries, who-affected tags, DSO disclaimer |
| Scholarships / fellowships / hackathons feed | Building | Curated seed, eligibility tags, F-1/HBCU/track filters |
| Immigration guides (CPT checklist, SSN, taxes, DSO directory) | Queued | Dates-not-documents; never store document numbers |
| Internship housing / relocation guides | Queued | City guides tied to offer location |
| Salary data + offer comparison + Stay Score | Queued | Public salary sources, sponsorship-aware scoring |
| Negotiation coach | Queued | Agent-drafted, user-approved scripts |

## Preparation

| Feature | Status | Notes |
|---|---|---|
| Interview prep + question generation | Built | AI with deterministic fallback |
| Prep hub: OA patterns by track | Building | Curated patterns + practice links |
| STAR story bank | Building | CRUD stories mapped to competencies |
| AI mock interviews | Queued | Voice later; text mock first |
| Resume intelligence + ATS scoring | Built | Explainable score |
| Resume tailor + cover letter studio | Queued | Per-posting tailoring, user-approved output |
| Portfolio / LinkedIn optimizer | Queued | Checklist + agent review |

## Ecosystem

| Feature | Status | Notes |
|---|---|---|
| Roadmaps (SWE/DS/ML/Security/Product/F-1) | Building | Per-user progress checkboxes |
| Community & programs directory | Building | CodePath, ColorStack, NSBE, MLH, AfroTech, … |
| Mentorship hub (opt-in profiles + requests) | Building | No fake mentors; honest empty state |
| Referral / alumni finder | Queued | Contacts CRM is the foundation |
| Cohort apply rooms | Queued | Apply-together sessions per campus/org |
| Outcomes wall | Queued | Opt-in, anonymized by default |
| Campus chapters | Queued | Grambling first, then HBCU chapters |

## Platform

| Feature | Status | Notes |
|---|---|---|
| AI agent with tools over user data | Built | Guardrailed; never invents records |
| PWA / mobile | Queued | Installable, offline board view |
| WhatsApp companion | Building | Design + notification preferences shipped (docs/whatsapp-companion.md); sending not live — no provider/number/templates yet, opt-in stays pending |
| Peer benchmarks + streaks | Queued | Opt-in, privacy-preserving aggregates |
| Durable database (Neon migration) | Queued | Before free Render Postgres expires 2027-01-13 |

## Principles

- Free core forever for students; premium AI later, never data-selling.
- Dates, not documents: no passport/SEVIS/document numbers, ever.
- The agent cites the user's real records or says it doesn't know.
- Sponsorship honesty: badges show evidence; always verify on the posting.
- Not legal advice: immigration content points to DSO/attorney.
