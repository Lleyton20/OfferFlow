# WhatsApp companion — going live

The code is real and shipped: Cloud API sending (template messages), the
inbound webhook (opt-in verification + STOP opt-out), the daily digest
and Flow-approval alerts, and cron endpoints to run them
(`POST /internal/whatsapp/digests`, `POST /internal/whatsapp/flow-alerts`,
already added to the scheduled-jobs workflow). What it does **not** have
yet is a Meta app and a business number — those belong to the account
owner (Lleyton) because Meta requires the business owner's own identity
and payment method. Until the env vars below are set, the API honestly
reports `whatsapp_sending_live: false` and sends nothing.

## What Lleyton must do (Meta side, ~30–45 min)

1. **Create a Meta app**
   - Go to https://developers.facebook.com/apps → *Create App* → type
     **Business** → name it `OfferFlow`.
2. **Add the WhatsApp product**
   - In the app dashboard: *Add product* → **WhatsApp** → *Set up*.
   - This creates a WhatsApp Business Account (WABA) and a free **test
     phone number** (e.g. +1 555-xxx-xxxx) that can message up to 5
     recipient numbers you add — enough for the pilot.
3. **Add your own phone as a recipient** (test phase)
   - WhatsApp → *API Setup* → *Send and receive messages* → add your
     number and confirm the code Meta sends you.
4. **Copy the credentials** from WhatsApp → *API Setup*:
   - **Temporary access token** (24h — for first tests only),
   - **Phone number ID** (not the number itself).
   - For production, create a **permanent token**: Meta Business
     Settings → *Users* → *System Users* → add an admin system user →
     *Add Assets* → Apps → OfferFlow → *Generate token* with
     `whatsapp_business_messaging` permission.
5. **Set the Render env vars** on `offerflow-backend` (all are already
   declared `sync: false` in render.yaml):
   - `WHATSAPP_TOKEN` — the token from step 4
   - `WHATSAPP_PHONE_NUMBER_ID` — the phone number ID from step 4
   - `WHATSAPP_VERIFY_TOKEN` — any secret string you invent; you will
     paste the same value into Meta's webhook form in step 6
   - `WHATSAPP_APP_SECRET` — App dashboard → *Settings* → *Basic* →
     *App Secret*. Required before real traffic: the webhook rejects
     unsigned payloads once it is set.
   - Save → Render redeploys. Check `GET /whatsapp/status` while signed
     in: `sending_live` should now be `true`.
6. **Point the webhook at OfferFlow**
   - WhatsApp → *Configuration* → *Webhook* → *Edit*:
     - Callback URL: `https://offerflow-backend-u0eq.onrender.com/whatsapp/webhook`
     - Verify token: the same `WHATSAPP_VERIFY_TOKEN` from step 5
   - *Manage* subscriptions → check **messages**.
7. **Create the three message templates** (WhatsApp → *Message
   templates* → *Create*). Utility category, language `en_US`. Names
   must match exactly (or override via the `WHATSAPP_TEMPLATE_*` env
   vars):
   - `offerflow_opt_in` — body: `Hi {{1}}, you asked OfferFlow to reach
     you on WhatsApp about deadlines and new roles. Reply YES to
     confirm, or ignore this message to stay email-only.`
   - `offerflow_daily_digest` — body: `Hi {{1}}, you have {{2}} new
     F-1-open matches today. Top pick: {{3}}. See them all: {{4}}`
   - `offerflow_flow_alert` — body: `Hi {{1}}, Flow prepared {{2}}
     roles for your approval. Review and approve here: {{3}} — Flow
     never submits without you.`
   - Templates need Meta approval (usually minutes for utility
     templates with no marketing language).
8. **Test end to end**: in OfferFlow → Settings → Notifications, enable
   WhatsApp with your number → you receive the opt-in template → reply
   **YES** → your status flips to *verified* → the next digest/alert run
   can reach you. Reply **STOP** at any time to opt out instantly.
9. **Before inviting other students**: register a real business phone
   number (WhatsApp → *API Setup* → *Add phone number*) and finish
   business verification in Meta Business Settings; the free test number
   only messages 5 pre-added recipients and is not for production.

## How it runs once configured

- **Daily digest**: the existing 14:00 UTC scheduled job now also calls
  `/internal/whatsapp/digests` — verified users with the new-matches
  category on get the same picks as the email digest, as a template.
- **Flow alerts**: the 6-hour refresh job also calls
  `/internal/whatsapp/flow-alerts` — verified users with a non-empty
  approval queue get one alert per run at most.
- **Opt-outs are instant and total**: STOP disables the channel in the
  database; no further sends check only the template, they check the
  preference row every time.
