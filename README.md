# OfferFlow

<div align="center">

### From Application to Offer.

An AI-powered career operating system that helps students and early-career professionals manage applications, prepare for interviews, track networking efforts, and optimize their job search journey.

[![CI](https://github.com/Lleyton20/OfferFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/Lleyton20/OfferFlow/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.10+-0f7a45)](backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-backend-0f7a45)](backend/)
[![React](https://img.shields.io/badge/React_19-frontend-0f7a45)](frontend/)

</div>

---

## Overview

The internship and new graduate recruiting process is fragmented.

Students often rely on multiple tools to manage their career development:

- LinkedIn for networking
- Job boards for applications
- Spreadsheets for tracking progress
- LeetCode for interview preparation
- AI tools for resume feedback
- Notes applications for recruiter conversations

OfferFlow centralizes these workflows into a single platform designed to help students stay organized, make informed decisions, and improve their chances of securing internships and full-time opportunities.

---

## Mission

To empower students with a modern, intelligent career management platform that transforms a chaotic job search into a structured and data-driven process.

---

## Problem Statement

A typical student may:

- Submit 100+ applications
- Network with dozens of recruiters
- Prepare for multiple technical interviews
- Manage referral requests
- Track deadlines across different companies

Most students currently manage this information using spreadsheets, notes applications, and disconnected tools.

OfferFlow provides a unified system for managing the entire recruiting pipeline from application to offer.

---

## Core Features

### Automatic Capture (browser extension)

Hit submit on Greenhouse, Lever, Ashby, Workday, LinkedIn, Indeed or a company
careers page and the application is saved to your board, with the role,
location, full job description and any recruiters or hiring managers the posting
lists. Duplicates are detected by job URL and by company and role. See
[extension/README.md](extension/README.md).

### Automatic Application Sync

Your board updates itself as your search moves. Connect Gmail (read-only
OAuth; bodies parsed in memory, never stored) and recruiting mail syncs
automatically — or paste a recruiting email
(confirmation, OA invite, interview invite, offer, rejection) and OfferFlow
parses it deterministically — company, role, stage, deadline — then merges it
into the right application instead of creating a duplicate. CSV/JSON imports
and a sync API (`POST /sync/events`, idempotency keys, personal access token
auth) feed the same engine, so the browser extension, imports, and future
mailbox connectors all share one set of rules: dedupe by job URL or
company + role, gap-fill only (sync never overwrites what you typed), status
moves forward only (a stale event can't drag an application backwards;
Offer/Rejected are terminal), and every event lands in an audit log
(`GET /sync/log`). Design is documented in [docs/sync.md](docs/sync.md);
the Gmail connector (OAuth, not scraping; inert until the operator sets
the Google env vars) in [docs/gmail-sync.md](docs/gmail-sync.md).

Try it without an account or API key:

```bash
cd backend && python scripts/demo_sync_agent.py
```

### In-App Agent

The assistant answers from your actual tracked data through tools —
pipeline summary, deadlines, next actions, follow-up drafts — citing the
real company, role, status, and dates. With an Anthropic key it runs as an
LLM agent calling those same tools; without one (or in demo accounts) a
deterministic agent answers the same questions from the same data. Either
way it never invents an application: ask about a company you aren't
tracking and it says so, then lists what you are tracking.

### Job Discovery & Alerts

Every 6 hours OfferFlow pulls fresh internships, new-grad roles and fellowships
from public sources: SimplifyJobs' community-maintained lists and companies'
own job boards on Greenhouse, Lever and Ashby. Openings are ranked for each user
against their interests, resume skills and application history, and every
recommendation explains why it was picked. A daily email digest sends new
matches (opt-out in settings). Notification preferences (Settings) cover
channels — email, in-app, WhatsApp — categories (deadlines, new matches,
visa news, weekly summary, referral requests), quiet hours, and a private
phone number. WhatsApp is designed but **not sending yet**: opting in
records a pending preference, and the UI says so until a provider,
business number, and approved templates exist
([docs/whatsapp-companion.md](docs/whatsapp-companion.md)).

### Stay Score & Sponsorship Intelligence

Type a company on the landing page — no account needed — and get its Stay
Score: does this company sponsor, in one honest number? Known sponsors with
real USCIS H-1B Employer Data Hub counts score on a log scale with the
counts, fiscal year, and source shown ("1,234 approvals in FY2024 · USCIS");
curated-seed sponsors get a flat, labeled 70; unknown companies get no
score rather than a guess. The same dataset powers the sponsorship badges
and F-1/CPT filter on Discover. Data refresh and methodology:
[docs/stay-score.md](docs/stay-score.md).

### Application Tracking

Track applications throughout the recruiting lifecycle.

- Applied
- Online Assessment
- Recruiter Screen
- Technical Interview
- Final Round
- Offer
- Rejected

Features:

- Company tracking
- Role tracking
- Application deadlines
- Application notes
- Custom status updates

---

### Resume Intelligence

AI-powered resume analysis.

Features:

- Resume scoring
- ATS optimization suggestions
- Keyword matching
- Tailoring suggestions for a specific job description
- Multiple resume drafts, each scored and kept for comparison

---

### Networking CRM

Manage professional relationships and referrals.

Features:

- Recruiter tracking
- Referral tracking
- Conversation history
- Follow-up dates so warm contacts don't go cold

---

### Interview Preparation

Centralized interview preparation tools.

Features:

- Technical interview tracking
- Behavioral question preparation
- Mock interview generation
- Interview performance history

---

### Career Analytics

Measure progress throughout the recruiting process.

Features:

- Application conversion rates
- Interview success metrics
- Offer rates
- Networking effectiveness
- Job search insights

---

## System Architecture

```text
                 ┌─────────────┐
                 │   Frontend  │
                 │   React     │
                 └──────┬──────┘
                        │
                        ▼
                 ┌─────────────┐
                 │   FastAPI   │
                 │   Backend   │
                 └──────┬──────┘
                        │
        ┌───────────────┼───────────────┐
        ▼                               ▼

 ┌─────────────┐               ┌─────────────┐
 │ PostgreSQL  │               │ AI Services │
 │ Database    │               │ LLM APIs    │
 └─────────────┘               └─────────────┘
```

---

## Technology Stack

### Frontend

- React
- TypeScript
- Tailwind CSS
- React Query

### Backend

- FastAPI
- Python
- SQLAlchemy
- Pydantic

### Database

- PostgreSQL

### Infrastructure

- Docker
- GitHub Actions
- Render (backend + Postgres)
- Vercel (frontend)

### AI & Automation

- Anthropic API (optional — AI features degrade gracefully without a key;
  the in-app agent also runs deterministically over your tracked data)

---

## Development Roadmap

### Phase 1 — MVP

Application Tracking System

- Create applications
- Edit applications
- Delete applications
- Status management
- Dashboard view

### Phase 2

Authentication & User Accounts

- User registration
- Login
- Session management
- Protected routes

### Phase 3

Resume Intelligence

- Resume uploads
- AI feedback
- ATS scoring

### Phase 4

Networking CRM

- Recruiter tracking
- Referral management
- Follow-up reminders

### Phase 5

Interview Preparation Suite

- Mock interviews
- Study plans
- Performance tracking

### Phase 6

OfferFlow AI

- Career recommendations
- Job matching
- Personalized recruiting strategies
- AI-powered career assistant

---

## Project Structure

```text
offerflow/

├── frontend/
│   ├── src/
│   ├── public/
│   └── package.json
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── models/
│   │   ├── services/
│   │   ├── schemas/
│   │   └── main.py
│   ├── migrations/
│   ├── scripts/
│   └── tests/
│
├── extension/          # browser extension (automatic capture)
│
├── docs/
│   ├── architecture.md
│   ├── api-design.md
│   ├── deployment.md
│   ├── roadmap.md
│   ├── gmail-sync.md
│   └── sync.md
│
├── render.yaml         # Render Blueprint (backend + Postgres)
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Getting Started

### With Docker (one command)

```bash
docker compose up --build
```

This starts Postgres, the API at `http://localhost:8000` (docs at `/docs`) and
the app at `http://localhost:5173`, with migrations applied automatically. AI
features and password-reset email are optional: copy `.env.example` to `.env`
and uncomment the keys you want to set.

### Without Docker

**Backend** (Python 3.10+)

```bash
cd backend
python3 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                # SQLite by default, no changes needed
alembic upgrade head
uvicorn app.main:app --reload --env-file .env
```

**Frontend** (Node 24)

```bash
cd frontend
npm install
cp .env.example .env                                # points at http://localhost:8000
npm run dev
```

### Quality checks

These are the same checks CI runs on every push and pull request.

| | Backend (`backend/`) | Frontend (`frontend/`) |
|---|---|---|
| Lint | `ruff check .` | `npm run lint` |
| Format | `ruff format --check .` | — |
| Types | `mypy` | `npm run typecheck` |
| Tests | `pytest --cov` | `npm test` |
| Build | — | `npm run build` |

Install the git hooks once with `pre-commit install` (from the repo root, with
the backend venv active) to run linting and formatting before every commit.

### Deploying

See [docs/deployment.md](docs/deployment.md) for the full guide — backend +
Postgres on Render, frontend on Vercel, both deploying straight from this
GitHub repo.

---

## Long-Term Vision

OfferFlow aims to become the operating system for career development by combining:

- Career Management
- Networking
- Recruiting Analytics
- AI Guidance
- Interview Preparation

into a single intelligent platform.

---

## Author

**Lleyton Magama**

Computer Science Student
Grambling State University

GitHub: https://github.com/Lleyton20

---

## Disclaimer

OfferFlow is an independent educational and portfolio project created for learning software engineering, full-stack development, system design, and AI integration principles.

This project is not affiliated with or endorsed by any recruiting platform, university, or employer.
