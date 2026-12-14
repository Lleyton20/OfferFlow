# Deployment

Backend + Postgres on **Render**, frontend on **Vercel** — matches the stack
in the README. Both have free tiers and deploy straight from this GitHub
repo, no CLI needed.

## 1. Backend + database (Render)

1. Go to [render.com](https://render.com) and sign in with GitHub.
2. **New +** → **Blueprint** → select the `OfferFlow` repo. Render will find
   `render.yaml` at the repo root and propose a web service
   (`offerflow-backend`) plus a Postgres database (`offerflow-db`) together.
3. Click **Apply**. Render wires `DATABASE_URL` from the database to the web
   service automatically and generates `JWT_SECRET_KEY` for you.
4. Once it's live, copy the service's public URL (e.g.
   `https://offerflow-backend.onrender.com`) — you'll need it in step 2.
5. Optional: open the service's **Environment** tab and set
   `ANTHROPIC_API_KEY` if you want AI resume feedback, mock interviews,
   resume tailoring, and the career assistant to actually run in production
   (all of them degrade gracefully without it).
6. Optional: also on **Environment**, set `SMTP_HOST`/`SMTP_USER`/
   `SMTP_PASSWORD`/`SMTP_FROM` if you want "forgot password" to actually
   send an email (e.g. Gmail with an **App Password**, not your normal
   password). Without these, reset tokens are still created — there's just
   no way to deliver them to the user.
7. `startCommand` runs `alembic upgrade head` before starting the server —
   every deploy applies any pending schema migration automatically. See
   [architecture.md](architecture.md#database-migrations-alembic) if a
   deploy fails here; it almost always means a new migration wasn't written
   idempotently.

## 2. Frontend (Vercel)

1. Go to [vercel.com](https://vercel.com) and sign in with GitHub.
2. **Add New** → **Project** → import the `OfferFlow` repo.
3. Set **Root Directory** to `frontend` (this is a monorepo — Vercel needs
   to know the app doesn't live at the repo root). Framework preset (Vite)
   is auto-detected.
4. Add an environment variable: `VITE_API_URL` = the Render URL from step 1
   (e.g. `https://offerflow-backend.onrender.com`). Vite bakes this in at
   build time, so it must be set *before* deploying, not after.
5. Deploy. Copy the resulting URL (e.g. `https://offerflow.vercel.app`).

## 3. Connect the two

Back on Render: open the backend service → **Environment** → update both
placeholder values to your actual Vercel URL from step 2:
- `CORS_ORIGINS` — without this, the browser blocks every request from the
  deployed frontend (CORS).
- `FRONTEND_URL` — used to build the link inside password-reset emails; if
  this is wrong, reset emails point at the wrong site.

Save — Render redeploys automatically.

## 4. Verify

Visit the Vercel URL, register an account, and click through
Dashboard → Resumes → Contacts. If login succeeds but every subsequent
request comes back `401`, the cookie isn't making it cross-site — double
check `CORS_ORIGINS` matches the Vercel URL (including `https://`;
spaces and a trailing slash are tolerated) and that the backend's `ENV` var is
`production` (set in `render.yaml`) so the session cookie uses
`SameSite=None; Secure` — see [architecture.md](architecture.md).

## Known limitations of this setup

- **Resume uploads are not durable.** Files are saved to the Render web
  service's local disk (`backend/uploads/`), which is **ephemeral** — every
  redeploy or restart wipes it, even though the database rows referencing
  those files survive. Fine for a demo; before relying on this for real
  files, move to a Render persistent disk (paid) or S3-compatible storage.
- **Free-tier cold starts.** Render's free web services spin down after
  inactivity; the first request after idling can take 30-60 seconds to wake
  back up.
- **Free Postgres expires after 30 days** and is deleted with its data.
  Move the database to Neon (free, no expiry) or back it up before then —
  step-by-step in
  [Database expiry](#database-expiry-dont-lose-the-data-render-free-postgres--neon)
  below.

## Troubleshooting: frontend loads, backend times out

Symptom: the Vercel site returns 200 but hangs on loading dots; requests to
the Render backend time out even after 2 minutes (longer than a free-tier
wake, which is ~50s). That means the backend process is not answering at
all — it is suspended, crashed at startup, or its database is gone. The
frontend now times out after 20s and shows an error with a retry button
instead of spinning forever, but that only surfaces the problem; fix the
backend:

1. Render dashboard → **offerflow-backend** → check the service state.
   If it says **Suspended**, resume it (free services suspend after
   inactivity/billing issues). Then **Manual Deploy → Deploy latest commit**.
2. Open **Logs**. The start command is `alembic upgrade head && uvicorn …`,
   so if migrations fail the server never binds a port and every request
   times out with nothing in the HTTP logs. The usual cause on the free
   tier: **the free Postgres database expires after 30 days** and is
   deleted, so `DATABASE_URL` points at a dead database and Alembic fails
   to connect. Fix: create a new Postgres database (or upgrade the plan),
   set the web service's `DATABASE_URL` to the new connection string,
   redeploy — migrations rebuild the schema (old data is gone unless
   backed up).
3. Check **Environment**: `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`
   (exact Vercel origin), `FRONTEND_URL`, `ENV=production` must be present.
4. Verify: `curl https://<backend>.onrender.com/health` → `{"status":"ok"}`
   (liveness, no DB), then `/health/db` → ok means the database answers;
   503 there with /health ok means the app runs but the DB is unreachable.
5. If the backend URL changed, update `VITE_API_URL` on Vercel and
   redeploy the frontend (Vite bakes it in at build time), and update
   `CORS_ORIGINS`/`FRONTEND_URL` on Render to match.

## Environment variables (complete list)

Every variable the code reads. `render.yaml` provisions the backend ones;
`sync: false` entries must be filled in by hand in the Render dashboard.
`.env.example` (repo root) covers the optional ones for Docker Compose.

### Backend (Render)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DATABASE_URL` | Yes | local SQLite file | Postgres connection string. Wired automatically from `offerflow-db` by the Blueprint; replace it when moving to Neon (below). |
| `JWT_SECRET_KEY` | Yes in prod | insecure dev default | Signs session cookies. Generated by the Blueprint. Rotating it logs everyone out. |
| `JWT_EXPIRE_MINUTES` | No | `10080` (7 days) | Session cookie lifetime. |
| `ENV` | Yes in prod | `development` | Set to `production`: enables `SameSite=None; Secure` cookies, HSTS, and the automatic 6-hour job refresh. |
| `CORS_ORIGINS` | Yes in prod | `http://localhost:5173` | Comma-separated frontend origins allowed to call the API with credentials. Spaces and a trailing slash are tolerated. |
| `FRONTEND_URL` | Yes in prod | `http://localhost:5173` | Base URL for password-reset links and digest emails. |
| `ANTHROPIC_API_KEY` | No | unset | Enables AI resume feedback, tailoring, mock questions, and the LLM assistant. Without it those degrade gracefully (deterministic assistant, "not configured" statuses). |
| `ANTHROPIC_MODEL` | No | `claude-opus-5` | Model used by the AI features. |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM` | No | unset / `587` / unset / unset / falls back to `SMTP_USER` | Password-reset and digest email delivery. Without them reset tokens are created but never sent. Use a Gmail App Password, not your normal password. |
| `CRON_SECRET` | No | unset (endpoints disabled) | Shared secret for the `/internal/...` scheduled-job endpoints (`X-Cron-Secret` header). Generated by the Blueprint. |
| `AUTO_REFRESH_JOBS` | No | on when `ENV=production` | `true`/`false` override for the in-process 6-hour job-board refresh. |
| `JOB_BOARDS` | No | built-in board list | Comma-separated `greenhouse:<slug>`, `lever:<slug>`, `ashby:<slug>` sources for job discovery. |
| `RESUME_UPLOAD_DIR` | No | `uploads/resumes` | Where uploaded resume files are stored (ephemeral on Render — see limitations). |

### Frontend (Vercel)

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `VITE_API_URL` | Yes in prod | `http://localhost:8000` | Backend base URL. Baked in at build time — changing it requires a redeploy. |

## Database expiry: don't lose the data (Render free Postgres → Neon)

Render's **free Postgres expires 30 days after creation** and is then
deleted, data included. There is no grace-period restore once it's gone.
Two ways to avoid the cliff, in order of preference:

### Option A (recommended): move the database to Neon before day 30

[Neon](https://neon.tech)'s free tier is a permanent serverless Postgres
(no 30-day expiry), and OfferFlow only needs a `DATABASE_URL`, so the move
is a data copy plus one env-var change — no code changes.

1. **Back up first, while Render's DB is still alive.** From Render's
   database page copy the *External Database URL*, then locally:
   `pg_dump "<external-url>" -Fc -f offerflow-backup.dump`
   (needs the Postgres client tools; the dump is your insurance either way).
2. Create a free Neon project (region close to the Render service, e.g.
   US East) and copy its connection string. Use the **direct** (non-pooled)
   string for the restore; the app can use either afterwards.
3. Restore into Neon:
   `pg_restore --no-owner --no-privileges -d "<neon-url>" offerflow-backup.dump`
4. On Render → **offerflow-backend** → **Environment**, replace
   `DATABASE_URL` with the Neon connection string (keep `?sslmode=require`
   if Neon includes it). Save — Render redeploys, and
   `alembic upgrade head` runs against Neon (a no-op if the restore is
   current).
5. Verify: `curl https://<backend>.onrender.com/health/db` returns
   `{"status":"ok"}`, then log in on the Vercel site and confirm your
   applications are still there.
6. Once verified, delete the expiring Render database so nothing silently
   points back at it. Keep the `.dump` file somewhere safe.

Starting fresh on Neon (no data worth keeping) is even simpler: skip steps
1 and 3, set `DATABASE_URL` to Neon, redeploy — migrations build the schema
from scratch.

### Option B: stay on Render, beat the clock manually

- Note the database's creation date and set a calendar reminder for
  **day 25** — Render also emails warnings before expiry.
- Before it expires, either upgrade the database to a paid plan (keeps the
  data, removes the expiry) or `pg_dump` it (step 1 above), create a new
  free database, restore, and update `DATABASE_URL`. This resets the
  30-day clock but has to be repeated every month.
- A weekly `pg_dump` to your own machine is the minimum safety net if you
  stay on the free tier: worst case you lose a week, not everything.
