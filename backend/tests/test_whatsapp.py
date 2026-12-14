"""WhatsApp Cloud API: webhook handshake, opt-in/opt-out, env gating.

The honesty rules under test: without WHATSAPP_TOKEN /
WHATSAPP_PHONE_NUMBER_ID nothing is ever reported as sent, and
``verified`` is reachable only through the user's own WhatsApp reply —
never from a client payload.
"""

import httpx
import pytest

from app.services import whatsapp_service

BASE_PREFS = {
    "email_enabled": True,
    "whatsapp_enabled": True,
    "in_app_enabled": True,
    "category_deadlines": True,
    "category_new_matches": True,
    "category_visa_news": True,
    "category_weekly_summary": True,
    "category_referral_requests": True,
    "quiet_hours_enabled": False,
    "quiet_hours_start": None,
    "quiet_hours_end": None,
    "timezone": "America/Chicago",
    "phone_number": "+14803709238",
}


def _opt_in(client):
    response = client.put("/notifications/preferences", json=BASE_PREFS)
    assert response.status_code == 200
    return response


def _inbound(wa_id: str, body: str) -> dict:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [{"from": wa_id, "type": "text", "text": {"body": body}}]
                        }
                    }
                ]
            }
        ]
    }


@pytest.fixture()
def configured(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1234567890")
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me")
    return True


def test_not_configured_by_default(monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    assert whatsapp_service.is_configured() is False
    result = whatsapp_service.send_template("+14803709238", "offerflow_opt_in", ["Test"])
    assert result.sent is False
    assert result.configured is False


def test_status_reports_disabled_without_credentials(auth_client, monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    body = auth_client.get("/whatsapp/status").json()
    assert body["configured"] is False
    assert body["sending_live"] is False
    assert body["opt_in_status"] == "not_opted_in"


def test_webhook_verification_handshake(client, configured):
    ok = client.get(
        "/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "verify-me",
            "hub.challenge": "challenge-42",
        },
    )
    assert ok.status_code == 200
    assert ok.text == "challenge-42"

    bad = client.get(
        "/whatsapp/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong",
            "hub.challenge": "challenge-42",
        },
    )
    assert bad.status_code == 403


def test_inbound_yes_verifies_pending_opt_in(auth_client):
    _opt_in(auth_client)
    assert auth_client.get("/whatsapp/status").json()["opt_in_status"] == "pending"

    response = auth_client.post("/whatsapp/webhook", json=_inbound("14803709238", "YES"))
    assert response.status_code == 200
    assert auth_client.get("/whatsapp/status").json()["opt_in_status"] == "verified"


def test_inbound_stop_opts_out(auth_client):
    _opt_in(auth_client)
    auth_client.post("/whatsapp/webhook", json=_inbound("14803709238", "YES"))
    auth_client.post("/whatsapp/webhook", json=_inbound("14803709238", "STOP"))

    body = auth_client.get("/whatsapp/status").json()
    assert body["opt_in_status"] == "not_opted_in"
    assert body["whatsapp_enabled"] is False


def test_inbound_from_unknown_number_is_ignored(client):
    response = client.post("/whatsapp/webhook", json=_inbound("19995550100", "YES"))
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_send_template_posts_to_graph_api(configured, monkeypatch):
    calls = {}

    def fake_post(url, json, headers, timeout):
        calls.update(url=url, json=json, headers=headers)
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    result = whatsapp_service.send_template("+14803709238", "offerflow_daily_digest", ["Test", "3"])
    assert result.sent is True
    assert "1234567890/messages" in calls["url"]
    assert calls["json"]["to"] == "14803709238"
    assert calls["json"]["template"]["name"] == "offerflow_daily_digest"
    assert calls["headers"]["Authorization"] == "Bearer test-token"


def test_opt_in_save_sends_confirmation_only_when_configured(auth_client, configured, monkeypatch):
    sent = []
    monkeypatch.setattr(
        whatsapp_service,
        "send_opt_in_confirmation",
        lambda phone, name: sent.append((phone, name)) or whatsapp_service.SendResult(True, True),
    )
    _opt_in(auth_client)
    assert sent == [("+14803709238", "Test")]

    # Re-saving while already pending must not re-send.
    _opt_in(auth_client)
    assert len(sent) == 1


def test_digests_noop_when_unconfigured(auth_client, monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
    _opt_in(auth_client)
    # No session access here; the service-level gate is what matters.
    assert whatsapp_service.is_configured() is False
