"""Notification preferences: CRUD, validation, auth, honest WhatsApp state.

The core honesty rule under test: with no WhatsApp provider configured,
opting in can only ever produce ``pending`` — never ``verified``, and the
response always says sending is not live.
"""

import pytest

from app.schemas.notifications import normalize_phone_number

BASE = {
    "email_enabled": True,
    "whatsapp_enabled": False,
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
    "phone_number": None,
}


def _put(client, **overrides):
    return client.put("/notifications/preferences", json={**BASE, **overrides})


def test_preferences_require_auth(client):
    assert client.get("/notifications/preferences").status_code == 401
    assert _put(client).status_code == 401


def test_defaults_before_first_save(auth_client):
    body = auth_client.get("/notifications/preferences").json()
    assert body["email_enabled"] is True
    assert body["whatsapp_enabled"] is False
    assert body["in_app_enabled"] is True
    assert body["category_deadlines"] is True
    assert body["category_new_matches"] is True
    assert body["category_visa_news"] is True
    assert body["category_weekly_summary"] is True
    assert body["category_referral_requests"] is True
    assert body["quiet_hours_enabled"] is False
    assert body["phone_number"] is None
    assert body["whatsapp_opt_in_status"] == "not_opted_in"
    assert body["whatsapp_sending_live"] is False
    assert body["updated_at"] is None


def test_defaults_respect_existing_digest_opt_out(auth_client):
    auth_client.patch("/auth/me/preferences", json={"digest_enabled": False})
    body = auth_client.get("/notifications/preferences").json()
    assert body["email_enabled"] is False


def test_save_and_read_back(auth_client):
    response = _put(
        auth_client,
        category_visa_news=False,
        quiet_hours_enabled=True,
        quiet_hours_start="22:00",
        quiet_hours_end="07:00",
        timezone="America/New_York",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["category_visa_news"] is False
    assert body["quiet_hours_start"] == "22:00"
    assert body["quiet_hours_end"] == "07:00"
    assert body["timezone"] == "America/New_York"
    assert body["updated_at"] is not None
    assert auth_client.get("/notifications/preferences").json() == body


def test_whatsapp_opt_in_is_pending_never_verified(auth_client):
    body = _put(auth_client, whatsapp_enabled=True, phone_number="+1 (312) 555-0142").json()
    assert body["phone_number"] == "+13125550142"
    assert body["whatsapp_opt_in_status"] == "pending"
    assert body["whatsapp_sending_live"] is False

    # Turning WhatsApp off drops back to not_opted_in; the number can stay
    # saved for later without implying any opt-in.
    body = _put(auth_client, whatsapp_enabled=False, phone_number="+13125550142").json()
    assert body["whatsapp_opt_in_status"] == "not_opted_in"
    assert body["phone_number"] == "+13125550142"

    # Clearing the number while enabled is rejected; disabling + clearing
    # removes it entirely.
    assert _put(auth_client, whatsapp_enabled=True, phone_number=None).status_code == 422
    body = _put(auth_client, whatsapp_enabled=False, phone_number=None).json()
    assert body["phone_number"] is None
    assert body["whatsapp_opt_in_status"] == "not_opted_in"


def test_client_cannot_claim_verified(auth_client):
    response = auth_client.put(
        "/notifications/preferences",
        json={
            **BASE,
            "whatsapp_enabled": True,
            "phone_number": "+13125550142",
            "whatsapp_opt_in_status": "verified",
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "phone",
    ["123", "not-a-number", "+0123456789", "+1234567890123456", "312-555", "+1-312-555-01422x9"],
)
def test_invalid_phone_rejected(auth_client, phone):
    assert _put(auth_client, whatsapp_enabled=True, phone_number=phone).status_code == 422


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+263 77 123 4567", "+263771234567"),
        ("312 555 0142", "+13125550142"),
        ("1-312-555-0142", "+13125550142"),
        ("  ", None),
        (None, None),
    ],
)
def test_phone_normalization(raw, expected):
    assert normalize_phone_number(raw) == expected


def test_whatsapp_requires_phone(auth_client):
    response = _put(auth_client, whatsapp_enabled=True, phone_number=None)
    assert response.status_code == 422
    assert "phone" in response.text.lower()


@pytest.mark.parametrize(
    "overrides",
    [
        {"quiet_hours_enabled": True, "quiet_hours_start": "22:00"},  # missing end
        {"quiet_hours_enabled": True, "quiet_hours_start": "22:00", "quiet_hours_end": "22:00"},
        {"quiet_hours_enabled": True, "quiet_hours_start": "25:00", "quiet_hours_end": "07:00"},
        {"quiet_hours_start": "9pm", "quiet_hours_end": "07:00"},
        {"timezone": "Not/AZone"},
    ],
)
def test_quiet_hours_and_timezone_validation(auth_client, overrides):
    assert _put(auth_client, **overrides).status_code == 422


def test_email_and_new_matches_drive_digest_opt_in(auth_client):
    _put(auth_client, email_enabled=False)
    assert auth_client.get("/auth/me").json()["digest_enabled"] is False

    _put(auth_client, email_enabled=True, category_new_matches=False)
    assert auth_client.get("/auth/me").json()["digest_enabled"] is False

    _put(auth_client, email_enabled=True, category_new_matches=True)
    assert auth_client.get("/auth/me").json()["digest_enabled"] is True


def test_preferences_are_per_user(auth_client, client):
    _put(auth_client, whatsapp_enabled=True, phone_number="+13125550142")
    # A second account on the same app sees only its own defaults, never
    # the first user's phone number.
    client.cookies.clear()
    client.post(
        "/auth/register",
        json={
            "email": "other@example.com",
            "password": "password123",
            "full_name": "Other User",
            "birthday": "2001-01-01",
        },
    )
    body = client.get("/notifications/preferences").json()
    assert body["phone_number"] is None
    assert body["whatsapp_opt_in_status"] == "not_opted_in"
