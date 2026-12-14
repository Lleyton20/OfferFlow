# Gmail sync connector

OfferFlow can read a connected Gmail account for recruiting mail —
confirmations, assessments, interview invites, offers, rejections — and
feed what it finds through the same sync engine as pasted email and CSV
imports (see [sync.md](sync.md)). The connector is **env-gated and fully
inert** until an operator completes the Google Cloud setup below: without
the environment variables the Sync page shows "Not configured", the
connect/sync endpoints answer `503`, and nothing else in OfferFlow changes.

## How it works

- **Auth**: Google OAuth 2.0 authorization-code flow, scope
  `https://www.googleapis.com/auth/gmail.readonly` only. OfferFlow can
  never send, label, or delete mail. The `state` parameter is a signed,
  short-lived token bound to the user plus an HttpOnly nonce cookie
  (double-submit CSRF check on the callback).
- **Tokens**: refresh/access tokens are stored Fernet-encrypted
  (`TOKEN_ENCRYPTION_KEY`). Without a valid key the connector refuses to
  store anything — there is no plaintext fallback. Tokens, authorization
  codes, subjects, and bodies are never logged.
- **Sync**: the first sync (and any resync) runs a bounded search —
  `newer_than:180d` with recruiting keywords, at most 500 messages. After
  that, the Gmail **History API** (`users.history.list` from a stored
  `historyId`) delivers only new message IDs. If Gmail has expired the
  stored cursor (it returns 404, roughly after a week without syncing),
  the connector falls back to the bounded search; idempotency keys
  (`gmail:<message-id>`) make that replay safe — already-applied messages
  come back as `duplicate`, never double-applied.
- **Processing**: each candidate message is fetched, parsed in memory by
  the deterministic `email_parser`, and discarded. Bodies and subjects are
  **never stored**; the sync log keeps only the extracted
  company/role/status/outcome. Only mail the parser recognizes as a
  recruiting event *with an identified company* is applied (source
  `gmail`); everything else is ignored with no log row.
- **Disconnect**: revokes the grant at Google (best effort) and deletes
  the stored tokens. It works even if the operator has since removed the
  configuration.
- **Scheduling**: `POST /internal/gmail/sync` (cron-secret protected, like
  the other scheduled jobs) syncs every connected account with per-user
  failure isolation, and is a no-op when unconfigured. The
  `scheduled-jobs.yml` workflow calls it alongside the 6-hourly job
  refresh. By hand: `python -m app.tasks gmail-sync`. Users can also press
  **Sync now** on the Sync page at any time.

Endpoints (session cookie or personal access token, like the rest of
`/sync`):

| Route | Purpose |
| --- | --- |
| `GET /sync/gmail/status` | configured? connected? email, last sync, last counts |
| `GET /sync/gmail/connect` | returns Google's authorization URL (503 if unconfigured) |
| `GET /sync/gmail/callback` | OAuth redirect target; bounces back to `{FRONTEND_URL}/sync?gmail=connected\|cancelled\|error` |
| `POST /sync/gmail/sync` | manual sync now (503 unconfigured, 409 not connected) |
| `DELETE /sync/gmail/connection` | revoke + delete stored tokens |
| `POST /internal/gmail/sync` | cron: sync all connected accounts |

## Operator setup (Google Cloud)

You need a Google account and about ten minutes. Until the app passes
Google's verification (below), only **test users** you explicitly add can
connect — which is exactly right for trying it on your own account first.

1. **Create a project** at <https://console.cloud.google.com> (top bar →
   project picker → New project), e.g. `offerflow`.
2. **Enable the Gmail API**: APIs & Services → Library → search "Gmail
   API" → Enable.
3. **OAuth consent screen**: APIs & Services → OAuth consent screen.
   - User type: **External**. Fill in app name (OfferFlow), support email,
     and developer contact email.
   - **Scopes**: add only `.../auth/gmail.readonly`. This is a
     **restricted scope** (see verification below) — do not add any other
     Gmail scope; the connector neither needs nor requests one.
   - **Test users**: add every Google account that should be able to
     connect while the app is unverified (start with your own). Test
     users see an "unverified app" warning and can proceed via
     Advanced → Go to OfferFlow. Note: refresh tokens issued to test
     users of an unverified app **expire after 7 days**, so expect to
     reconnect weekly until verification is done. The Sync page surfaces
     this as a "please reconnect" error.
4. **OAuth client**: APIs & Services → Credentials → Create credentials →
   OAuth client ID → **Web application**.
   - **Authorized redirect URIs** — add the backend callback for every
     environment. It must match `GOOGLE_REDIRECT_URI` **exactly**
     (scheme, host, path, no trailing slash):
     - Production (Render backend): `https://<your-backend>.onrender.com/sync/gmail/callback`
     - Local: `http://localhost:8000/sync/gmail/callback`
   - The frontend domain (Vercel) is **not** a redirect URI — Google
     redirects to the backend, which then bounces the browser to
     `{FRONTEND_URL}/sync`. Make sure `FRONTEND_URL` on the backend is
     your Vercel URL (e.g. `https://offerflow.vercel.app`) and
     `CORS_ORIGINS` includes it, as for the rest of the app.
   - Copy the **Client ID** and **Client secret**.
5. **Generate the token encryption key** (keep it somewhere safe; losing
   it means every connected user must reconnect, and rotating it
   invalidates stored tokens the same way):

   ```sh
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

6. **Set the environment variables** on the backend (Render dashboard →
   Environment; locally in `backend/.env`):

   | Variable | Value |
   | --- | --- |
   | `GOOGLE_CLIENT_ID` | OAuth client ID from step 4 |
   | `GOOGLE_CLIENT_SECRET` | OAuth client secret from step 4 |
   | `GOOGLE_REDIRECT_URI` | exact callback URL from step 4 |
   | `TOKEN_ENCRYPTION_KEY` | Fernet key from step 5 |

   All four are required; missing any one leaves the connector inert.
   Redeploy/restart, open the Sync page, and the Gmail card should offer
   **Connect Gmail** instead of "Not configured".
7. **Connect and sync**: connect with a test-user Google account, then
   press **Sync now**. The first sync scans 180 days of recruiting mail;
   check the counts on the card and the audit trail in Sync activity.

## Verification and the restricted-scope (CASA) process

`gmail.readonly` is one of Google's **restricted scopes**. Before the
general public (anyone beyond your test users) can connect without the
unverified-app warning and 7-day token expiry, the app must pass:

1. **OAuth verification** — brand/domain verification, a public privacy
   policy and homepage on a domain you own, a demo video showing the
   scope in use, and a written justification for why read-only Gmail
   access is needed (detecting recruiting status emails to update the
   user's own application tracker; bodies parsed in memory, never
   stored).
2. **CASA security assessment** — restricted scopes that access Gmail
   data additionally require an annual **CASA** (Cloud Application
   Security Assessment, Tier 2 for most apps) by a Google-approved
   assessor, at the developer's expense. Budget real time and money for
   this; it is the main cost of offering Gmail sync publicly.

Practical path: run in **test-users mode** for yourself and a small
pilot (up to 100 test users), and start verification + CASA only when
Gmail sync is ready to be a public feature. Nothing in the code changes
between the two modes — it is purely Google-side approval. Google's
current requirements: <https://support.google.com/cloud/answer/9110914>
(restricted scopes) and
<https://support.google.com/cloud/answer/13463073> (CASA).

## Privacy summary (what to tell users)

- Read-only: OfferFlow cannot send, label, modify, or delete mail.
- Only recruiting-looking mail is processed; everything else is ignored.
- Bodies/subjects are read in memory and discarded — never stored, never
  logged. The sync log shows only company/role/status/outcome.
- Tokens are encrypted at rest; disconnecting revokes access at Google
  and deletes them.
