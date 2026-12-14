"""Gmail connector: OAuth connect, incremental sync, disconnect.

Implements the design in docs/sync.md ("Gmail connector") and the operator
setup in docs/gmail-sync.md. The connector is env-gated and fully inert
until ``GOOGLE_CLIENT_ID``, ``GOOGLE_CLIENT_SECRET``,
``GOOGLE_REDIRECT_URI``, and ``TOKEN_ENCRYPTION_KEY`` are all set; every
entry point checks :func:`is_configured` first and the API layer answers
503 "not configured" instead of half-working.

Privacy and safety rules enforced here:

- Scope is ``gmail.readonly`` only — nothing is sent, labeled, or modified.
- Refresh/access tokens are stored Fernet-encrypted
  (``app/services/token_crypto.py``) and fail closed without a key.
  Tokens, authorization codes, subjects, and bodies are never logged.
- Message bodies are fetched, parsed in memory by the same deterministic
  ``email_parser`` the paste flow uses, and discarded. Only the extracted
  company/role/status/deadline reach the database, via the sync engine.
- Only messages the parser recognizes as recruiting events *with an
  identified company* are applied (source ``gmail``, idempotency key
  ``gmail:<message-id>``); everything else is ignored with no log row, so
  history replays and overlapping polls are duplicates, never double-applies.
- Disconnecting revokes the grant at Google (best effort) and deletes the
  stored tokens.
"""

import base64
import binascii
import hmac
import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.gmail import GmailConnection
from app.services import email_parser, sync_service, token_crypto
from app.services.sync_service import SyncEventData

logger = logging.getLogger(__name__)

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"

# Initial / fallback-resync search: a bounded recruiting-keyword window, not
# the whole mailbox. 180 days matches the sync engine's dedupe window.
INITIAL_SEARCH_QUERY = (
    "newer_than:180d -in:sent "
    '(application OR interview OR assessment OR "moving forward" OR offer '
    'OR recruiting OR "thank you for applying")'
)
MAX_MESSAGES_PER_SYNC = 500
_PAGE_SIZE = 100
_MAX_PAGES = 10
# The parser only needs the signal phrases; cap what we feed it so a huge
# marketing email cannot slow a sync down.
_MAX_BODY_CHARS = 50_000

STATE_COOKIE_NAME = "gmail_oauth_state"
_STATE_TTL = timedelta(minutes=10)
_STATE_PURPOSE = "gmail_oauth_state"


class GmailNotConfigured(RuntimeError):
    """The connector's environment variables are not (fully) set."""


class GmailNotConnected(RuntimeError):
    """The user has no Gmail connection."""


class GmailAuthError(RuntimeError):
    """Google rejected the grant (revoked/expired); user must reconnect."""


class GmailApiError(RuntimeError):
    """A Gmail/Google API call failed. Message is safe to show the user."""


@dataclass(frozen=True)
class GmailConfig:
    client_id: str
    client_secret: str
    redirect_uri: str

    @property
    def configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.redirect_uri
            and token_crypto.is_configured()
        )


def get_config() -> GmailConfig:
    """Read configuration fresh from the environment on every call."""
    return GmailConfig(
        client_id=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        redirect_uri=os.getenv("GOOGLE_REDIRECT_URI", "").strip(),
    )


def is_configured() -> bool:
    return get_config().configured


def require_configured() -> GmailConfig:
    config = get_config()
    if not config.configured:
        raise GmailNotConfigured(
            "Gmail sync is not configured on this server "
            "(see docs/gmail-sync.md for the required environment variables)"
        )
    return config


def _make_http_client() -> httpx.Client:
    # trust_env=False: Google API calls must not wander through whatever
    # proxy variables the host happens to export. Tests monkeypatch this
    # factory to return a client backed by httpx.MockTransport.
    return httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), trust_env=False)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------
# OAuth authorization-code flow
# --------------------------------------------------------------------------


def _state_secret() -> str:
    # Same secret that signs session cookies; the purpose claim below keeps
    # state tokens and session tokens from ever being interchangeable.
    return os.getenv("JWT_SECRET_KEY", "dev-secret-change-me-in-production-please-32b")


def build_authorization_url(user_id: int) -> tuple[str, str]:
    """Returns (Google authorization URL, state nonce for the CSRF cookie).

    The ``state`` parameter is a short-lived signed JWT binding the flow to
    this user plus a random nonce; the nonce is also set as an HttpOnly
    cookie by the API layer, and the callback requires both to agree
    (double-submit), so a callback link cannot be replayed into another
    browser or account.
    """
    config = require_configured()
    nonce = secrets.token_urlsafe(32)
    now = _utcnow()
    state = jwt.encode(
        {
            "sub": str(user_id),
            "purpose": _STATE_PURPOSE,
            "nonce": nonce,
            "iat": now,
            "exp": now + _STATE_TTL,
        },
        _state_secret(),
        algorithm="HS256",
    )
    params = {
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": GMAIL_SCOPE,
        # offline + consent: Google only issues a refresh token on the first
        # consent unless prompt=consent forces a fresh grant each connect.
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}", nonce


def validate_state(state: str, cookie_nonce: str | None, user_id: int) -> bool:
    """True only for a fresh state token minted for this user + browser."""
    if not state or not cookie_nonce:
        return False
    try:
        claims = jwt.decode(state, _state_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return False
    if claims.get("purpose") != _STATE_PURPOSE:
        return False
    if claims.get("sub") != str(user_id):
        return False
    nonce = claims.get("nonce")
    return isinstance(nonce, str) and hmac.compare_digest(nonce, cookie_nonce)


def get_connection(db: Session, user_id: int) -> GmailConnection | None:
    return db.scalar(select(GmailConnection).where(GmailConnection.user_id == user_id))


def _exchange_code(config: GmailConfig, code: str) -> dict:
    with _make_http_client() as client:
        try:
            response = client.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": config.client_id,
                    "client_secret": config.client_secret,
                    "redirect_uri": config.redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
        except httpx.HTTPError as exc:
            raise GmailApiError("Could not reach Google to finish connecting.") from exc
    if response.status_code != 200:
        # Never log the response body: it can echo request details.
        logger.warning("Gmail code exchange failed with status %s", response.status_code)
        raise GmailApiError("Google rejected the connection attempt. Please try again.")
    return response.json()


def _api_get(access_token: str, path: str, params: dict | None = None) -> dict:
    with _make_http_client() as client:
        try:
            response = client.get(
                f"{GMAIL_API}{path}",
                params=params,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except httpx.HTTPError as exc:
            raise GmailApiError("Could not reach Gmail. Please try again.") from exc
    if response.status_code == 401:
        raise GmailAuthError("Gmail access was revoked or expired; please reconnect.")
    if response.status_code == 404:
        raise GmailApiError("not_found")
    if response.status_code != 200:
        logger.warning("Gmail API GET %s failed with status %s", path, response.status_code)
        raise GmailApiError("Gmail returned an error. Please try again.")
    return response.json()


def complete_connection(db: Session, user_id: int, code: str) -> GmailConnection:
    """Exchange the authorization code and store the grant (encrypted)."""
    config = require_configured()
    tokens = _exchange_code(config, code)
    access_token = tokens.get("access_token")
    granted_scope = tokens.get("scope", "")
    if not access_token or GMAIL_SCOPE not in granted_scope.split():
        raise GmailApiError("Google did not grant read-only Gmail access.")

    profile = _api_get(access_token, "/profile")
    email_address = profile.get("emailAddress")
    if not email_address:
        raise GmailApiError("Google did not return the account email address.")

    existing = get_connection(db, user_id)
    refresh_token = tokens.get("refresh_token")
    if not refresh_token and existing is None:
        raise GmailApiError(
            "Google did not issue a refresh token; please disconnect OfferFlow "
            "in your Google account settings and connect again."
        )

    expires_in = tokens.get("expires_in")
    expires_at = (
        _utcnow() + timedelta(seconds=int(expires_in)) if isinstance(expires_in, int) else None
    )
    connection = existing or GmailConnection(user_id=user_id)
    connection.email_address = email_address
    if refresh_token:
        # Fail closed: encrypt_token raises without TOKEN_ENCRYPTION_KEY,
        # and require_configured() above already verified it is set.
        connection.encrypted_refresh_token = token_crypto.encrypt_token(refresh_token)
    connection.encrypted_access_token = token_crypto.encrypt_token(access_token)
    connection.access_token_expires_at = expires_at
    connection.scope = granted_scope
    if existing is not None and existing.email_address != email_address:
        # A different mailbox than before: its history cursor and sync
        # bookkeeping belong to the old account.
        connection.history_id = None
        connection.last_synced_at = None
        connection.last_sync_counts = None
        connection.last_sync_error = None
    db.add(connection)
    db.commit()
    db.refresh(connection)
    logger.info("Gmail connected for user %s", user_id)
    return connection


def disconnect(db: Session, user_id: int) -> bool:
    """Revoke at Google (best effort) and delete the stored tokens.

    Works even when the connector env vars have been removed since
    connecting: deletion never depends on configuration. Returns True when
    a connection existed.
    """
    connection = get_connection(db, user_id)
    if connection is None:
        return False
    try:
        refresh_token = token_crypto.decrypt_token(connection.encrypted_refresh_token)
    except (token_crypto.TokenEncryptionNotConfigured, token_crypto.TokenDecryptionError):
        refresh_token = None
    if refresh_token:
        try:
            with _make_http_client() as client:
                client.post(REVOKE_URL, data={"token": refresh_token})
        except httpx.HTTPError:
            # Best effort only: local deletion proceeds regardless, and the
            # user can also revoke in their Google account settings.
            logger.warning("Gmail revoke call failed for user %s; deleting locally", user_id)
    db.delete(connection)
    db.commit()
    logger.info("Gmail disconnected for user %s", user_id)
    return True


# --------------------------------------------------------------------------
# Sync
# --------------------------------------------------------------------------


@dataclass
class GmailSyncSummary:
    messages_seen: int = 0
    ignored: int = 0
    created: int = 0
    updated: int = 0
    merged: int = 0
    noop: int = 0
    blocked: int = 0
    duplicate: int = 0
    # True when this run used the bounded search (first sync, or the stored
    # history cursor had expired) instead of the History API.
    full_resync: bool = False

    def record(self, outcome: str) -> None:
        if outcome in ("created", "updated", "merged", "noop", "blocked", "duplicate"):
            setattr(self, outcome, getattr(self, outcome) + 1)

    def as_dict(self) -> dict:
        return {
            "messages_seen": self.messages_seen,
            "ignored": self.ignored,
            "created": self.created,
            "updated": self.updated,
            "merged": self.merged,
            "noop": self.noop,
            "blocked": self.blocked,
            "duplicate": self.duplicate,
            "full_resync": self.full_resync,
        }


def _fresh_access_token(db: Session, config: GmailConfig, connection: GmailConnection) -> str:
    expires_at = connection.access_token_expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)  # SQLite drops tz
    if (
        connection.encrypted_access_token
        and expires_at is not None
        and expires_at > _utcnow() + timedelta(seconds=60)
    ):
        return token_crypto.decrypt_token(connection.encrypted_access_token)

    refresh_token = token_crypto.decrypt_token(connection.encrypted_refresh_token)
    with _make_http_client() as client:
        try:
            response = client.post(
                TOKEN_URL,
                data={
                    "client_id": config.client_id,
                    "client_secret": config.client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        except httpx.HTTPError as exc:
            raise GmailApiError("Could not reach Google to refresh Gmail access.") from exc
    if response.status_code != 200:
        logger.warning("Gmail token refresh failed with status %s", response.status_code)
        raise GmailAuthError("Gmail access was revoked or expired; please reconnect.")
    tokens = response.json()
    access_token = tokens.get("access_token")
    if not access_token:
        raise GmailAuthError("Gmail access was revoked or expired; please reconnect.")
    expires_in = tokens.get("expires_in")
    connection.encrypted_access_token = token_crypto.encrypt_token(access_token)
    connection.access_token_expires_at = (
        _utcnow() + timedelta(seconds=int(expires_in)) if isinstance(expires_in, int) else None
    )
    db.add(connection)
    db.commit()
    return access_token


class _HtmlToText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def _decode_part(data: str) -> str:
    try:
        padded = data + "=" * (-len(data) % 4)
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", "replace")
    except (binascii.Error, ValueError, UnicodeEncodeError):
        return ""


def _extract_body(payload: dict) -> str:
    """Plain-text body from a Gmail payload tree (in memory only).

    Prefers text/plain parts; falls back to stripped text/html. Attachments
    are never touched.
    """
    plain: list[str] = []
    html: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        body = part.get("body") or {}
        data = body.get("data")
        if data and not part.get("filename"):
            if mime == "text/plain":
                plain.append(_decode_part(data))
            elif mime == "text/html":
                html.append(_decode_part(data))
        for child in part.get("parts") or []:
            walk(child)

    walk(payload)
    if plain:
        return "\n".join(plain)
    if html:
        parser = _HtmlToText()
        parser.feed("\n".join(html))
        return "\n".join(parser.parts)
    return ""


def _header(payload: dict, name: str) -> str:
    for header in payload.get("headers") or []:
        if header.get("name", "").lower() == name.lower():
            return header.get("value", "")
    return ""


def _process_message(
    db: Session, user_id: int, connection: GmailConnection, access_token: str, message_id: str
) -> str:
    """Fetch + parse one message; returns a sync outcome or "ignored".

    The body exists only in this frame: it is parsed, then discarded.
    Nothing about the message (subject, sender, snippet, body) is stored —
    only the parser's extracted fields, via the sync engine.
    """
    try:
        message = _api_get(access_token, f"/messages/{message_id}", {"format": "full"})
    except GmailApiError as exc:
        if str(exc) == "not_found":
            return "ignored"  # deleted between history listing and fetch
        raise
    if "SENT" in (message.get("labelIds") or []):
        return "ignored"

    payload = message.get("payload") or {}
    subject = _header(payload, "Subject")
    sender = _header(payload, "From")
    if connection.email_address.lower() in sender.lower():
        return "ignored"  # mail the user sent themselves
    body = _extract_body(payload)[:_MAX_BODY_CHARS]

    internal_ms = message.get("internalDate")
    message_date = None
    if isinstance(internal_ms, str) and internal_ms.isdigit():
        message_date = datetime.fromtimestamp(int(internal_ms) / 1000, tz=timezone.utc).date()

    parsed = email_parser.parse_email(subject, body, sender, reference_date=message_date)
    # Design rule (docs/sync.md): only a recognized recruiting event with an
    # identified company is applied; other mail is ignored without a log
    # row, and identity is never guessed.
    if parsed.event_type == "other" or not parsed.company:
        return "ignored"

    event = SyncEventData(
        company=parsed.company,
        role=parsed.role,
        status=parsed.status,
        event_type=parsed.event_type,
        source="gmail",
        idempotency_key=f"gmail:{message_id}",
        date_applied=(
            message_date.isoformat()
            if parsed.event_type == "confirmation" and message_date
            else None
        ),
        deadline=parsed.deadline,
        detail=f"parsed from Gmail (confidence {parsed.confidence})",
    )
    return sync_service.apply_sync_event(db, user_id, event).outcome


def _search_message_ids(access_token: str) -> list[str]:
    ids: list[str] = []
    page_token: str | None = None
    for _ in range(_MAX_PAGES):
        params: dict = {"q": INITIAL_SEARCH_QUERY, "maxResults": _PAGE_SIZE}
        if page_token:
            params["pageToken"] = page_token
        page = _api_get(access_token, "/messages", params)
        ids.extend(m["id"] for m in page.get("messages") or [] if m.get("id"))
        page_token = page.get("nextPageToken")
        if not page_token or len(ids) >= MAX_MESSAGES_PER_SYNC:
            break
    return ids[:MAX_MESSAGES_PER_SYNC]


def _history_message_ids(access_token: str, start_history_id: str) -> tuple[list[str], str | None]:
    """New message IDs since the cursor, plus the newest historyId.

    Raises GmailApiError("not_found") when Gmail has expired the cursor —
    the caller falls back to the bounded search.
    """
    ids: list[str] = []
    seen: set[str] = set()
    newest: str | None = None
    page_token: str | None = None
    for _ in range(_MAX_PAGES):
        params: dict = {
            "startHistoryId": start_history_id,
            "historyTypes": "messageAdded",
            "maxResults": 500,
        }
        if page_token:
            params["pageToken"] = page_token
        page = _api_get(access_token, "/history", params)
        if page.get("historyId"):
            newest = str(page["historyId"])
        for record in page.get("history") or []:
            for added in record.get("messagesAdded") or []:
                message_id = (added.get("message") or {}).get("id")
                if message_id and message_id not in seen:
                    seen.add(message_id)
                    ids.append(message_id)
        page_token = page.get("nextPageToken")
        if not page_token or len(ids) >= MAX_MESSAGES_PER_SYNC:
            break
    return ids[:MAX_MESSAGES_PER_SYNC], newest


def sync_connection(db: Session, user_id: int) -> GmailSyncSummary:
    """Run one sync for a connected user and record the outcome on the row.

    The history cursor only advances after every listed message has been
    processed; a mid-sync failure leaves it untouched, and idempotency keys
    make the retry safe.
    """
    config = require_configured()
    connection = get_connection(db, user_id)
    if connection is None:
        raise GmailNotConnected("Gmail is not connected for this account.")

    summary = GmailSyncSummary()
    try:
        access_token = _fresh_access_token(db, config, connection)
        if connection.history_id:
            try:
                message_ids, newest_history_id = _history_message_ids(
                    access_token, connection.history_id
                )
            except GmailApiError as exc:
                if str(exc) != "not_found":
                    raise
                # Cursor expired (Gmail keeps ~a week of history): bounded
                # re-search. Already-applied messages come back duplicate.
                logger.info("Gmail history cursor expired for user %s; full resync", user_id)
                message_ids, newest_history_id = _full_resync_ids(access_token)
                summary.full_resync = True
        else:
            message_ids, newest_history_id = _full_resync_ids(access_token)
            summary.full_resync = True

        for message_id in message_ids:
            summary.messages_seen += 1
            outcome = _process_message(db, user_id, connection, access_token, message_id)
            if outcome == "ignored":
                summary.ignored += 1
            else:
                summary.record(outcome)
    except (GmailAuthError, GmailApiError, token_crypto.TokenDecryptionError) as exc:
        connection.last_sync_error = str(exc)
        db.add(connection)
        db.commit()
        raise

    if newest_history_id:
        connection.history_id = newest_history_id
    connection.last_synced_at = _utcnow()
    connection.last_sync_counts = summary.as_dict()
    connection.last_sync_error = None
    db.add(connection)
    db.commit()
    logger.info(
        "Gmail sync for user %s: seen=%s ignored=%s created=%s updated=%s duplicate=%s",
        user_id,
        summary.messages_seen,
        summary.ignored,
        summary.created,
        summary.updated,
        summary.duplicate,
    )
    return summary


def _full_resync_ids(access_token: str) -> tuple[list[str], str | None]:
    """Bounded search ids + a history cursor captured *before* searching,
    so mail arriving during the scan is picked up by the next history poll
    (and deduped by idempotency key if it was also in the search results).
    """
    profile = _api_get(access_token, "/profile")
    history_id = str(profile["historyId"]) if profile.get("historyId") else None
    return _search_message_ids(access_token), history_id


@dataclass
class SyncAllSummary:
    connections: int = 0
    synced: int = 0
    failed: int = 0
    counts: dict = field(default_factory=dict)


def sync_all_connections(db: Session) -> SyncAllSummary:
    """Scheduler entry point: sync every connected user, isolating failures.

    One user's revoked grant or Gmail error never blocks the others. When
    the connector is not configured this is a no-op summary, so the cron
    hook is safe to enable before the Google Cloud setup exists.
    """
    result = SyncAllSummary()
    if not is_configured():
        return result
    user_ids = list(db.scalars(select(GmailConnection.user_id)))
    result.connections = len(user_ids)
    totals = GmailSyncSummary()
    for user_id in user_ids:
        try:
            summary = sync_connection(db, user_id)
        except Exception:  # noqa: BLE001 - isolate per-user failures
            db.rollback()
            result.failed += 1
            logger.exception("Gmail sync failed for user %s", user_id)
            continue
        result.synced += 1
        for key in (
            "messages_seen",
            "ignored",
            "created",
            "updated",
            "merged",
            "noop",
            "blocked",
            "duplicate",
        ):
            setattr(totals, key, getattr(totals, key) + getattr(summary, key))
    result.counts = totals.as_dict()
    return result
