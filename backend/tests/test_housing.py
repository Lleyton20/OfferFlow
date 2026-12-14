"""Housing / roommates / connections / cohorts.

Builds a standalone app mounting only the housing router (main.py
registration is separate), with the current user selected by an
X-Test-User header so multi-user privacy/isolation cases are direct.
"""

from datetime import date

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.api.housing import router as housing_router
from app.database import Base, get_db
from app.models.housing import RoommateProfile
from app.models.user import User
from app.services import housing_service


@pytest.fixture()
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'housing.db'}",
        connect_args={"check_same_thread": False},
    )
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    def override_current_user(x_test_user: str = Header(default="")):
        db = session_factory()
        try:
            user = db.query(User).filter(User.email == x_test_user).first()
            if user is None:
                raise HTTPException(status_code=401, detail="unknown test user")
            db.expunge(user)
            return user
        finally:
            db.close()

    app = FastAPI()
    app.include_router(housing_router)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user

    users = {}
    db = session_factory()
    for name in ("alice", "bob", "carol", "dave"):
        user = User(
            email=f"{name}@example.com",
            hashed_password="x",
            full_name=name.title(),
        )
        db.add(user)
        db.flush()
        users[name] = user.id
    db.commit()
    db.close()

    with TestClient(app) as client:
        yield client, users


def as_user(name):
    return {"X-Test-User": f"{name}@example.com"}


def make_profile(client, name, **overrides):
    payload = {
        "city": "Seattle",
        "company": "Acme",
        "start_date": "2027-06-01",
        "end_date": "2027-08-31",
        "budget_max_cents": 150000,
        "sleep_schedule": "early_bird",
        "cleanliness": 4,
        "guests_preference": "occasional",
        "languages": ["English", "Spanish"],
        "school": "Grambling State University",
        "contact_preference": f"DM {name} on Instagram",
        "cohort_visible": True,
    }
    payload.update(overrides)
    response = client.post("/housing/roommates/me", json=payload, headers=as_user(name))
    assert response.status_code in (200, 201), response.text
    return response.json()


def make_listing(client, name, **overrides):
    payload = {
        "city": "Seattle",
        "neighborhood": "Capitol Hill",
        "listing_type": "sublet",
        "price_cents": 120000,
        "available_from": "2027-06-01",
        "available_to": "2027-08-31",
        "furnished": True,
        "transit_notes": "10 min walk to light rail",
        "contact_preference": f"DM {name} on Instagram",
        "description": "Sunny room near campus buses.",
    }
    payload.update(overrides)
    response = client.post("/housing/listings", json=payload, headers=as_user(name))
    assert response.status_code == 201, response.text
    return response.json()


# --------------------------------------------------------------------------
# Scoring units
# --------------------------------------------------------------------------


def _profile(user_id, **overrides):
    values = {
        "user_id": user_id,
        "city": "Seattle",
        "start_date": date(2027, 6, 1),
        "end_date": date(2027, 8, 31),
        "budget_max_cents": 150000,
        "sleep_schedule": "early_bird",
        "cleanliness": 4,
        "guests_preference": "occasional",
        "languages": ["English", "Spanish"],
        "school": "Grambling State University",
    }
    values.update(overrides)
    return RoommateProfile(**values)


def test_score_requires_same_city_and_date_overlap():
    me = _profile(1)
    assert housing_service.score_match(me, _profile(2, city="Austin")) is None
    assert (
        housing_service.score_match(
            me, _profile(2, start_date=date(2027, 9, 1), end_date=date(2027, 11, 30))
        )
        is None
    )
    # City comparison is case/whitespace-insensitive; touching dates overlap.
    scored = housing_service.score_match(
        me,
        _profile(2, city=" seattle ", start_date=date(2027, 8, 31), end_date=date(2027, 9, 30)),
    )
    assert scored is not None
    assert scored[3] == 1  # one shared day


def test_score_perfect_match_and_ordering():
    me = _profile(1)
    perfect = housing_service.score_match(me, _profile(2))
    assert perfect is not None
    assert perfect[0] == 100.0
    assert "same school" in perfect[2]
    assert any("shared language" in reason for reason in perfect[2])

    weaker = housing_service.score_match(
        me,
        _profile(
            3,
            budget_max_cents=300000,
            sleep_schedule="night_owl",
            cleanliness=1,
            guests_preference="frequent",
            languages=["French"],
            school="Other University",
            start_date=date(2027, 8, 1),
        ),
    )
    assert weaker is not None
    assert weaker[0] < perfect[0]


def test_overlap_days_open_ended_and_season():
    assert (
        housing_service.overlap_days(date(2027, 6, 1), None, date(2027, 7, 1), date(2027, 7, 31))
        == 31
    )
    assert (
        housing_service.overlap_days(date(2027, 6, 1), date(2027, 6, 30), date(2027, 7, 1), None)
        == 0
    )
    assert housing_service.season_for_date(date(2027, 6, 1)) == "summer-2027"
    assert housing_service.season_for_date(date(2026, 12, 15)) == "winter-2027"
    assert housing_service.season_for_date(date(2027, 1, 10)) == "winter-2027"
    assert housing_service.season_for_date(date(2027, 9, 1)) == "fall-2027"


# --------------------------------------------------------------------------
# Listings
# --------------------------------------------------------------------------


def test_listing_contact_hidden_until_public_or_accepted(env):
    client, users = env
    listing = make_listing(client, "alice")

    seen = client.get(f"/housing/listings/{listing['id']}", headers=as_user("bob")).json()
    assert seen["contact_preference"] is None
    assert seen["contact_visible"] is False
    assert seen["contact_hint"] == "request connection"
    assert "address" not in seen

    own = client.get(f"/housing/listings/{listing['id']}", headers=as_user("alice")).json()
    assert own["contact_preference"] == "DM alice on Instagram"
    assert own["is_mine"] is True

    # Pending request does not unlock; accepting does.
    conn = client.post(
        "/housing/connections",
        json={"recipient_id": users["alice"], "kind": "friend", "message": "hi"},
        headers=as_user("bob"),
    )
    assert conn.status_code == 201, conn.text
    still = client.get(f"/housing/listings/{listing['id']}", headers=as_user("bob")).json()
    assert still["contact_preference"] is None
    accepted = client.patch(
        f"/housing/connections/{conn.json()['id']}",
        json={"status": "accepted"},
        headers=as_user("alice"),
    )
    assert accepted.status_code == 200, accepted.text
    unlocked = client.get(f"/housing/listings/{listing['id']}", headers=as_user("bob")).json()
    assert unlocked["contact_preference"] == "DM alice on Instagram"

    # A public-contact listing is visible to anyone.
    public = make_listing(client, "carol", contact_public=True)
    seen_public = client.get(f"/housing/listings/{public['id']}", headers=as_user("dave")).json()
    assert seen_public["contact_preference"] == "DM carol on Instagram"


def test_listing_search_filters(env):
    client, _users = env
    make_listing(client, "alice")
    make_listing(
        client,
        "bob",
        city="Austin",
        listing_type="room",
        price_cents=80000,
        available_from="2027-01-01",
        available_to="2027-03-31",
        furnished=False,
    )
    make_listing(client, "carol", price_cents=200000, available_to=None)

    def search(**params):
        response = client.get("/housing/listings", params=params, headers=as_user("dave"))
        assert response.status_code == 200, response.text
        return response.json()

    assert search()["count"] == 3
    assert search(city="seattle")["count"] == 2
    assert search(max_price_cents=130000)["count"] == 2
    assert search(listing_type="room")["count"] == 1
    assert search(furnished=True)["count"] == 2
    # Window overlapping only the Austin listing.
    assert search(available_from="2027-02-01", available_to="2027-02-28")["count"] == 1
    # Open-ended Seattle listing overlaps a late window; the bounded one does not.
    late = search(available_from="2027-12-01", available_to="2027-12-31")
    assert late["count"] == 1
    assert late["listings"][0]["available_to"] is None
    bad = client.get(
        "/housing/listings",
        params={"available_from": "2027-08-01", "available_to": "2027-07-01"},
        headers=as_user("dave"),
    )
    assert bad.status_code == 422


def test_listing_isolation_and_inactive_hidden(env):
    client, _users = env
    listing = make_listing(client, "alice")

    patch = client.patch(
        f"/housing/listings/{listing['id']}",
        json={"price_cents": 1},
        headers=as_user("bob"),
    )
    assert patch.status_code == 404
    delete = client.delete(f"/housing/listings/{listing['id']}", headers=as_user("bob"))
    assert delete.status_code == 404

    deactivated = client.patch(
        f"/housing/listings/{listing['id']}",
        json={"is_active": False},
        headers=as_user("alice"),
    )
    assert deactivated.status_code == 200
    assert (
        client.get(f"/housing/listings/{listing['id']}", headers=as_user("bob")).status_code == 404
    )
    mine = client.get("/housing/listings/mine", headers=as_user("alice")).json()
    assert mine["count"] == 1
    assert mine["listings"][0]["is_active"] is False
    assert client.get("/housing/listings", headers=as_user("bob")).json()["count"] == 0

    assert (
        client.delete(f"/housing/listings/{listing['id']}", headers=as_user("alice")).status_code
        == 204
    )
    assert client.get("/housing/listings/mine", headers=as_user("alice")).json()["count"] == 0


# --------------------------------------------------------------------------
# Roommate profile + matches
# --------------------------------------------------------------------------


def test_roommate_profile_crud(env):
    client, _users = env
    assert client.get("/housing/roommates/me", headers=as_user("alice")).status_code == 404

    created = make_profile(client, "alice")
    assert created["contact_preference"] == "DM alice on Instagram"
    assert created["is_me"] is True

    updated = client.patch(
        "/housing/roommates/me", json={"cleanliness": 5}, headers=as_user("alice")
    )
    assert updated.status_code == 200
    assert updated.json()["cleanliness"] == 5

    bad_dates = client.patch(
        "/housing/roommates/me",
        json={"end_date": "2027-01-01"},
        headers=as_user("alice"),
    )
    assert bad_dates.status_code == 422

    deactivated = client.delete("/housing/roommates/me", headers=as_user("alice"))
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    matches = client.get("/housing/roommates/matches", headers=as_user("alice"))
    assert matches.status_code == 409


def test_matches_ordering_gates_and_contact_privacy(env):
    client, _users = env
    make_profile(client, "alice")
    make_profile(client, "bob")  # identical to alice -> top score
    make_profile(
        client,
        "carol",
        budget_max_cents=300000,
        sleep_schedule="night_owl",
        cleanliness=1,
        languages=["French"],
        school="Other University",
        start_date="2027-08-01",
    )
    make_profile(client, "dave", city="Austin")  # wrong city, excluded

    response = client.get("/housing/roommates/matches", headers=as_user("alice"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2
    assert body["matches"][0]["profile"]["display_name"] == "Bob"
    assert body["matches"][0]["score"] > body["matches"][1]["score"]
    assert body["matches"][0]["overlap_days"] == 92
    # Contact stays hidden without an accepted connection.
    assert body["matches"][0]["profile"]["contact_preference"] is None
    assert body["matches"][0]["profile"]["contact_visible"] is False

    # No profile yet -> 404 with guidance.
    fresh = client.get("/housing/roommates/matches", headers=as_user("dave"))
    assert fresh.status_code == 200  # dave has an (Austin) profile, just no matches
    assert fresh.json()["count"] == 0


# --------------------------------------------------------------------------
# Connections + blocking
# --------------------------------------------------------------------------


def test_connection_lifecycle_and_duplicates(env):
    client, users = env
    self_req = client.post(
        "/housing/connections",
        json={"recipient_id": users["alice"], "kind": "friend"},
        headers=as_user("alice"),
    )
    assert self_req.status_code == 400

    conn = client.post(
        "/housing/connections",
        json={"recipient_id": users["bob"], "kind": "roommate", "message": "roomies?"},
        headers=as_user("alice"),
    )
    assert conn.status_code == 201, conn.text
    conn_id = conn.json()["id"]
    assert conn.json()["direction"] == "sent"
    assert conn.json()["other_name"] == "Bob"

    duplicate = client.post(
        "/housing/connections",
        json={"recipient_id": users["bob"], "kind": "roommate"},
        headers=as_user("alice"),
    )
    assert duplicate.status_code == 409
    reverse = client.post(
        "/housing/connections",
        json={"recipient_id": users["alice"], "kind": "roommate"},
        headers=as_user("bob"),
    )
    assert reverse.status_code == 409
    # The other kind is a separate row.
    friend = client.post(
        "/housing/connections",
        json={"recipient_id": users["bob"], "kind": "friend"},
        headers=as_user("alice"),
    )
    assert friend.status_code == 201

    # Requester cannot accept their own request.
    wrong_side = client.patch(
        f"/housing/connections/{conn_id}",
        json={"status": "accepted"},
        headers=as_user("alice"),
    )
    assert wrong_side.status_code == 403

    declined = client.patch(
        f"/housing/connections/{conn_id}",
        json={"status": "declined"},
        headers=as_user("bob"),
    )
    assert declined.status_code == 200
    assert declined.json()["status"] == "declined"
    reverse_decision = client.patch(
        f"/housing/connections/{conn_id}",
        json={"status": "accepted"},
        headers=as_user("bob"),
    )
    assert reverse_decision.status_code == 409

    # A declined pair can be re-requested (row revives as pending).
    retry = client.post(
        "/housing/connections",
        json={"recipient_id": users["bob"], "kind": "roommate", "message": "again"},
        headers=as_user("alice"),
    )
    assert retry.status_code == 201
    assert retry.json()["id"] == conn_id
    assert retry.json()["status"] == "pending"

    listed = client.get("/housing/connections", headers=as_user("bob")).json()
    assert len(listed["received"]) == 2
    assert listed["sent"] == []


def test_block_prevents_requests_and_hides_content(env):
    client, users = env
    make_profile(client, "alice")
    make_profile(client, "bob")
    bob_listing = make_listing(client, "bob")

    blocked = client.post(
        "/housing/connections/block",
        json={"user_id": users["bob"]},
        headers=as_user("alice"),
    )
    assert blocked.status_code == 200, blocked.text
    assert blocked.json()["status"] == "blocked"

    # Neither direction can send a new request, either kind.
    for sender, recipient in (("alice", "bob"), ("bob", "alice")):
        for kind in ("roommate", "friend"):
            response = client.post(
                "/housing/connections",
                json={"recipient_id": users[recipient], "kind": kind},
                headers=as_user(sender),
            )
            assert response.status_code == 403, (sender, kind, response.text)

    # Bob disappears from Alice's matches and listings, and vice versa.
    assert client.get("/housing/roommates/matches", headers=as_user("alice")).json()["count"] == 0
    assert client.get("/housing/listings", headers=as_user("alice")).json()["count"] == 0
    assert (
        client.get(f"/housing/listings/{bob_listing['id']}", headers=as_user("alice")).status_code
        == 404
    )
    assert client.get("/housing/roommates/matches", headers=as_user("bob")).json()["count"] == 0


# --------------------------------------------------------------------------
# Cohorts
# --------------------------------------------------------------------------


def test_cohort_opt_in_members_and_post_gate(env):
    client, _users = env
    make_profile(client, "alice")  # cohort_visible, Seattle, summer-2027
    make_profile(client, "bob", cohort_visible=False)  # member of city, not listed
    make_profile(client, "carol", start_date="2027-09-01", end_date="2027-11-30")
    # dave has no profile at all.

    response = client.get("/housing/cohorts/Seattle/summer-2027", headers=as_user("alice"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["member_count"] == 1
    assert body["members"][0]["display_name"] == "Alice"
    assert body["members"][0]["is_me"] is True
    assert body["posts"] == []

    # Bob (active Seattle profile, not cohort_visible) may read/post but is
    # not listed as a member.
    bob_view = client.get("/housing/cohorts/seattle/summer-2027", headers=as_user("bob"))
    assert bob_view.status_code == 200
    assert bob_view.json()["member_count"] == 1

    # No profile -> no cohort access, read or post.
    assert (
        client.get("/housing/cohorts/Seattle/summer-2027", headers=as_user("dave")).status_code
        == 403
    )
    denied_post = client.post(
        "/housing/cohorts/Seattle/summer-2027/posts",
        json={"title": "hi", "body": "hello"},
        headers=as_user("dave"),
    )
    assert denied_post.status_code == 403

    # Wrong-city profile -> no access.
    assert (
        client.get("/housing/cohorts/Austin/summer-2027", headers=as_user("alice")).status_code
        == 403
    )
    # Bad season slug -> 422.
    assert (
        client.get("/housing/cohorts/Seattle/summer27", headers=as_user("alice")).status_code == 422
    )

    post = client.post(
        "/housing/cohorts/Seattle/summer-2027/posts",
        json={"title": "Meetup?", "body": "Coffee Saturday?", "event_date": "2027-06-05"},
        headers=as_user("alice"),
    )
    assert post.status_code == 201, post.text
    assert post.json()["author_name"] == "Alice"
    posts = client.get("/housing/cohorts/Seattle/summer-2027/posts", headers=as_user("bob")).json()
    assert posts["count"] == 1
    assert posts["posts"][0]["title"] == "Meetup?"


def test_cohort_blocked_author_posts_and_member_hidden(env):
    client, users = env
    make_profile(client, "alice")
    make_profile(client, "bob")
    client.post(
        "/housing/cohorts/Seattle/summer-2027/posts",
        json={"title": "Bob post", "body": "hello cohort"},
        headers=as_user("bob"),
    )
    client.post(
        "/housing/connections/block",
        json={"user_id": users["bob"]},
        headers=as_user("alice"),
    )
    body = client.get("/housing/cohorts/Seattle/summer-2027", headers=as_user("alice")).json()
    assert [member["display_name"] for member in body["members"]] == ["Alice"]
    assert body["posts"] == []
    # Bob still sees his own post and membership from his side, minus Alice.
    bob_body = client.get("/housing/cohorts/Seattle/summer-2027", headers=as_user("bob")).json()
    assert [member["display_name"] for member in bob_body["members"]] == ["Bob"]
    assert bob_body["post_count"] == 1
