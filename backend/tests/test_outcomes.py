"""Outcomes Wall: opt-in public wins, anonymity, flag moderation."""

WIN = {
    "display_name": "Test User",
    "is_anonymous": False,
    "school": "Grambling State University",
    "company": "Stripe",
    "role": "Software Engineer Intern",
    "season": "Summer 2027",
    "outcome_type": "internship",
    "note": "CPT approved, starting in May.",
}


def _register(client, email):
    response = client.post(
        "/auth/register",
        json={
            "email": email,
            "password": "password123",
            "full_name": "Other User",
            "birthday": "2000-01-01",
        },
    )
    assert response.status_code in (200, 201)
    return client


def test_wall_starts_empty_and_public(client):
    response = client.get("/outcomes")
    assert response.status_code == 200
    assert response.json() == {"items": [], "count": 0}


def test_posting_requires_auth(client):
    assert client.post("/outcomes", json=WIN).status_code == 401
    assert client.get("/outcomes/mine").status_code == 401


def test_opt_in_create_appears_on_public_wall(auth_client):
    created = auth_client.post("/outcomes", json=WIN)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "visible"
    assert body["display_name"] == "Test User"

    # Public list needs no auth and exposes no account identifiers.
    auth_client.cookies.clear()
    wall = auth_client.get("/outcomes").json()
    assert wall["count"] == 1
    item = wall["items"][0]
    assert item["company"] == "Stripe"
    assert item["season"] == "Summer 2027"
    assert "user_id" not in item
    assert "status" not in item


def test_anonymous_post_hides_name_everywhere(auth_client):
    created = auth_client.post(
        "/outcomes",
        json={**WIN, "display_name": "Secret Name", "is_anonymous": True},
    )
    assert created.status_code == 201
    assert created.json()["display_name"] is None
    assert created.json()["is_anonymous"] is True

    wall = auth_client.get("/outcomes").json()
    assert wall["items"][0]["display_name"] is None
    assert "Secret Name" not in str(wall)


def test_validation(auth_client):
    # Name required unless anonymous.
    assert auth_client.post("/outcomes", json={**WIN, "display_name": "  "}).status_code == 422
    # Season must look like "Summer 2027" (case/spacing normalized).
    assert auth_client.post("/outcomes", json={**WIN, "season": "2027"}).status_code == 422
    ok = auth_client.post("/outcomes", json={**WIN, "season": " summer  2027 "})
    assert ok.status_code == 201
    assert ok.json()["season"] == "Summer 2027"
    # Wins only: no interview-stage posts, no blank company.
    assert (
        auth_client.post("/outcomes", json={**WIN, "outcome_type": "interview"}).status_code == 422
    )
    assert auth_client.post("/outcomes", json={**WIN, "company": "   "}).status_code == 422
    assert auth_client.post("/outcomes", json={**WIN, "note": "x" * 281}).status_code == 422


def test_edit_and_delete_own_only(auth_client):
    win_id = auth_client.post("/outcomes", json=WIN).json()["id"]

    edited = auth_client.patch(f"/outcomes/{win_id}", json={**WIN, "company": "Ramp"})
    assert edited.status_code == 200
    assert edited.json()["company"] == "Ramp"

    # A second user cannot edit or delete it (404, same as missing).
    _register(auth_client, "other@example.com")
    assert auth_client.patch(f"/outcomes/{win_id}", json=WIN).status_code == 404
    assert auth_client.delete(f"/outcomes/{win_id}").status_code == 404
    assert auth_client.get("/outcomes").json()["count"] == 1

    # The owner can delete; then it leaves the wall.
    auth_client.post(
        "/auth/login", json={"email": "student@example.com", "password": "password123"}
    )
    assert auth_client.delete(f"/outcomes/{win_id}").status_code == 204
    assert auth_client.get("/outcomes").json()["count"] == 0
    assert auth_client.get("/outcomes/mine").json() == []


def test_flag_hides_pending_review_and_edit_does_not_restore(auth_client):
    win_id = auth_client.post("/outcomes", json=WIN).json()["id"]

    # Owners cannot flag their own win.
    assert auth_client.post(f"/outcomes/{win_id}/flag", json={}).status_code == 400

    _register(auth_client, "reporter@example.com")
    flagged = auth_client.post(f"/outcomes/{win_id}/flag", json={"reason": "Looks fake"})
    assert flagged.status_code == 200
    assert flagged.json() == {"id": win_id, "status": "flagged"}
    # Hidden from the public wall right away; re-flagging is a 404.
    assert auth_client.get("/outcomes").json()["count"] == 0
    assert auth_client.post(f"/outcomes/{win_id}/flag", json={}).status_code == 404

    # The owner still sees it, marked flagged, and editing keeps it off
    # the wall until a moderator restores it (docs/outcomes-wall.md).
    auth_client.post(
        "/auth/login", json={"email": "student@example.com", "password": "password123"}
    )
    mine = auth_client.get("/outcomes/mine").json()
    assert [w["status"] for w in mine] == ["flagged"]
    edited = auth_client.patch(f"/outcomes/{win_id}", json={**WIN, "note": "Edited"})
    assert edited.json()["status"] == "flagged"
    assert auth_client.get("/outcomes").json()["count"] == 0


def test_demo_account_cannot_post(client):
    assert client.post("/auth/demo").status_code in (200, 201)
    response = client.post("/outcomes", json=WIN)
    assert response.status_code == 403
    assert client.get("/outcomes").json()["count"] == 0
