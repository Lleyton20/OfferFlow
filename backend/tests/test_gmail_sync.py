"""Gmail connector tests: OAuth state, encrypted tokens, History API sync.

All Google HTTP is mocked with httpx.MockTransport — no network, no real
credentials. The fake below records every request so tests can assert what
was (and was not) sent, and the database is inspected directly to prove
bodies and plaintext tokens are never persisted.
"""

import base64
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.gmail import GmailConnection
from app.models.sync import SyncEvent
from app.services import gmail_service, token_crypto

FERNET_KEY = Fernet.generate_key().decode()
BODY_MARKER = "SECRET-BODY-MARKER-7f3a9"

CONFIRMATION = {
    "subject": "Your application to Stripe",
    "body": (
        "Thank you for applying for the Software Engineer Intern position at Stripe. "
        f"We have received your application and it is under review. {BODY_MARKER}"
    ),
    "from": "Stripe Recruiting <no-reply@greenhouse.io>",
}
OA_INVITE = {
    "subject": "Next steps: online assessment",
    "body": (
        "Please complete the online assessment for the Software Engineering "
        "Intern role at Datadog by January 15, 2027."
    ),
    "from": "Datadog Recruiting <recruiting@datadoghq.com>",
}
NEWSLETTER = {
    "subject": "50% off everything",
    "body": "Our winter sale ends soon. Shop by January 15 and save big on shoes.",
    "from": "deals@shoestore.example.com",
}
# Recognized as a confirmation but no company anywhere (ATS sender): the
# connector must ignore it rather than guess an identity.
NO_COMPANY = {
    "subject": "Application received",
    "body": "Thanks for applying! Your application has been submitted.",
    "from": "no-reply@greenhouse.io",
}


def _gmail_message(message_id: str, email: dict, internal_date: str = "1765000000000") -> dict:
    encoded = base64.urlsafe_b64encode(email["body"].encode()).decode().rstrip("=")
    return {
        "id": message_id,
        "threadId": f"thread-{message_id}",
        "labelIds": ["INBOX"],
        "snippet": email["body"][:80],
        "internalDate": internal_date,
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "Subject", "value": email["subject"]},
                {"name": "From", "value": email["from"]},
            ],
            "body": {"data": encoded},
        },
    }


class FakeGoogle:
    """Routes the Google endpoints the connector calls; records requests."""

    def __init__(self) -> None:
        self.messages: dict[str, dict] = {}
        self.search_ids: list[str] = []
        self.history_ids: list[str] = []
        self.history_id = "1000"
        self.history_expired = False
        self.refresh_fails = False
        self.requests: list[httpx.Request] = []
        self.revoked_tokens: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url)
        if url.startswith(gmail_service.TOKEN_URL):
            form = parse_qs(request.content.decode())
            if form.get("grant_type") == ["refresh_token"]:
                if self.refresh_fails:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(
                    200, json={"access_token": "access-token-2", "expires_in": 3600}
                )
            assert form.get("grant_type") == ["authorization_code"]
            return httpx.Response(
                200,
                json={
                    "access_token": "access-token-1",
                    "refresh_token": "refresh-token-1",
                    "expires_in": 3600,
                    "scope": gmail_service.GMAIL_SCOPE,
                    "token_type": "Bearer",
                },
            )
        if url.startswith(gmail_service.REVOKE_URL):
            self.revoked_tokens.append(parse_qs(request.content.decode())["token"][0])
            return httpx.Response(200, json={})
        if url.endswith("/profile"):
            return httpx.Response(
                200, json={"emailAddress": "student@gmail.com", "historyId": self.history_id}
            )
        if "/history" in url:
            if self.history_expired:
                return httpx.Response(404, json={"error": {"message": "history expired"}})
            return httpx.Response(
                200,
                json={
                    "historyId": "2000",
                    "history": [
                        {
                            "id": "1500",
                            "messagesAdded": [{"message": {"id": mid}} for mid in self.history_ids],
                        }
                    ],
                },
            )
        if url.rstrip("/").endswith("/messages") or "/messages?" in url:
            return httpx.Response(200, json={"messages": [{"id": mid} for mid in self.search_ids]})
        if "/messages/" in url:
            message_id = url.split("/messages/")[1].split("?")[0]
            if message_id not in self.messages:
                return httpx.Response(404, json={"error": {"message": "not found"}})
            return httpx.Response(200, json=self.messages[message_id])
        raise AssertionError(f"unexpected Google request: {request.method} {url}")


@pytest.fixture()
def db_session(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path}/gmail.db", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def client(db_session):
    def override_get_db():
        db = db_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        test_client.post(
            "/auth/register",
            json={
                "email": "student@example.com",
                "password": "password123",
                "full_name": "Test User",
                "birthday": "2000-01-01",
            },
        )
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def fake_google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(
        gmail_service,
        "_make_http_client",
        lambda: httpx.Client(transport=httpx.MockTransport(fake.handler)),
    )
    return fake


@pytest.fixture()
def configured(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/sync/gmail/callback")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", FERNET_KEY)


@pytest.fixture()
def unconfigured(monkeypatch):
    for var in (
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GOOGLE_REDIRECT_URI",
        "TOKEN_ENCRYPTION_KEY",
    ):
        monkeypatch.delenv(var, raising=False)


def connect(client) -> None:
    """Run the connect + callback round trip against the fake."""
    response = client.get("/sync/gmail/connect")
    assert response.status_code == 200
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    callback = client.get(
        "/sync/gmail/callback",
        params={"code": "auth-code-1", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    assert callback.headers["location"].endswith("/sync?gmail=connected")


# --- env gating -------------------------------------------------------------


def test_not_configured_is_inert(client, unconfigured, monkeypatch):
    status = client.get("/sync/gmail/status")
    assert status.status_code == 200
    assert status.json() == {
        "configured": False,
        "connected": False,
        "email_address": None,
        "last_synced_at": None,
        "last_sync_counts": None,
        "last_sync_error": None,
    }
    assert client.get("/sync/gmail/connect").status_code == 503
    assert client.post("/sync/gmail/sync").status_code == 503
    callback = client.get(
        "/sync/gmail/callback", params={"code": "x", "state": "y"}, follow_redirects=False
    )
    assert callback.status_code == 503
    # Disconnect still works (nothing to delete) so tokens can always be removed.
    assert client.delete("/sync/gmail/connection").json() == {"disconnected": False}
    # The scheduler hook is a no-op summary, safe to run before setup exists.
    monkeypatch.setenv("CRON_SECRET", "cron-secret")
    internal = client.post("/internal/gmail/sync", headers={"X-Cron-Secret": "cron-secret"})
    assert internal.status_code == 200
    assert internal.json()["connections"] == 0


def test_missing_encryption_key_means_not_configured(client, configured, monkeypatch):
    monkeypatch.delenv("TOKEN_ENCRYPTION_KEY")
    assert client.get("/sync/gmail/status").json()["configured"] is False
    assert client.get("/sync/gmail/connect").status_code == 503


def test_gmail_endpoints_require_auth(client, configured):
    client.cookies.clear()
    assert client.get("/sync/gmail/status").status_code == 401
    assert client.get("/sync/gmail/connect").status_code == 401
    assert client.post("/sync/gmail/sync").status_code == 401
    assert client.delete("/sync/gmail/connection").status_code == 401


# --- token crypto -----------------------------------------------------------


def test_token_encryption_roundtrip(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", FERNET_KEY)
    ciphertext = token_crypto.encrypt_token("refresh-token-1")
    assert ciphertext != "refresh-token-1"
    assert "refresh-token-1" not in ciphertext
    assert token_crypto.decrypt_token(ciphertext) == "refresh-token-1"


def test_token_encryption_fails_closed_without_key(monkeypatch):
    monkeypatch.delenv("TOKEN_ENCRYPTION_KEY", raising=False)
    with pytest.raises(token_crypto.TokenEncryptionNotConfigured):
        token_crypto.encrypt_token("refresh-token-1")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(token_crypto.TokenEncryptionNotConfigured):
        token_crypto.encrypt_token("refresh-token-1")


def test_token_decryption_with_wrong_key_raises(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", FERNET_KEY)
    ciphertext = token_crypto.encrypt_token("refresh-token-1")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    with pytest.raises(token_crypto.TokenDecryptionError):
        token_crypto.decrypt_token(ciphertext)


# --- OAuth flow -------------------------------------------------------------


def test_connect_url_requests_readonly_scope_only(client, configured, fake_google):
    response = client.get("/sync/gmail/connect")
    assert response.status_code == 200
    url = urlparse(response.json()["authorization_url"])
    assert url.netloc == "accounts.google.com"
    params = parse_qs(url.query)
    assert params["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert params["access_type"] == ["offline"]
    assert params["prompt"] == ["consent"]
    assert params["response_type"] == ["code"]
    assert params["redirect_uri"] == ["http://localhost:8000/sync/gmail/callback"]
    assert params["state"]
    # The CSRF nonce cookie is HttpOnly and scoped to the gmail routes.
    assert "gmail_oauth_state=" in response.headers["set-cookie"]
    assert "httponly" in response.headers["set-cookie"].lower()


def test_callback_stores_encrypted_tokens(client, configured, fake_google, db_session):
    connect(client)
    status = client.get("/sync/gmail/status").json()
    assert status["configured"] is True
    assert status["connected"] is True
    assert status["email_address"] == "student@gmail.com"
    assert "refresh-token-1" not in str(status)

    with db_session() as db:
        connection = db.scalar(select(GmailConnection))
        assert connection is not None
        assert connection.encrypted_refresh_token != "refresh-token-1"
        assert "refresh-token-1" not in connection.encrypted_refresh_token
        assert token_crypto.decrypt_token(connection.encrypted_refresh_token) == "refresh-token-1"
        assert token_crypto.decrypt_token(connection.encrypted_access_token) == "access-token-1"
        assert connection.scope == gmail_service.GMAIL_SCOPE
        assert connection.history_id is None  # set by the first sync


def test_callback_rejects_tampered_state(client, configured, fake_google, db_session):
    client.get("/sync/gmail/connect")
    callback = client.get(
        "/sync/gmail/callback",
        params={"code": "auth-code-1", "state": "tampered"},
        follow_redirects=False,
    )
    assert callback.status_code == 303
    assert callback.headers["location"].endswith("/sync?gmail=error")
    with db_session() as db:
        assert db.scalar(select(GmailConnection)) is None


def test_callback_rejects_missing_state_cookie(client, configured, fake_google, db_session):
    response = client.get("/sync/gmail/connect")
    state = parse_qs(urlparse(response.json()["authorization_url"]).query)["state"][0]
    client.cookies.delete("gmail_oauth_state")
    callback = client.get(
        "/sync/gmail/callback",
        params={"code": "auth-code-1", "state": state},
        follow_redirects=False,
    )
    assert callback.headers["location"].endswith("/sync?gmail=error")
    with db_session() as db:
        assert db.scalar(select(GmailConnection)) is None


def test_callback_rejects_state_minted_for_another_user(
    client, configured, fake_google, db_session
):
    # A valid signed state, but bound to a different user than the session.
    _, nonce = gmail_service.build_authorization_url(999)
    url, _ = gmail_service.build_authorization_url(999)
    state = parse_qs(urlparse(url).query)["state"][0]
    client.cookies.set("gmail_oauth_state", nonce, domain="testserver")
    callback = client.get(
        "/sync/gmail/callback",
        params={"code": "auth-code-1", "state": state},
        follow_redirects=False,
    )
    assert callback.headers["location"].endswith("/sync?gmail=error")
    with db_session() as db:
        assert db.scalar(select(GmailConnection)) is None


def test_callback_user_declined_redirects_cancelled(client, configured, fake_google):
    client.get("/sync/gmail/connect")
    callback = client.get(
        "/sync/gmail/callback", params={"error": "access_denied"}, follow_redirects=False
    )
    assert callback.headers["location"].endswith("/sync?gmail=cancelled")
    assert client.get("/sync/gmail/status").json()["connected"] is False


# --- sync -------------------------------------------------------------------


def test_first_sync_searches_window_and_applies_recruiting_mail(
    client, configured, fake_google, db_session
):
    fake_google.messages = {
        "m1": _gmail_message("m1", CONFIRMATION),
        "m2": _gmail_message("m2", OA_INVITE),
        "m3": _gmail_message("m3", NEWSLETTER),
        "m4": _gmail_message("m4", NO_COMPANY),
    }
    fake_google.search_ids = ["m1", "m2", "m3", "m4"]
    connect(client)

    response = client.post("/sync/gmail/sync")
    assert response.status_code == 200
    counts = response.json()["counts"]
    assert counts["messages_seen"] == 4
    assert counts["created"] == 2
    assert counts["ignored"] == 2  # newsletter + no-company confirmation
    assert counts["full_resync"] is True

    applications = client.get("/applications").json()
    by_company = {a["company"]: a for a in applications}
    assert by_company["Stripe"]["status"] == "Applied"
    assert by_company["Stripe"]["source"] == "gmail"
    assert by_company["Datadog"]["status"] == "Online Assessment"
    assert by_company["Datadog"]["deadline"] == "2027-01-15"

    status = client.get("/sync/gmail/status").json()
    assert status["last_synced_at"] is not None
    assert status["last_sync_counts"]["created"] == 2
    assert status["last_sync_error"] is None

    with db_session() as db:
        connection = db.scalar(select(GmailConnection))
        assert connection.history_id == "1000"  # cursor captured before search
        events = list(db.scalars(select(SyncEvent)))
        assert {e.idempotency_key for e in events} == {"gmail:m1", "gmail:m2"}
        # Bodies (and subjects) are parsed in memory and never persisted.
        for event in events:
            assert BODY_MARKER not in (event.detail or "")
            assert BODY_MARKER not in (event.company or "")
    assert BODY_MARKER not in str(applications)
    assert BODY_MARKER not in str(client.get("/sync/log").json())


def test_history_sync_is_idempotent(client, configured, fake_google, db_session):
    fake_google.messages = {"m1": _gmail_message("m1", CONFIRMATION)}
    fake_google.search_ids = ["m1"]
    connect(client)
    assert client.post("/sync/gmail/sync").json()["counts"]["created"] == 1

    # The same message arrives again via the History API (overlap/replay):
    # the gmail:<id> idempotency key makes it a duplicate, not a re-apply.
    fake_google.history_ids = ["m1"]
    counts = client.post("/sync/gmail/sync").json()["counts"]
    assert counts["messages_seen"] == 1
    assert counts["duplicate"] == 1
    assert counts["created"] == 0
    assert counts["full_resync"] is False
    assert len(client.get("/applications").json()) == 1
    with db_session() as db:
        assert db.scalar(select(GmailConnection)).history_id == "2000"
        assert len(list(db.scalars(select(SyncEvent)))) == 1


def test_expired_history_cursor_falls_back_to_bounded_search(
    client, configured, fake_google, db_session
):
    fake_google.messages = {
        "m1": _gmail_message("m1", CONFIRMATION),
        "m2": _gmail_message("m2", OA_INVITE),
    }
    fake_google.search_ids = ["m1"]
    connect(client)
    client.post("/sync/gmail/sync")

    fake_google.history_expired = True
    fake_google.search_ids = ["m1", "m2"]  # m1 already applied, m2 is new
    counts = client.post("/sync/gmail/sync").json()["counts"]
    assert counts["full_resync"] is True
    assert counts["duplicate"] == 1
    assert counts["created"] == 1
    assert len(client.get("/applications").json()) == 2


def test_sync_without_connection_is_409(client, configured, fake_google):
    assert client.post("/sync/gmail/sync").status_code == 409


def test_sync_refreshes_expired_access_token(client, configured, fake_google, db_session):
    fake_google.messages = {"m1": _gmail_message("m1", CONFIRMATION)}
    fake_google.search_ids = ["m1"]
    connect(client)
    with db_session() as db:
        connection = db.scalar(select(GmailConnection))
        connection.access_token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

    assert client.post("/sync/gmail/sync").status_code == 200
    refresh_calls = [
        r
        for r in fake_google.requests
        if str(r.url).startswith(gmail_service.TOKEN_URL)
        and b"grant_type=refresh_token" in r.content
    ]
    assert len(refresh_calls) == 1
    with db_session() as db:
        connection = db.scalar(select(GmailConnection))
        assert token_crypto.decrypt_token(connection.encrypted_access_token) == "access-token-2"


def test_revoked_grant_reports_reconnect_and_records_error(
    client, configured, fake_google, db_session
):
    connect(client)
    with db_session() as db:
        connection = db.scalar(select(GmailConnection))
        connection.access_token_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    fake_google.refresh_fails = True

    response = client.post("/sync/gmail/sync")
    assert response.status_code == 502
    assert "reconnect" in response.json()["detail"]
    status = client.get("/sync/gmail/status").json()
    assert status["connected"] is True
    assert "reconnect" in status["last_sync_error"]


def test_disconnect_revokes_and_deletes_tokens(client, configured, fake_google, db_session):
    connect(client)
    response = client.delete("/sync/gmail/connection")
    assert response.json() == {"disconnected": True}
    assert fake_google.revoked_tokens == ["refresh-token-1"]
    assert client.get("/sync/gmail/status").json()["connected"] is False
    with db_session() as db:
        assert db.scalar(select(GmailConnection)) is None
    # Idempotent: a second disconnect is a clean no-op.
    assert client.delete("/sync/gmail/connection").json() == {"disconnected": False}


def test_disconnect_works_after_config_removed(
    client, configured, fake_google, db_session, monkeypatch
):
    # Connect while configured, then the operator removes the env vars:
    # deletion must still work (revoke is skipped without the key).
    connect(client)
    for var in (
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "GOOGLE_REDIRECT_URI",
        "TOKEN_ENCRYPTION_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    assert client.delete("/sync/gmail/connection").json() == {"disconnected": True}
    with db_session() as db:
        assert db.scalar(select(GmailConnection)) is None


def test_internal_sync_all_syncs_connected_users(client, configured, fake_google, monkeypatch):
    fake_google.messages = {"m1": _gmail_message("m1", CONFIRMATION)}
    fake_google.search_ids = ["m1"]
    connect(client)
    monkeypatch.setenv("CRON_SECRET", "cron-secret")
    response = client.post("/internal/gmail/sync", headers={"X-Cron-Secret": "cron-secret"})
    assert response.status_code == 200
    body = response.json()
    assert body["connections"] == 1
    assert body["synced"] == 1
    assert body["failed"] == 0
    assert body["counts"]["created"] == 1
    # And without the secret it is refused like the other internal jobs.
    assert client.post("/internal/gmail/sync").status_code == 401


def test_sync_ignores_sent_self_and_deleted_messages(client, configured, fake_google):
    sent = _gmail_message("m-sent", CONFIRMATION)
    sent["labelIds"] = ["SENT"]
    from_self = _gmail_message("m-self", {**CONFIRMATION, "from": "Me <student@gmail.com>"})
    fake_google.messages = {"m-sent": sent, "m-self": from_self}
    # m-gone is listed by search but 404s on fetch (deleted in between).
    fake_google.search_ids = ["m-sent", "m-self", "m-gone"]
    connect(client)
    counts = client.post("/sync/gmail/sync").json()["counts"]
    assert counts["messages_seen"] == 3
    assert counts["ignored"] == 3
    assert counts["created"] == 0
    assert client.get("/applications").json() == []


def test_sync_parses_html_only_bodies(client, configured, fake_google):
    html = (
        "<html><body><p>Thank you for applying for the Software Engineer "
        "Intern position at Stripe.</p><p>We have received your application."
        "</p></body></html>"
    )
    message = _gmail_message("m-html", CONFIRMATION)
    message["payload"] = {
        "mimeType": "multipart/alternative",
        "headers": message["payload"]["headers"],
        "parts": [
            {
                "mimeType": "text/html",
                "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()},
            }
        ],
    }
    fake_google.messages = {"m-html": message}
    fake_google.search_ids = ["m-html"]
    connect(client)
    counts = client.post("/sync/gmail/sync").json()["counts"]
    assert counts["created"] == 1
    assert client.get("/applications").json()[0]["company"] == "Stripe"


def test_validate_state_rejects_expired_token(configured):
    import jwt as pyjwt

    nonce = "nonce-123"
    expired = pyjwt.encode(
        {
            "sub": "1",
            "purpose": "gmail_oauth_state",
            "nonce": nonce,
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
        },
        gmail_service._state_secret(),
        algorithm="HS256",
    )
    assert gmail_service.validate_state(expired, nonce, 1) is False
    assert gmail_service.validate_state("", nonce, 1) is False
    assert gmail_service.validate_state(expired, None, 1) is False
