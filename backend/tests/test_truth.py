"""Truth Engine: consent gating, anonymization, k-anonymity, aggregation.

These tests mount the truth router on a throwaway app (with auth) so they
pass whether or not app.main has registered it yet.
"""

import re
from datetime import date, datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import rate_limit
from app.api.auth import router as auth_router
from app.api.truth import router as truth_router
from app.database import Base, get_db
from app.models.application import Application, ApplicationStatusEvent
from app.models.truth import OutcomeEvent
from app.models.user import User
from app.services import truth_service

FORBIDDEN_KEYS = {
    "user_id",
    "email",
    "full_name",
    "contributor_hash",
    "source_application_id",
}


@pytest.fixture()
def truth(tmp_path):
    """(make_client, session_factory): make_client(email, name) registers a
    fresh user and returns a cookie-authenticated TestClient for them."""
    rate_limit.reset_all()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'truth.db'}", connect_args={"check_same_thread": False}
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    test_app = FastAPI()
    test_app.include_router(auth_router)
    test_app.include_router(truth_router)
    test_app.dependency_overrides[get_db] = override_get_db

    clients: list[TestClient] = []

    def make_client(email: str, name: str) -> TestClient:
        client = TestClient(test_app)
        response = client.post(
            "/auth/register",
            json={
                "email": email,
                "password": "password123",
                "full_name": name,
                "birthday": "2000-01-01",
            },
        )
        assert response.status_code in (200, 201), response.text
        clients.append(client)
        return client

    yield make_client, testing_session
    for client in clients:
        client.close()


def _user_id(session_factory, email: str) -> int:
    with session_factory() as db:
        return db.scalar(select(User.id).where(User.email == email))


def _add_application(
    session_factory,
    email: str,
    *,
    company: str = "Acme Inc.",
    role: str = "Software Engineer Intern, Summer 2027",
    status: str = "Online Assessment",
    date_applied: str = "2026-09-01",
    history: list[tuple[str, datetime]] | None = None,
) -> int:
    with session_factory() as db:
        application = Application(
            user_id=_user_id(session_factory, email),
            company=company,
            role=role,
            date_applied=date_applied,
            status=status,
        )
        db.add(application)
        db.flush()
        for event_status, when in history or []:
            db.add(
                ApplicationStatusEvent(
                    application_id=application.id,
                    user_id=application.user_id,
                    status=event_status,
                    created_at=when,
                )
            )
        db.commit()
        return application.id


def _events(session_factory) -> list[OutcomeEvent]:
    with session_factory() as db:
        return list(db.scalars(select(OutcomeEvent).order_by(OutcomeEvent.id)))


def _assert_no_forbidden(payload, forbidden_values=()):
    if isinstance(payload, dict):
        assert not (set(payload) & FORBIDDEN_KEYS), payload
        for value in payload.values():
            _assert_no_forbidden(value, forbidden_values)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_forbidden(item, forbidden_values)
    elif isinstance(payload, str):
        assert payload not in forbidden_values


def _event(contributor: int, **overrides) -> OutcomeEvent:
    fields = {
        "company_normalized": "acme",
        "company_display": "Acme",
        "track": "swe",
        "season": "summer-2027",
        "stage_reached": 0,
        "responded": False,
        "rejected": False,
        "days_to_response": None,
        "sponsorship_status": "unstated",
        "school_type": None,
        "f1": None,
        "week_bucket": "2026-W36",
        "contributor_hash": f"hash-{contributor}",
        "source": "derived",
        "source_application_id": None,
    }
    fields.update(overrides)
    return OutcomeEvent(**fields)


def _seed_events(session_factory, events: list[OutcomeEvent]) -> None:
    with session_factory() as db:
        db.add_all(events)
        db.commit()


# ---------------------------------------------------------------------------
# Consent gating
# ---------------------------------------------------------------------------


def test_consent_defaults_off_and_refresh_blocked(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    _add_application(session_factory, "alice@example.com")

    consent = alice.get("/truth/consent")
    assert consent.status_code == 200
    assert consent.json() == {
        "opted_in": False,
        "share_school_type": False,
        "share_f1": False,
        "school_type": None,
        "f1": None,
        "outcomes_contributed": 0,
        "updated_at": None,
    }
    assert alice.post("/truth/refresh").status_code == 403
    assert _events(session_factory) == []
    assert alice.get("/truth/my-contribution").json() == {
        "opted_in": False,
        "outcomes_contributed": 0,
        "unlocked": False,
    }


def test_truth_endpoints_require_auth(truth):
    make_client, _ = truth
    alice = make_client("alice@example.com", "Alice Example")
    alice.cookies.clear()
    assert alice.get("/truth/consent").status_code == 401
    assert alice.get("/truth/company/Acme").status_code == 401


def test_opt_in_derives_anonymized_event_and_opt_out_deletes(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    _add_application(
        session_factory,
        "alice@example.com",
        history=[
            ("Applied", datetime(2026, 9, 1, tzinfo=timezone.utc)),
            ("Online Assessment", datetime(2026, 9, 15, tzinfo=timezone.utc)),
        ],
    )

    response = alice.put(
        "/truth/consent",
        json={
            "opted_in": True,
            "share_school_type": True,
            "share_f1": True,
            "school_type": "HBCU",
            "f1": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["opted_in"] is True
    assert body["school_type"] == "hbcu"
    assert body["outcomes_contributed"] == 1
    _assert_no_forbidden(body, {"alice@example.com", "Alice Example"})

    events = _events(session_factory)
    assert len(events) == 1
    event = events[0]
    assert event.company_normalized == "acme"
    assert event.company_display == "Acme Inc."
    assert event.track == "swe"
    assert event.season == "summer-2027"
    assert event.stage_reached == 1
    assert event.responded is True
    assert event.rejected is False
    assert event.days_to_response == 14
    assert event.school_type == "hbcu"
    assert event.f1 is True
    iso_year, iso_week, _ = date(2026, 9, 1).isocalendar()
    assert event.week_bucket == f"{iso_year}-W{iso_week:02d}"
    assert re.fullmatch(r"\d{4}-W\d{2}", event.week_bucket)
    # Salted hash, not the raw id/email/name in any form.
    assert event.contributor_hash == truth_service.contributor_hash(
        _user_id(session_factory, "alice@example.com")
    )
    assert "alice" not in event.contributor_hash

    assert alice.get("/truth/my-contribution").json() == {
        "opted_in": True,
        "outcomes_contributed": 1,
        "unlocked": True,
    }

    opted_out = alice.put("/truth/consent", json={"opted_in": False})
    assert opted_out.json()["outcomes_contributed"] == 0
    assert _events(session_factory) == []
    assert alice.post("/truth/refresh").status_code == 403
    assert alice.get("/truth/my-contribution").json()["unlocked"] is False


def test_share_flags_scrub_self_declared_values(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    _add_application(session_factory, "alice@example.com")

    # Values sent with share flags off are not stored and not derived.
    body = alice.put(
        "/truth/consent",
        json={
            "opted_in": True,
            "share_school_type": False,
            "share_f1": False,
            "school_type": "hbcu",
            "f1": True,
        },
    ).json()
    assert body["school_type"] is None
    assert body["f1"] is None
    (event,) = _events(session_factory)
    assert event.school_type is None
    assert event.f1 is None

    # Turning sharing on stores + derives; turning it back off scrubs both.
    alice.put(
        "/truth/consent",
        json={
            "opted_in": True,
            "share_school_type": True,
            "share_f1": True,
            "school_type": "hbcu",
            "f1": True,
        },
    )
    (event,) = _events(session_factory)
    assert event.school_type == "hbcu"
    assert event.f1 is True
    alice.put("/truth/consent", json={"opted_in": True})
    (event,) = _events(session_factory)
    assert event.school_type is None
    assert event.f1 is None
    assert alice.get("/truth/consent").json()["f1"] is None


def test_demo_accounts_never_contribute(truth):
    _, session_factory = truth
    with session_factory() as db:
        demo = User(
            email="demo@example.com",
            hashed_password="x",
            full_name="Demo",
            is_demo=True,
        )
        db.add(demo)
        db.flush()
        db.add(
            Application(
                user_id=demo.id,
                company="Acme",
                role="Software Engineer Intern",
                date_applied="2026-09-01",
                status="Offer",
            )
        )
        db.commit()
        _, contributed = truth_service.set_consent(
            db,
            demo,
            opted_in=True,
            share_school_type=False,
            share_f1=False,
            school_type=None,
            f1=None,
        )
    assert contributed == 0
    assert _events(session_factory) == []


# ---------------------------------------------------------------------------
# Refresh idempotence / derivation details
# ---------------------------------------------------------------------------


def test_refresh_is_idempotent_and_tracks_status_changes(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    application_id = _add_application(
        session_factory,
        "alice@example.com",
        status="Applied",
        history=[("Applied", datetime(2026, 9, 1, tzinfo=timezone.utc))],
    )
    alice.put("/truth/consent", json={"opted_in": True})

    first = alice.post("/truth/refresh").json()
    assert first == {
        "opted_in": True,
        "outcomes_contributed": 1,
        "created": 0,
        "updated": 0,
        "removed": 0,
    }
    second = alice.post("/truth/refresh").json()
    assert second == first
    assert len(_events(session_factory)) == 1

    # A rejection after an OA keeps the OA rank, counts as responded.
    with session_factory() as db:
        application = db.get(Application, application_id)
        application.status = "Rejected"
        db.add_all(
            [
                ApplicationStatusEvent(
                    application_id=application_id,
                    user_id=application.user_id,
                    status="Online Assessment",
                    created_at=datetime(2026, 9, 11, tzinfo=timezone.utc),
                ),
                ApplicationStatusEvent(
                    application_id=application_id,
                    user_id=application.user_id,
                    status="Rejected",
                    created_at=datetime(2026, 9, 20, tzinfo=timezone.utc),
                ),
            ]
        )
        db.commit()

    third = alice.post("/truth/refresh").json()
    assert third["created"] == 0
    assert third["updated"] == 1
    assert third["removed"] == 0
    (event,) = _events(session_factory)
    assert event.stage_reached == 1
    assert event.responded is True
    assert event.rejected is True
    assert event.days_to_response == 10

    # Deleting the application removes its event on the next refresh.
    with session_factory() as db:
        db.delete(db.get(Application, application_id))
        db.commit()
    fourth = alice.post("/truth/refresh").json()
    assert fourth["outcomes_contributed"] == 0
    assert fourth["removed"] == 1
    assert _events(session_factory) == []


def test_track_and_season_inference():
    assert truth_service.infer_track("Software Engineer Intern") == "swe"
    assert truth_service.infer_track("Machine Learning Intern") == "ml"
    assert truth_service.infer_track("Data Science Intern") == "ds"
    assert truth_service.infer_track("Security Engineering Intern") == "security"
    assert truth_service.infer_track("Product Manager Intern") == "pm"
    assert truth_service.infer_track("Marketing Intern") == "other"
    assert truth_service.infer_season("SWE Intern, Summer 2027", date(2026, 9, 1)) == (
        "summer-2027"
    )
    assert truth_service.infer_season("SWE Intern", date(2026, 10, 1)) == "summer-2027"
    assert truth_service.infer_season("SWE Intern", date(2027, 2, 1)) == "summer-2027"
    assert truth_service.infer_season("Fall 2027 Co-op", date(2027, 2, 1)) == "fall-2027"


# ---------------------------------------------------------------------------
# k-anonymity + aggregation math
# ---------------------------------------------------------------------------


def test_company_stats_suppressed_below_k(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    _seed_events(
        session_factory,
        [_event(i, stage_reached=3, responded=True, days_to_response=7) for i in range(4)],
    )

    body = alice.get("/truth/company/Acme").json()
    assert body["suppressed"] is True
    assert body["contributors_range"] == "<5"
    for field in (
        "contributors",
        "applications",
        "response_rate",
        "oa_rate",
        "interview_rate",
        "offer_rate",
        "median_days_to_response",
        "f1_interview_rate",
        "funnel",
        "confidence",
    ):
        assert body[field] is None, field
    assert body["sample"] is False
    _assert_no_forbidden(body)

    # Unknown companies get the identical suppressed shape.
    unknown = alice.get("/truth/company/Neverheardofit").json()
    assert unknown["suppressed"] is True
    assert unknown["contributors_range"] == "<5"
    assert unknown["applications"] is None

    # The fifth distinct contributor unsuppresses the company.
    _seed_events(session_factory, [_event(4, stage_reached=3, responded=True, days_to_response=7)])
    body = alice.get("/truth/company/acme").json()
    assert body["suppressed"] is False
    assert body["contributors"] == 5
    assert body["applications"] == 5
    assert body["interview_rate"] == 1.0
    assert body["confidence"] == "early signal"
    _assert_no_forbidden(body)


def test_aggregation_math():
    ranks = [5, 4, 3, 2, 1, 0, 0, 0, 2, 1]
    days = [20, 14, 10, 7, 5, None, None, 30, 9, 6]
    events = [
        _event(
            i,
            stage_reached=rank,
            responded=days[i] is not None,
            rejected=i in (1, 2, 7),
            days_to_response=days[i],
        )
        for i, rank in enumerate(ranks)
    ]
    stats = truth_service.aggregate_events(events)
    assert stats["suppressed"] is False
    assert stats["contributors"] == 10
    assert stats["applications"] == 10
    assert stats["response_rate"] == 0.8
    assert stats["oa_rate"] == 0.7  # rank >= 1: 7 of 10
    assert stats["interview_rate"] == 0.5  # rank >= 2: 5 of 10
    assert stats["offer_rate"] == 0.1
    # Median of [20, 14, 10, 7, 5, 30, 9, 6] = (9 + 10) / 2.
    assert stats["median_days_to_response"] == 9.5
    assert stats["funnel"] == {
        "applied": 10,
        "online_assessment": 7,
        "recruiter_screen": 5,
        "technical_interview": 3,
        "final_round": 2,
        "offer": 1,
        "rejected": 3,
    }
    assert stats["confidence"] == "early signal"


def test_confidence_labels():
    def stats_for(contributors: int):
        return truth_service.aggregate_events([_event(i) for i in range(contributors)])

    assert stats_for(5)["confidence"] == "early signal"
    assert stats_for(19)["confidence"] == "early signal"
    assert stats_for(20)["confidence"] == "solid"
    assert stats_for(99)["confidence"] == "solid"
    assert stats_for(100)["confidence"] == "strong"


def test_f1_subgroup_suppression():
    # Overall company clears K, but only 4 distinct F-1 contributors.
    events = [_event(i, stage_reached=3, responded=True, f1=True) for i in range(4)] + [
        _event(i, stage_reached=0, f1=False) for i in range(4, 10)
    ]
    stats = truth_service.aggregate_events(events)
    assert stats["suppressed"] is False
    assert stats["f1_suppressed"] is True
    assert stats["f1_interview_rate"] is None

    # A fifth F-1 contributor (who did not interview) unlocks the rate:
    # 4 of 5 F-1 applications reached an interview.
    events.append(_event(10, stage_reached=0, f1=True))
    stats = truth_service.aggregate_events(events)
    assert stats["f1_suppressed"] is False
    assert stats["f1_interview_rate"] == 0.8


def test_search_flags_suppressed_and_hides_counts(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")
    _seed_events(session_factory, [_event(i) for i in range(6)])
    _seed_events(
        session_factory,
        [
            _event(
                100 + i,
                company_normalized="tinyco",
                company_display="TinyCo",
            )
            for i in range(2)
        ],
    )

    body = alice.get("/truth/search", params={"q": ""}).json()
    assert body["count"] == 2
    by_company = {item["company_normalized"]: item for item in body["results"]}
    assert by_company["acme"]["suppressed"] is False
    assert by_company["acme"]["applications"] == 6
    assert by_company["tinyco"]["suppressed"] is True
    assert by_company["tinyco"]["contributors_range"] == "<5"
    assert by_company["tinyco"]["contributors"] is None
    assert by_company["tinyco"]["applications"] is None
    _assert_no_forbidden(body)

    filtered = alice.get("/truth/search", params={"q": "tiny"}).json()
    assert [item["company_normalized"] for item in filtered["results"]] == ["tinyco"]


# ---------------------------------------------------------------------------
# Sample seed
# ---------------------------------------------------------------------------


def test_sample_seed_excluded_unless_requested(truth):
    make_client, session_factory = truth
    alice = make_client("alice@example.com", "Alice Example")

    with session_factory() as db:
        created = truth_service.seed_sample(db)
        assert created > 0
        assert truth_service.seed_sample(db) == 0  # idempotent

    # Default stats/search never see sample rows.
    body = alice.get("/truth/company/Northwind Labs (sample)").json()
    assert body["suppressed"] is True
    assert body["sample"] is False
    assert alice.get("/truth/search").json()["count"] == 0

    # Demo mode includes them, flags them, and keeps k-anonymity:
    # Northwind (12 contributors) shows stats, Initech (3) stays suppressed.
    demo = alice.get(
        "/truth/company/Northwind Labs (sample)", params={"include_sample": True}
    ).json()
    assert demo["suppressed"] is False
    assert demo["sample"] is True
    assert demo["contributors"] == 12
    assert demo["f1_suppressed"] is False  # 6 distinct F-1 sample contributors

    small = alice.get("/truth/company/Initech (sample)", params={"include_sample": True}).json()
    assert small["suppressed"] is True
    assert small["sample"] is True
    assert small["applications"] is None

    search = alice.get("/truth/search", params={"include_sample": True}).json()
    assert search["count"] == 3
    assert all(item["sample"] for item in search["results"])
    _assert_no_forbidden(search)
