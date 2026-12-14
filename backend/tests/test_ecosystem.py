"""Ecosystem hub: roadmap progress, opt-in mentorship, agent tool.

These tests mount the ecosystem router on a throwaway app (with auth) so
they pass whether or not app.main has registered it yet.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import rate_limit
from app.api.auth import router as auth_router
from app.api.ecosystem import router as ecosystem_router
from app.database import Base, get_db
from app.models.user import User
from app.services import agent_service, agent_tools


@pytest.fixture()
def eco(tmp_path):
    """(make_client, session_factory): make_client(email, name) registers a
    fresh user and returns a cookie-authenticated TestClient for them."""
    rate_limit.reset_all()
    engine = create_engine(
        f"sqlite:///{tmp_path / 'eco.db'}", connect_args={"check_same_thread": False}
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
    test_app.include_router(ecosystem_router)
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


def _mentor_payload(**overrides):
    payload = {
        "display_name": "Mentor One",
        "school_or_company": "Example University",
        "tracks": ["swe", "f1-visa"],
        "identities": ["HBCU", "First-gen"],
        "f1_experience": True,
        "contact_preference": "Message me on LinkedIn: example-mentor",
        "bio": "Happy to talk internships and F-1 planning.",
    }
    payload.update(overrides)
    return payload


# --------------------------------------------------------------------------
# Roadmap progress
# --------------------------------------------------------------------------


def test_roadmap_progress_toggle_idempotent_and_isolated(eco):
    make_client, _ = eco
    alice = make_client("alice@example.com", "Alice")
    bob = make_client("bob@example.com", "Bob")

    empty = alice.get("/ecosystem/roadmap-progress")
    assert empty.status_code == 200
    assert empty.json() == {"progress": [], "counts": {}, "total_completed": 0}

    put = alice.put("/ecosystem/roadmap-progress/swe/dsa-foundations", json={"completed": True})
    assert put.status_code == 200
    body = put.json()
    assert body["roadmap_id"] == "swe"
    assert body["step_id"] == "dsa-foundations"
    assert body["completed"] is True
    assert body["completed_at"]

    # Idempotent: same call again, same completed_at, still one row.
    again = alice.put("/ecosystem/roadmap-progress/swe/dsa-foundations", json={"completed": True})
    assert again.json()["completed_at"] == body["completed_at"]

    alice.put("/ecosystem/roadmap-progress/swe/projects", json={"completed": True})
    alice.put("/ecosystem/roadmap-progress/f1-visa/cpt-basics", json={"completed": True})
    progress = alice.get("/ecosystem/roadmap-progress").json()
    assert progress["counts"] == {"f1-visa": 1, "swe": 2}
    assert progress["total_completed"] == 3
    assert {p["step_id"] for p in progress["progress"]} == {
        "dsa-foundations",
        "projects",
        "cpt-basics",
    }

    # Isolation: Bob sees none of Alice's progress.
    assert bob.get("/ecosystem/roadmap-progress").json()["total_completed"] == 0

    # Un-complete, then un-complete again (still fine).
    off = alice.put("/ecosystem/roadmap-progress/swe/projects", json={"completed": False})
    assert off.json() == {
        "roadmap_id": "swe",
        "step_id": "projects",
        "completed": False,
        "completed_at": None,
    }
    assert (
        alice.put("/ecosystem/roadmap-progress/swe/projects", json={"completed": False}).status_code
        == 200
    )
    assert alice.get("/ecosystem/roadmap-progress").json()["counts"] == {
        "f1-visa": 1,
        "swe": 1,
    }


def test_roadmap_progress_validation_and_auth(eco):
    make_client, _ = eco
    alice = make_client("alice@example.com", "Alice")
    assert (
        alice.put(
            "/ecosystem/roadmap-progress/Not A Slug/step", json={"completed": True}
        ).status_code
        == 422
    )
    assert alice.put("/ecosystem/roadmap-progress/swe/step", json={}).status_code == 422

    anon = TestClient(alice.app)
    assert anon.get("/ecosystem/roadmap-progress").status_code == 401
    assert anon.get("/ecosystem/mentors").status_code == 401


# --------------------------------------------------------------------------
# Mentors
# --------------------------------------------------------------------------


def test_mentor_opt_in_visibility_filters_and_privacy(eco):
    make_client, _ = eco
    mentor = make_client("mentor-secret@example.com", "Mentor One")
    seeker = make_client("seeker@example.com", "Seeker")

    # Nobody is listed until they opt in — no seeded mentors.
    assert seeker.get("/ecosystem/mentors").json() == {"mentors": [], "count": 0}
    assert mentor.get("/ecosystem/mentors/me").status_code == 404

    created = mentor.post("/ecosystem/mentors/me", json=_mentor_payload())
    assert created.status_code == 201
    profile = created.json()
    assert profile["is_active"] is True
    assert profile["is_me"] is True
    assert profile["tracks"] == ["swe", "f1-visa"]
    # Privacy: no account email / user_id anywhere in the payload.
    assert "mentor-secret@example.com" not in created.text
    assert "email" not in profile
    assert "user_id" not in profile

    listed = seeker.get("/ecosystem/mentors").json()
    assert listed["count"] == 1
    assert listed["mentors"][0]["display_name"] == "Mentor One"
    assert listed["mentors"][0]["is_me"] is False
    assert listed["mentors"][0]["contact_preference"] == "Message me on LinkedIn: example-mentor"

    # Filters: track whitelist + f1 (both spellings).
    assert seeker.get("/ecosystem/mentors", params={"track": "swe"}).json()["count"] == 1
    assert seeker.get("/ecosystem/mentors", params={"track": "security"}).json()["count"] == 0
    assert seeker.get("/ecosystem/mentors", params={"f1": "true"}).json()["count"] == 1
    assert seeker.get("/ecosystem/mentors", params={"f1_experience": "false"}).json()["count"] == 0
    assert seeker.get("/ecosystem/mentors", params={"track": "nope"}).status_code == 422

    # Update in place (200, same id), then deactivate -> hidden everywhere
    # except the owner's own /mentors/me.
    updated = mentor.post("/ecosystem/mentors/me", json=_mentor_payload(bio="Updated bio."))
    assert updated.status_code == 200
    assert updated.json()["id"] == profile["id"]
    assert updated.json()["bio"] == "Updated bio."

    deactivated = mentor.delete("/ecosystem/mentors/me")
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert seeker.get("/ecosystem/mentors").json()["count"] == 0
    assert mentor.get("/ecosystem/mentors/me").json()["is_active"] is False

    # Re-posting reactivates.
    assert mentor.post("/ecosystem/mentors/me", json=_mentor_payload()).json()["is_active"]
    assert seeker.get("/ecosystem/mentors").json()["count"] == 1


def test_mentor_profile_validation(eco):
    make_client, _ = eco
    user = make_client("user@example.com", "User")
    assert (
        user.post(
            "/ecosystem/mentors/me", json=_mentor_payload(tracks=["underwater-basket"])
        ).status_code
        == 422
    )
    assert user.post("/ecosystem/mentors/me", json=_mentor_payload(tracks=[])).status_code == 422
    assert (
        user.post("/ecosystem/mentors/me", json=_mentor_payload(display_name="   ")).status_code
        == 422
    )
    assert (
        user.post("/ecosystem/mentors/me", json=_mentor_payload(bio="x" * 1001)).status_code == 422
    )
    # Duplicate tracks/identities are deduped, blanks dropped.
    ok = user.post(
        "/ecosystem/mentors/me",
        json=_mentor_payload(tracks=["swe", "swe"], identities=["HBCU", " HBCU ", ""]),
    )
    assert ok.status_code == 201
    assert ok.json()["tracks"] == ["swe"]
    assert ok.json()["identities"] == ["HBCU"]


# --------------------------------------------------------------------------
# Mentor requests
# --------------------------------------------------------------------------


def test_mentor_request_flow_accept_and_decline(eco):
    make_client, _ = eco
    mentor = make_client("mentor@example.com", "Mentor One")
    seeker = make_client("seeker@example.com", "Seeker Sam")
    other = make_client("other@example.com", "Other Olga")
    mentor_id = mentor.post("/ecosystem/mentors/me", json=_mentor_payload()).json()["id"]

    # Cannot request yourself; unknown mentor 404s.
    assert (
        mentor.post(f"/ecosystem/mentors/{mentor_id}/request", json={"message": "hi"}).status_code
        == 400
    )
    assert seeker.post("/ecosystem/mentors/9999/request", json={"message": "hi"}).status_code == 404

    sent = seeker.post(
        f"/ecosystem/mentors/{mentor_id}/request",
        json={"message": "  Could we talk about SWE internships?  "},
    )
    assert sent.status_code == 201
    request = sent.json()
    assert request["status"] == "pending"
    assert request["direction"] == "sent"
    assert request["mentor_display_name"] == "Mentor One"
    assert request["requester_name"] == "Seeker Sam"
    assert request["message"] == "Could we talk about SWE internships?"
    assert "seeker@example.com" not in sent.text
    assert "mentor@example.com" not in sent.text

    # Duplicate pending request is refused.
    assert (
        seeker.post(
            f"/ecosystem/mentors/{mentor_id}/request", json={"message": "again"}
        ).status_code
        == 409
    )

    # Both sides see it in the right bucket; a bystander sees neither.
    assert [r["id"] for r in seeker.get("/ecosystem/mentor-requests").json()["sent"]] == [
        request["id"]
    ]
    received = mentor.get("/ecosystem/mentor-requests").json()
    assert [r["id"] for r in received["received"]] == [request["id"]]
    assert received["received"][0]["direction"] == "received"
    assert other.get("/ecosystem/mentor-requests").json() == {"sent": [], "received": []}

    # Only the mentor decides.
    assert (
        seeker.patch(
            f"/ecosystem/mentor-requests/{request['id']}", json={"status": "accepted"}
        ).status_code
        == 403
    )
    accepted = mentor.patch(
        f"/ecosystem/mentor-requests/{request['id']}", json={"status": "accepted"}
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    # Repeating the same decision is a no-op; reversing it conflicts.
    assert (
        mentor.patch(
            f"/ecosystem/mentor-requests/{request['id']}", json={"status": "accepted"}
        ).status_code
        == 200
    )
    assert (
        mentor.patch(
            f"/ecosystem/mentor-requests/{request['id']}", json={"status": "declined"}
        ).status_code
        == 409
    )
    assert seeker.get("/ecosystem/mentor-requests").json()["sent"][0]["status"] == ("accepted")

    # A second seeker can be declined; invalid status values 422.
    second = other.post(f"/ecosystem/mentors/{mentor_id}/request", json={"message": "hello"}).json()
    assert (
        mentor.patch(
            f"/ecosystem/mentor-requests/{second['id']}", json={"status": "pending"}
        ).status_code
        == 422
    )
    declined = mentor.patch(
        f"/ecosystem/mentor-requests/{second['id']}", json={"status": "declined"}
    )
    assert declined.json()["status"] == "declined"

    # Deactivated mentors cannot receive new requests.
    mentor.delete("/ecosystem/mentors/me")
    assert (
        seeker.post(
            f"/ecosystem/mentors/{mentor_id}/request", json={"message": "hi again"}
        ).status_code
        == 404
    )


# --------------------------------------------------------------------------
# Agent tool + deterministic routing
# --------------------------------------------------------------------------


def test_agent_tool_get_roadmap_progress(eco):
    make_client, session_factory = eco
    alice = make_client("alice@example.com", "Alice")
    alice.put("/ecosystem/roadmap-progress/swe/dsa-foundations", json={"completed": True})
    alice.put("/ecosystem/roadmap-progress/swe/projects", json={"completed": True})
    alice.put("/ecosystem/roadmap-progress/security/networking", json={"completed": True})

    db = session_factory()
    try:
        user = db.query(User).filter_by(email="alice@example.com").one()

        result = agent_tools.execute_tool(db, user.id, "get_roadmap_progress", {})
        assert result["tool"] == "get_roadmap_progress"
        assert result["data"]["total_completed"] == 3
        assert result["data"]["counts_by_roadmap"] == {"security": 1, "swe": 2}
        swe = next(r for r in result["data"]["roadmaps"] if r["roadmap_id"] == "swe")
        assert [s["step_id"] for s in swe["completed_steps"]] == [
            "dsa-foundations",
            "projects",
        ]
        assert "3 step(s) completed" in result["summary"]

        scoped = agent_tools.get_roadmap_progress(db, user.id, roadmap_id="security")
        assert scoped["data"]["total_completed"] == 1
        assert scoped["data"]["counts_by_roadmap"] == {"security": 1}

        empty = agent_tools.get_roadmap_progress(db, user.id, roadmap_id="product")
        assert empty["data"]["total_completed"] == 0
        assert "No roadmap steps" in empty["summary"]

        # Registered for the LLM/transparency listing, args validated.
        assert "get_roadmap_progress" in {t["name"] for t in agent_tools.list_tools()}
        bad = agent_tools.execute_tool(db, user.id, "get_roadmap_progress", {"roadmap_id": 3})
        assert bad["error_type"] == "validation"

        # Deterministic routing: roadmap/progress questions hit the tool,
        # scoped when a roadmap is named.
        reply = agent_service.get_reply(db, user.id, "How is my roadmap progress?")
        assert reply["intent"] == "roadmap_progress"
        assert reply["tool"] == "get_roadmap_progress"
        assert "3 step(s) completed" in reply["content"]

        scoped_reply = agent_service.get_reply(
            db, user.id, "What's my progress on the security roadmap?"
        )
        assert scoped_reply["intent"] == "roadmap_progress"
        assert "security: 1 step(s) done" in scoped_reply["content"]
        assert "dsa-foundations" not in scoped_reply["content"]
    finally:
        db.close()
