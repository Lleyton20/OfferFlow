"""Referral chain + CPT employer database: slot capacity, request flow,
privacy (display names only, hashed CPT contributors), k-anonymity
suppression, and aggregation math.

These tests mount the referrals router on a throwaway app (with auth) so
they pass whether or not app.main has registered it yet.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import rate_limit
from app.api.auth import router as auth_router
from app.api.referrals import router as referrals_router
from app.database import Base, get_db
from app.models.referrals import CptReport
from app.models.user import User
from app.services import referral_service

FORBIDDEN_KEYS = {"user_id", "requester_id", "email", "contributor_hash"}


@pytest.fixture()
def referrals(tmp_path):
    """(make_client, session_factory): make_client(email, name) registers a
    fresh user and returns a cookie-authenticated TestClient for them."""
    rate_limit.reset_all()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'referrals.db'}", connect_args={"check_same_thread": False}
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
    test_app.include_router(referrals_router)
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


def _pledge(client, company="Acme Inc.", slots=2, role_area="Software Engineering"):
    response = client.post(
        "/referrals/pledges",
        json={
            "company": company,
            "role_area": role_area,
            "slots_total": slots,
            "notes": "Happy to refer strong candidates.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _request(client, pledge_id, message="I would love a referral."):
    return client.post(
        f"/referrals/pledges/{pledge_id}/request",
        json={"message": message, "resume_url": "https://example.com/resume.pdf"},
    )


def _assert_no_forbidden(payload):
    if isinstance(payload, dict):
        assert not (FORBIDDEN_KEYS & payload.keys()), payload
        for value in payload.values():
            _assert_no_forbidden(value)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_forbidden(item)


# ---------------------------------------------------------------------------
# Pledges + request flow
# ---------------------------------------------------------------------------


def test_pledge_board_shows_display_name_only(referrals):
    make_client, _ = referrals
    pledger = make_client("alum@example.com", "Ada Alum")
    seeker = make_client("seeker@example.com", "Sam Seeker")
    created = _pledge(pledger)
    assert created["pledger_name"] == "Ada Alum"
    assert created["is_mine"] is True
    assert created["slots_used"] == 0
    assert created["slots_remaining"] == 2
    assert created["company_normalized"] == "acme"

    board = seeker.get("/referrals/pledges").json()
    assert board["count"] == 1
    assert board["results"][0]["pledger_name"] == "Ada Alum"
    assert board["results"][0]["is_mine"] is False
    _assert_no_forbidden(board)
    assert "alum@example.com" not in str(board)

    # Company filter matches on the normalized name.
    assert seeker.get("/referrals/pledges", params={"company": "ACME"}).json()["count"] == 1
    assert seeker.get("/referrals/pledges", params={"company": "Globex"}).json()["count"] == 0


def test_request_flow_and_sent_received(referrals):
    make_client, _ = referrals
    pledger = make_client("alum@example.com", "Ada Alum")
    seeker = make_client("seeker@example.com", "Sam Seeker")
    pledge = _pledge(pledger)

    response = _request(seeker, pledge["id"])
    assert response.status_code == 201, response.text
    request = response.json()
    assert request["status"] == "pending"
    assert request["counterpart_name"] == "Ada Alum"
    assert request["company"] == "Acme Inc."

    sent = seeker.get("/referrals/requests").json()
    assert [r["id"] for r in sent["sent"]] == [request["id"]]
    assert sent["received"] == []
    received = pledger.get("/referrals/requests").json()
    assert received["sent"] == []
    assert received["received"][0]["counterpart_name"] == "Sam Seeker"
    assert received["received"][0]["resume_url"] == "https://example.com/resume.pdf"
    _assert_no_forbidden(sent)
    _assert_no_forbidden(received)

    # Duplicate live ask is a conflict; own pledge is a 400.
    assert _request(seeker, pledge["id"]).status_code == 409
    assert _request(pledger, pledge["id"]).status_code == 400
    assert _request(seeker, 999999).status_code == 404

    # Only the pledger can respond — requester and bystanders get 404.
    bystander = make_client("other@example.com", "Ollie Other")
    for client in (seeker, bystander):
        assert (
            client.patch(
                f"/referrals/requests/{request['id']}", json={"status": "accepted"}
            ).status_code
            == 404
        )

    accepted = pledger.patch(f"/referrals/requests/{request['id']}", json={"status": "accepted"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["counterpart_name"] == "Sam Seeker"

    completed = pledger.patch(f"/referrals/requests/{request['id']}", json={"status": "completed"})
    assert completed.json()["status"] == "completed"
    # Terminal: no further transitions.
    assert (
        pledger.patch(
            f"/referrals/requests/{request['id']}", json={"status": "declined"}
        ).status_code
        == 409
    )


def test_slot_capacity_never_exceeded(referrals):
    make_client, _ = referrals
    pledger = make_client("alum@example.com", "Ada Alum")
    pledge = _pledge(pledger, slots=1)
    seekers = [make_client(f"seeker{i}@example.com", f"Seeker {i}") for i in range(3)]
    request_ids = []
    for seeker in seekers:
        # Pending asks don't consume slots: all three can ask.
        response = _request(seeker, pledge["id"])
        assert response.status_code == 201, response.text
        request_ids.append(response.json()["id"])

    board = seekers[0].get("/referrals/pledges").json()
    assert board["results"][0]["slots_used"] == 0
    assert board["results"][0]["slots_remaining"] == 1

    first = pledger.patch(f"/referrals/requests/{request_ids[0]}", json={"status": "accepted"})
    assert first.status_code == 200

    # The single slot is taken: further accepts are refused.
    for request_id in request_ids[1:]:
        assert (
            pledger.patch(
                f"/referrals/requests/{request_id}", json={"status": "accepted"}
            ).status_code
            == 409
        )

    # Full pledges leave the default board but show with include_full.
    assert seekers[1].get("/referrals/pledges").json()["count"] == 0
    full = seekers[1].get("/referrals/pledges", params={"include_full": True}).json()
    assert full["results"][0]["slots_used"] == 1
    assert full["results"][0]["slots_remaining"] == 0

    # Completing keeps the slot consumed; declining an accepted request
    # frees it for the next person.
    pledger.patch(f"/referrals/requests/{request_ids[0]}", json={"status": "completed"})
    assert (
        pledger.patch(
            f"/referrals/requests/{request_ids[1]}", json={"status": "accepted"}
        ).status_code
        == 409
    )

    pledge2 = _pledge(pledger, company="Globex", slots=1)
    ask_a = _request(seekers[0], pledge2["id"]).json()["id"]
    ask_b = _request(seekers[1], pledge2["id"]).json()["id"]
    pledger.patch(f"/referrals/requests/{ask_a}", json={"status": "accepted"})
    pledger.patch(f"/referrals/requests/{ask_a}", json={"status": "declined"})
    freed = pledger.patch(f"/referrals/requests/{ask_b}", json={"status": "accepted"})
    assert freed.status_code == 200, freed.text


def test_declined_requester_can_reask_and_delete_own_pledge(referrals):
    make_client, _ = referrals
    pledger = make_client("alum@example.com", "Ada Alum")
    seeker = make_client("seeker@example.com", "Sam Seeker")
    pledge = _pledge(pledger)

    first = _request(seeker, pledge["id"]).json()
    pledger.patch(f"/referrals/requests/{first['id']}", json={"status": "declined"})
    assert _request(seeker, pledge["id"]).status_code == 201

    # Only the owner can delete; deletion deactivates the pledge.
    assert seeker.delete(f"/referrals/pledges/{pledge['id']}").status_code == 404
    assert pledger.delete(f"/referrals/pledges/{pledge['id']}").status_code == 204
    assert seeker.get("/referrals/pledges").json()["count"] == 0
    assert _request(make_client("late@example.com", "Late Comer"), pledge["id"]).status_code == 404
    # History survives for both sides.
    assert len(seeker.get("/referrals/requests").json()["sent"]) == 2
    assert len(pledger.get("/referrals/requests").json()["received"]) == 2


def test_pledge_and_request_validation(referrals):
    make_client, _ = referrals
    pledger = make_client("alum@example.com", "Ada Alum")
    assert (
        pledger.post(
            "/referrals/pledges",
            json={"company": "Acme", "role_area": "SWE", "slots_total": 0},
        ).status_code
        == 422
    )
    pledge = _pledge(pledger)
    seeker = make_client("seeker@example.com", "Sam Seeker")
    assert (
        seeker.post(
            f"/referrals/pledges/{pledge['id']}/request",
            json={"message": "hi", "resume_url": "not-a-url"},
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# CPT employer database
# ---------------------------------------------------------------------------


def _cpt(client, company="Acme Inc.", cpt=True, opt=None, season="summer-2027"):
    return client.post(
        "/referrals/cpt-reports",
        json={
            "company": company,
            "cpt_accepted": cpt,
            "opt_accepted": opt,
            "season": season,
            "school_type": "hbcu",
        },
    )


def test_cpt_report_is_hashed_and_upserts(referrals):
    make_client, session_factory = referrals
    reporter = make_client("reporter@example.com", "Rita Reporter")

    created = _cpt(reporter, cpt=True)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["company_normalized"] == "acme"
    assert body["cpt_accepted"] is True
    _assert_no_forbidden(body)

    # Same company+season again: update, not a second vote.
    updated = _cpt(reporter, company="ACME", cpt=False)
    assert updated.status_code == 200
    assert updated.json()["cpt_accepted"] is False

    with session_factory() as db:
        reports = list(db.scalars(select(CptReport)))
        assert len(reports) == 1
        user_id = db.scalar(select(User.id).where(User.email == "reporter@example.com"))
        assert reports[0].contributor_hash == referral_service.contributor_hash(user_id)
        assert len(reports[0].contributor_hash) == 64

    # A different season is a separate report.
    assert _cpt(reporter, season="summer-2026").status_code == 201
    # Season format is validated.
    assert _cpt(reporter, season="2027").status_code == 422


def test_cpt_k_anonymity_suppression(referrals):
    make_client, _ = referrals
    clients = [make_client(f"r{i}@example.com", f"Reporter {i}") for i in range(5)]

    for client in clients[:4]:
        assert _cpt(client).status_code == 201

    suppressed = clients[0].get("/referrals/cpt/Acme Inc.").json()
    assert suppressed["suppressed"] is True
    assert suppressed["contributors_range"] == "<5"
    assert suppressed["contributors"] is None
    assert suppressed["reports"] is None
    assert suppressed["cpt_acceptance_rate"] is None
    assert suppressed["confidence"] is None
    _assert_no_forbidden(suppressed)

    # Unknown companies get the identical suppressed shape.
    unknown = clients[0].get("/referrals/cpt/Nope Corp").json()
    assert unknown["suppressed"] is True
    assert unknown["reports"] is None

    # Search flags it suppressed with no counts either.
    search = clients[0].get("/referrals/cpt/search", params={"q": "acme"}).json()
    assert search["count"] == 1
    assert search["results"][0]["suppressed"] is True
    assert search["results"][0]["reports"] is None

    # The fifth distinct contributor unsuppresses it.
    assert _cpt(clients[4]).status_code == 201
    stats = clients[0].get("/referrals/cpt/acme").json()
    assert stats["suppressed"] is False
    assert stats["contributors"] == 5
    assert stats["reports"] == 5
    assert stats["cpt_acceptance_rate"] == 1.0
    assert stats["confidence"] == "early signal"
    # Nobody answered for OPT: subgroup suppressed.
    assert stats["opt_acceptance_rate"] is None
    assert stats["opt_suppressed"] is True


def test_cpt_aggregation_rates_and_opt_subgroup(referrals):
    make_client, _ = referrals
    clients = [make_client(f"r{i}@example.com", f"Reporter {i}") for i in range(10)]
    # 8/10 CPT accepted; only 4 answered for OPT (3 yes) -> OPT suppressed.
    for index, client in enumerate(clients):
        opt = (index < 3) if index < 4 else None
        assert _cpt(client, cpt=index < 8, opt=opt).status_code == 201

    stats = clients[0].get("/referrals/cpt/Acme").json()
    assert stats["contributors"] == 10
    assert stats["reports"] == 10
    assert stats["cpt_acceptance_rate"] == 0.8
    assert stats["opt_acceptance_rate"] is None
    assert stats["opt_suppressed"] is True

    # A fifth OPT answer unsuppresses the OPT rate (3/5 = 0.6).
    assert _cpt(clients[4], cpt=True, opt=False).status_code == 200
    stats = clients[0].get("/referrals/cpt/Acme").json()
    assert stats["opt_suppressed"] is False
    assert stats["opt_acceptance_rate"] == 0.6
    # The update didn't double-count the reporter.
    assert stats["reports"] == 10
    assert stats["contributors"] == 10

    # Search returns the same aggregate; empty q lists all companies.
    search = clients[0].get("/referrals/cpt/search").json()
    assert search["count"] == 1
    assert search["results"][0]["cpt_acceptance_rate"] == 0.8
    _assert_no_forbidden(search)


def test_cpt_pooled_across_seasons_counts_distinct_contributors(referrals):
    make_client, _ = referrals
    clients = [make_client(f"r{i}@example.com", f"Reporter {i}") for i in range(3)]
    # 3 people x 2 seasons = 6 reports but only 3 contributors: suppressed.
    for client in clients:
        assert _cpt(client, season="summer-2026").status_code == 201
        assert _cpt(client, season="summer-2027").status_code == 201
    stats = clients[0].get("/referrals/cpt/Acme").json()
    assert stats["suppressed"] is True
    assert stats["reports"] is None


def test_aggregate_cpt_reports_pure():
    def report(contributor, cpt, opt=None):
        return CptReport(
            contributor_hash=f"hash-{contributor}",
            company_normalized="acme",
            company_display="Acme",
            cpt_accepted=cpt,
            opt_accepted=opt,
            season="summer-2027",
        )

    assert referral_service.aggregate_cpt_reports([])["suppressed"] is True
    reports = [report(i, cpt=i < 15, opt=True) for i in range(20)]
    stats = referral_service.aggregate_cpt_reports(reports)
    assert stats["contributors"] == 20
    assert stats["cpt_acceptance_rate"] == 0.75
    assert stats["opt_acceptance_rate"] == 1.0
    assert stats["confidence"] == "solid"
