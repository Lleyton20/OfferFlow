"""Sync engine: transition rules, dedupe/merge, idempotency, import, email parsing, API."""

from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.application import Application, ApplicationStatusEvent
from app.models.sync import SyncEvent
from app.models.user import User
from app.services import sync_service
from app.services.email_parser import parse_email
from app.services.sync_service import SyncEventData, can_transition, canonical_status

REFERENCE = date(2026, 12, 14)


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/sync.db")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(User(email="student@example.com", hashed_password="x", full_name="Test"))
    session.commit()
    yield session
    session.close()


def _event(**overrides):
    defaults = {"company": "Stripe", "role": "Software Engineer Intern", "source": "test"}
    return SyncEventData(**{**defaults, **overrides})


# --- transition rules -------------------------------------------------------


def test_canonical_status_aliases():
    assert canonical_status("OA") == "Online Assessment"
    assert canonical_status(" phone screen ") == "Recruiter Screen"
    assert canonical_status("Final Interview") == "Final Round"
    assert canonical_status("Waitlisted") is None
    assert canonical_status(None) is None


def test_forward_transitions_allowed_including_skips():
    assert can_transition("Applied", "Online Assessment")[0]
    assert can_transition("Applied", "Technical Interview")[0]
    assert can_transition("Final Round", "Offer")[0]
    assert can_transition("Technical Interview", "Rejected")[0]
    assert can_transition("Applied", "Applied")[0]  # same stage: merge/no-op


def test_backwards_transition_blocked_without_force():
    allowed, reason = can_transition("Technical Interview", "Online Assessment")
    assert not allowed
    assert "backwards" in reason
    assert can_transition("Technical Interview", "Online Assessment", force=True)[0]


def test_terminal_stages_do_not_exit_without_force():
    assert not can_transition("Offer", "Rejected")[0]
    assert not can_transition("Rejected", "Applied")[0]
    assert not can_transition("Rejected", "Offer")[0]
    assert can_transition("Offer", "Rejected", force=True)[0]
    assert can_transition("Rejected", "Applied", force=True)[0]


def test_unrecognized_status_blocked_without_force():
    assert not can_transition("Applied", None)[0]
    assert can_transition("Applied", None, force=True)[0]
    # A free-text current status may be replaced by a standard stage.
    assert can_transition("Waitlisted", "Technical Interview")[0]


# --- apply_sync_event: create, dedupe, merge --------------------------------


def test_sync_creates_application_with_history_and_log(db):
    result = sync_service.apply_sync_event(
        db, 1, _event(status="Online Assessment", deadline="2027-01-15", idempotency_key="k1")
    )
    assert result.outcome == "created"
    application = result.application
    assert application.status == "Online Assessment"
    assert application.deadline == "2027-01-15"
    assert application.last_synced_at is not None
    assert application.source == "test"
    history = db.scalars(select(ApplicationStatusEvent)).all()
    assert [event.status for event in history] == ["Online Assessment"]
    log = db.scalars(select(SyncEvent)).all()
    assert len(log) == 1
    assert log[0].outcome == "created"
    assert log[0].application_id == application.id


def test_sync_dedupes_by_company_and_role_and_merges_gaps(db):
    created = sync_service.apply_sync_event(db, 1, _event(idempotency_key="k1"))
    application = created.application
    application.notes = "Referred by a friend"
    db.commit()

    merged = sync_service.apply_sync_event(
        db,
        1,
        _event(
            company=" stripe ",
            role="software engineer intern",
            status="Online Assessment",
            location="San Francisco, CA",
            notes="sync should not overwrite this",
            deadline="2027-01-10",
            idempotency_key="k2",
        ),
    )
    assert merged.outcome == "updated"
    assert merged.application.id == application.id
    assert len(db.scalars(select(Application)).all()) == 1
    assert merged.application.status == "Online Assessment"
    assert merged.application.location == "San Francisco, CA"  # gap filled
    assert merged.application.notes == "Referred by a friend"  # user edit kept
    assert merged.application.deadline == "2027-01-10"
    history = db.scalars(select(ApplicationStatusEvent).order_by(ApplicationStatusEvent.id)).all()
    assert [event.status for event in history] == ["Applied", "Online Assessment"]


def test_sync_dedupes_by_normalized_job_url_first(db):
    sync_service.apply_sync_event(
        db,
        1,
        _event(job_url="https://stripe.com/jobs/123?utm_source=linkedin", idempotency_key="k1"),
    )
    result = sync_service.apply_sync_event(
        db,
        1,
        _event(
            company="Stripe Inc",
            role="SWE Intern (different wording)",
            job_url="https://stripe.com/jobs/123/",
            status="Recruiter Screen",
            idempotency_key="k2",
        ),
    )
    assert result.outcome == "updated"
    assert len(db.scalars(select(Application)).all()) == 1
    assert result.application.company == "Stripe"  # original identity kept


def test_sync_same_status_is_noop_and_deadline_supersedes(db):
    sync_service.apply_sync_event(db, 1, _event(deadline="2027-01-10", idempotency_key="k1"))
    noop = sync_service.apply_sync_event(db, 1, _event(status="Applied", idempotency_key="k2"))
    assert noop.outcome == "noop"

    merged = sync_service.apply_sync_event(
        db, 1, _event(status="Applied", deadline="2027-01-20", idempotency_key="k3")
    )
    assert merged.outcome == "merged"
    assert merged.application.deadline == "2027-01-20"  # newest deadline wins
    # No duplicate history rows for same-status events.
    assert len(db.scalars(select(ApplicationStatusEvent)).all()) == 1


def test_sync_blocked_transition_keeps_status_but_merges_fields(db):
    sync_service.apply_sync_event(db, 1, _event(status="Technical Interview", idempotency_key="k1"))
    blocked = sync_service.apply_sync_event(
        db, 1, _event(status="Applied", location="Remote", idempotency_key="k2")
    )
    assert blocked.outcome == "blocked"
    assert blocked.application.status == "Technical Interview"
    assert blocked.application.location == "Remote"
    assert "backwards" in blocked.detail

    forced = sync_service.apply_sync_event(
        db, 1, _event(status="Applied", force=True, idempotency_key="k3")
    )
    assert forced.outcome == "updated"
    assert forced.application.status == "Applied"


def test_sync_terminal_and_unknown_status_via_service(db):
    sync_service.apply_sync_event(db, 1, _event(status="Offer", idempotency_key="k1"))
    assert (
        sync_service.apply_sync_event(
            db, 1, _event(status="Rejected", idempotency_key="k2")
        ).outcome
        == "blocked"
    )
    unknown = sync_service.apply_sync_event(
        db, 1, _event(status="Waitlisted", idempotency_key="k3")
    )
    assert unknown.outcome == "blocked"
    assert unknown.application.status == "Offer"
    forced = sync_service.apply_sync_event(
        db, 1, _event(status="Waitlisted", force=True, idempotency_key="k4")
    )
    assert forced.application.status == "Waitlisted"


def test_sync_company_only_event_matches_single_application(db):
    sync_service.apply_sync_event(db, 1, _event(idempotency_key="k1"))
    result = sync_service.apply_sync_event(
        db, 1, _event(role=None, status="Rejected", event_type="rejection", idempotency_key="k2")
    )
    assert result.outcome == "updated"
    assert result.application.status == "Rejected"


def test_sync_company_only_event_ambiguous_or_unknown_is_blocked(db):
    sync_service.apply_sync_event(db, 1, _event(idempotency_key="k1"))
    sync_service.apply_sync_event(db, 1, _event(role="Data Intern", idempotency_key="k2"))
    ambiguous = sync_service.apply_sync_event(
        db, 1, _event(role=None, status="Rejected", idempotency_key="k3")
    )
    assert ambiguous.outcome == "blocked"
    assert ambiguous.application is None

    unknown_company = sync_service.apply_sync_event(
        db, 1, _event(company="Nowhere", role=None, status="Rejected", idempotency_key="k4")
    )
    assert unknown_company.outcome == "blocked"
    assert len(db.scalars(select(Application)).all()) == 2


def test_idempotent_replay_returns_prior_outcome_without_reapplying(db):
    first = sync_service.apply_sync_event(db, 1, _event(idempotency_key="same-key"))
    replay = sync_service.apply_sync_event(
        db, 1, _event(status="Offer", idempotency_key="same-key")
    )
    assert first.outcome == "created"
    assert replay.outcome == "duplicate"
    assert replay.prior_outcome == "created"
    assert replay.application.id == first.application.id
    assert replay.application.status == "Applied"  # Offer was not applied
    assert len(db.scalars(select(SyncEvent)).all()) == 1  # no second log row
    assert len(db.scalars(select(ApplicationStatusEvent)).all()) == 1


# --- CSV / JSON import ------------------------------------------------------

CSV = (
    "Company,Job Title,Stage,Date Applied,Deadline,Job URL,Location,Notes\n"
    "Stripe,Software Engineer Intern,Online Assessment,12/01/2026,2027-01-15,"
    "https://stripe.com/jobs/123,San Francisco CA,OA link in email\n"
    "Figma,Product Design Intern,Applied,2026-12-02,,https://figma.com/jobs/9,Remote,\n"
    ",Missing Company Intern,Applied,2026-12-02,,,,\n"
)


def test_csv_import_and_reimport_is_noop(db):
    first = sync_service.import_csv(db, 1, CSV)
    assert first.summary == {"created": 2, "errors": 1}
    stripe = db.scalar(select(Application).where(Application.company == "Stripe"))
    assert stripe.status == "Online Assessment"
    assert stripe.date_applied == "2026-12-01"  # MM/DD/YYYY normalized
    assert stripe.deadline == "2027-01-15"
    assert stripe.source == "csv_import"

    again = sync_service.import_csv(db, 1, CSV)
    assert again.summary == {"duplicate": 2, "errors": 1}
    assert len(db.scalars(select(Application)).all()) == 2
    assert len(db.scalars(select(SyncEvent)).all()) == 2


def test_csv_import_edited_row_applies_as_new_event(db):
    sync_service.import_csv(db, 1, CSV)
    edited = CSV.replace("Online Assessment", "Technical Interview")
    result = sync_service.import_csv(db, 1, edited)
    assert result.summary == {"updated": 1, "duplicate": 1, "errors": 1}
    stripe = db.scalar(select(Application).where(Application.company == "Stripe"))
    assert stripe.status == "Technical Interview"


def test_json_import_and_reimport_is_noop(db):
    content = (
        '[{"company": "Ramp", "role": "SWE Intern", "status": "phone screen",'
        ' "date_applied": "2026-12-03", "url": "https://ramp.com/j/1"}]'
    )
    first = sync_service.import_json(db, 1, content)
    assert first.summary == {"created": 1}
    assert first.results[0].application.status == "Recruiter Screen"
    assert sync_service.import_json(db, 1, content).summary == {"duplicate": 1}


def test_import_rejects_malformed_content(db):
    with pytest.raises(ValueError):
        sync_service.import_csv(db, 1, "Name,Thing\nx,y\n")
    with pytest.raises(ValueError):
        sync_service.import_json(db, 1, "not json")
    with pytest.raises(ValueError):
        sync_service.import_json(db, 1, '{"company": "Ramp"}')


# --- email parser fixtures --------------------------------------------------


def test_parse_confirmation_email():
    parsed = parse_email(
        "Your application to Stripe",
        "Thank you for applying for the Software Engineer Intern position at Stripe. "
        "We have received your application and it is under review.",
        "Stripe Recruiting <no-reply@greenhouse.io>",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "confirmation"
    assert parsed.company == "Stripe"
    assert parsed.role == "Software Engineer Intern"
    assert parsed.status == "Applied"
    assert parsed.deadline is None
    assert parsed.confidence > 0.8
    assert "thank you for applying" in parsed.matched_signals


def test_parse_oa_invite_with_inferred_deadline_year():
    parsed = parse_email(
        "Next steps: online assessment",
        "Please complete the online assessment for the Software Engineering Intern "
        "role at Datadog by January 15.",
        "Datadog Recruiting <recruiting@datadoghq.com>",
        reference_date=REFERENCE,  # December: January means next year
    )
    assert parsed.event_type == "oa_invite"
    assert parsed.company == "Datadog"
    assert parsed.role == "Software Engineering Intern"
    assert parsed.status == "Online Assessment"
    assert parsed.deadline == "2027-01-15"


def test_parse_deadline_same_year_and_explicit_year():
    same_year = parse_email(
        "", "Please complete the assessment by December 20.", reference_date=REFERENCE
    )
    assert same_year.deadline == "2026-12-20"
    explicit = parse_email("", "Please respond by January 20, 2028.", reference_date=REFERENCE)
    assert explicit.deadline == "2028-01-20"
    iso = parse_email("", "Deadline: 2027-02-01", reference_date=REFERENCE)
    assert iso.deadline == "2027-02-01"


def test_parse_interview_invites_by_stage():
    technical = parse_email(
        "Interview invitation",
        "We would like to invite you to interview for the Backend Engineer Intern "
        "position. Please schedule your technical interview this week.",
        "recruiting@figma.com",
        reference_date=REFERENCE,
    )
    assert technical.event_type == "interview_invite"
    assert technical.status == "Technical Interview"
    assert technical.company == "Figma"  # from the sender domain
    assert technical.role == "Backend Engineer Intern"

    screen = parse_email(
        "Phone screen",
        "We'd like to schedule a recruiter screen for the Product Manager Intern role at Notion.",
        "Notion Recruiting <recruiting@makenotion.com>",
        reference_date=REFERENCE,
    )
    assert screen.status == "Recruiter Screen"
    assert screen.company == "Notion"

    final = parse_email(
        "Final round",
        "Congratulations, you are invited to the final round interview for the "
        "Software Engineer Intern role at Ramp.",
        "recruiting@ramp.com",
        reference_date=REFERENCE,
    )
    assert final.status == "Final Round"


def test_parse_rejection_beats_confirmation_boilerplate():
    parsed = parse_email(
        "Your application to Ramp",
        "Thank you for applying to Ramp. After careful consideration, we will not "
        "be moving forward with your application for the Software Engineer Intern "
        "role. We have decided to move forward with other candidates.",
        "no-reply@ramp.com",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "rejection"
    assert parsed.status == "Rejected"
    assert parsed.company == "Ramp"
    assert parsed.role == "Software Engineer Intern"


def test_parse_offer_email():
    parsed = parse_email(
        "Offer from Mercury",
        "We are pleased to offer you the Software Engineer Intern position at "
        "Mercury. Your offer letter is attached; please respond by 2027-01-20.",
        "Mercury Talent <talent@mercury.com>",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "offer"
    assert parsed.status == "Offer"
    assert parsed.company == "Mercury"
    assert parsed.role == "Software Engineer Intern"
    assert parsed.deadline == "2027-01-20"


def test_parse_unrelated_email_is_other_with_no_status():
    parsed = parse_email(
        "50% off everything",
        "Our winter sale ends soon. Shop by January 15 and save big on shoes.",
        "deals@shoestore.example.com",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "other"
    assert parsed.status is None
    assert parsed.company is None
    assert parsed.confidence < 0.5


def test_parse_never_invents_company_from_ats_domain():
    parsed = parse_email(
        "Application received",
        "Thanks for applying! Your application has been submitted.",
        "no-reply@greenhouse.io",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "confirmation"
    assert parsed.company is None
    assert parsed.role is None

    slug = parse_email(
        "Application received",
        "Thanks for applying! Your application has been submitted.",
        "no-reply@stripe.greenhouse.io",
        reference_date=REFERENCE,
    )
    assert slug.company == "Stripe"


def test_parse_scheduled_date_is_not_a_deadline():
    parsed = parse_email(
        "Interview scheduled",
        "Your technical interview is scheduled on January 15 at 10am.",
        "recruiting@figma.com",
        reference_date=REFERENCE,
    )
    assert parsed.event_type == "interview_invite"
    assert parsed.deadline is None


# --- API --------------------------------------------------------------------


def test_sync_endpoints_require_auth(client):
    assert client.post("/sync/events", json={"company": "Stripe"}).status_code == 401
    assert client.post("/sync/import", json={"format": "csv", "content": CSV}).status_code == 401
    assert client.post("/sync/email", json={"subject": "x", "body": "y"}).status_code == 401
    assert client.get("/sync/log").status_code == 401


def test_sync_events_single_and_batch(auth_client):
    single = auth_client.post(
        "/sync/events",
        json={
            "company": "Stripe",
            "role": "Software Engineer Intern",
            "status": "Applied",
            "source": "extension",
            "idempotency_key": "evt-1",
        },
    )
    assert single.status_code == 200
    result = single.json()["results"][0]
    assert result["outcome"] == "created"
    assert result["application_id"] is not None

    batch = auth_client.post(
        "/sync/events",
        json=[
            {
                "company": "Stripe",
                "role": "Software Engineer Intern",
                "status": "Online Assessment",
                "deadline": "2027-01-15",
                "idempotency_key": "evt-2",
            },
            {"company": "Figma", "role": "Design Intern", "idempotency_key": "evt-3"},
            {  # replay of evt-1
                "company": "Stripe",
                "role": "Software Engineer Intern",
                "status": "Offer",
                "idempotency_key": "evt-1",
            },
        ],
    )
    outcomes = [item["outcome"] for item in batch.json()["results"]]
    assert outcomes == ["updated", "created", "duplicate"]
    assert batch.json()["results"][2]["prior_outcome"] == "created"

    applications = auth_client.get("/applications").json()
    assert len(applications) == 2
    stripe = next(app for app in applications if app["company"] == "Stripe")
    assert stripe["status"] == "Online Assessment"
    assert stripe["deadline"] == "2027-01-15"
    assert stripe["last_synced_at"] is not None

    log = auth_client.get("/sync/log").json()
    assert [entry["outcome"] for entry in log] == ["created", "updated", "created"]


def test_sync_events_accept_bearer_token(auth_client):
    token = auth_client.post("/tokens", json={"name": "Webhook relay"}).json()["token"]
    auth_client.cookies.clear()
    response = auth_client.post(
        "/sync/events",
        json={"company": "Ramp", "role": "SWE Intern", "source": "webhook"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["outcome"] == "created"


def test_sync_import_endpoint_csv_reimport_noop(auth_client):
    first = auth_client.post("/sync/import", json={"format": "csv", "content": CSV})
    assert first.status_code == 200
    assert first.json()["summary"] == {"created": 2, "errors": 1}

    again = auth_client.post("/sync/import", json={"format": "csv", "content": CSV})
    assert again.json()["summary"] == {"duplicate": 2, "errors": 1}
    assert len(auth_client.get("/applications").json()) == 2

    bad = auth_client.post("/sync/import", json={"format": "json", "content": "nope"})
    assert bad.status_code == 422


OA_EMAIL = {
    "subject": "Next steps: online assessment",
    "body": (
        "Please complete the online assessment for the Software Engineering "
        "Intern role at Datadog by January 15, 2027."
    ),
    "from": "Datadog Recruiting <recruiting@datadoghq.com>",
}


def test_sync_email_dry_run_previews_without_applying(auth_client):
    response = auth_client.post("/sync/email?dry_run=true", json=OA_EMAIL)
    assert response.status_code == 200
    body = response.json()
    assert body["dry_run"] is True
    assert body["result"] is None
    assert body["parse"]["event_type"] == "oa_invite"
    assert body["parse"]["company"] == "Datadog"
    assert body["parse"]["deadline"] == "2027-01-15"
    assert auth_client.get("/applications").json() == []
    assert auth_client.get("/sync/log").json() == []


def test_sync_email_applies_and_repaste_is_duplicate(auth_client):
    first = auth_client.post("/sync/email", json=OA_EMAIL)
    assert first.status_code == 200
    assert first.json()["result"]["outcome"] == "created"

    applications = auth_client.get("/applications").json()
    assert len(applications) == 1
    assert applications[0]["company"] == "Datadog"
    assert applications[0]["status"] == "Online Assessment"
    assert applications[0]["deadline"] == "2027-01-15"
    assert applications[0]["source"] == "email"

    repaste = auth_client.post("/sync/email", json=OA_EMAIL)
    assert repaste.json()["result"]["outcome"] == "duplicate"
    assert len(auth_client.get("/applications").json()) == 1


def test_sync_email_unrelated_is_blocked_and_creates_nothing(auth_client):
    response = auth_client.post(
        "/sync/email",
        json={
            "subject": "50% off everything",
            "body": "Our winter sale ends soon. Shop now and save.",
            "from": "deals@shoestore.example.com",
        },
    )
    assert response.json()["parse"]["event_type"] == "other"
    assert response.json()["result"]["outcome"] == "blocked"
    assert auth_client.get("/applications").json() == []


def test_application_deadline_round_trips_through_crud(auth_client):
    created = auth_client.post(
        "/applications",
        json={
            "company": "Google",
            "role": "Software Engineering Intern",
            "date_applied": "2026-12-01",
            "deadline": "2027-01-15",
        },
    )
    assert created.status_code == 201
    assert created.json()["deadline"] == "2027-01-15"
    assert created.json()["last_synced_at"] is None

    updated = auth_client.patch(
        f"/applications/{created.json()['id']}", json={"deadline": "2027-01-20"}
    )
    assert updated.json()["deadline"] == "2027-01-20"

    invalid = auth_client.post(
        "/applications",
        json={
            "company": "Google",
            "role": "Intern",
            "date_applied": "2026-12-01",
            "deadline": "Jan 15",
        },
    )
    assert invalid.status_code == 422


def test_parser_your_company_application_is_not_a_role():
    """Regression: "your Stripe application" must not parse role="Stripe",
    which would create a duplicate instead of updating the real application."""
    parsed = parse_email(
        "Next steps: your Stripe application",
        "Thank you for applying to Stripe for the Software Engineering Intern "
        "position. We would like to invite you to complete an online assessment.",
        sender="recruiting@stripe.com",
    )
    assert parsed.company == "Stripe"
    assert parsed.role == "Software Engineering Intern"
    assert parsed.status == "Online Assessment"
