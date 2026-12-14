"""Intelligence feed: visa news ingest, live openings/SSE/alerts, opportunities.

Standalone app mounting only the intelligence router (main.py registration
is separate), with the current user selected by an X-Test-User header, as
in test_housing.py. Federal Register payloads are fixtures — no network.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.api.intelligence import router as intelligence_router
from app.database import Base, get_db
from app.models.intelligence import AlertRule, NewsItem
from app.models.job import JobPosting
from app.models.user import User
from app.services import agent_tools, intelligence_service, live_service
from app.services.job_service import RefreshStats

NOW = datetime.now(timezone.utc)

FR_FIXTURE = {
    "count": 3,
    "results": [
        {
            "title": "Optional Practical Training Fees",
            "document_number": "2026-20660",
            "publication_date": "2026-10-08",
            "abstract": (
                "This rule proposes new fees for Optional Practical Training (OPT). "
                "The fees would apply for each F-1 nonimmigrant student. "
                "A third sentence that must not appear in the summary."
            ),
            "html_url": "https://www.federalregister.gov/documents/2026/10/08/2026-20660/x",
            "agencies": [{"slug": "homeland-security-department"}],
            "effective_on": None,
            "type": "Proposed Rule",
        },
        {
            "title": "H-1B Specialty Occupation Registration",
            "document_number": "2026-20001",
            "publication_date": "2026-09-01",
            "abstract": "USCIS announces the H-1B registration period for employers.",
            "html_url": "https://www.federalregister.gov/documents/2026/09/01/2026-20001/x",
            "agencies": [{"slug": "u-s-citizenship-and-immigration-services"}],
            "effective_on": "2026-09-15",
            "type": "Notice",
        },
        {
            # Unusable: no document number.
            "title": "Broken Document",
            "document_number": "",
            "publication_date": "2026-09-01",
            "abstract": "Missing its id.",
            "html_url": "https://www.federalregister.gov/documents/broken",
            "agencies": [],
            "effective_on": None,
            "type": "Notice",
        },
    ],
}


@pytest.fixture()
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'intelligence.db'}",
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
    app.include_router(intelligence_router)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user

    db = session_factory()
    users = {}
    for name in ("alice", "bob"):
        user = User(email=f"{name}@example.com", hashed_password="x", full_name=name.title())
        db.add(user)
        db.flush()
        users[name] = user.id
    db.commit()
    db.close()

    with TestClient(app) as client:
        yield client, users, session_factory


def as_user(name):
    return {"X-Test-User": f"{name}@example.com"}


def add_job(session_factory, **overrides):
    fields = {
        "source": "greenhouse",
        "external_id": f"job-{overrides.get('title', 'x')}",
        "company": "Acme",
        "title": "Software Engineering Intern",
        "location": "Remote",
        "url": "https://example.com/jobs/1",
        "job_type": "internship",
        "category": "Engineering",
        "description": "Build things with Python.",
        "tags": [],
        "posted_at": NOW,
        "first_seen_at": NOW,
        "last_seen_at": NOW,
        "is_active": True,
    }
    fields.update(overrides)
    db = session_factory()
    job = JobPosting(**fields)
    db.add(job)
    db.commit()
    db.refresh(job)
    job_id = job.id
    db.close()
    return job_id


# --- News classification / summary ------------------------------------------


@pytest.mark.parametrize(
    ("title", "abstract", "category"),
    [
        ("STEM OPT Extension Reporting", "F-1 students on STEM OPT must report.", "stem-opt"),
        ("Curricular Practical Training", "CPT authorization for F-1 students.", "cpt"),
        ("Optional Practical Training Fees", "Fees for OPT for F-1 students.", "opt"),
        ("H-1B Registration", "Employers register H-1B specialty occupation workers.", "h1b"),
        ("F-1 Student Status", "SEVP updates for nonimmigrant students.", "f1-status"),
        ("Visa Bulletin Update", "Final action dates and priority dates move.", "visa-bulletin"),
        ("Employment Authorization Documents", "EAD renewal rules change.", "policy"),
    ],
)
def test_classify_news_categories(title, abstract, category):
    found, who = intelligence_service.classify_news(title, abstract)
    assert found == category
    assert who  # never empty


def test_classify_news_who_affected():
    _, who = intelligence_service.classify_news(
        "Optional Practical Training Fees", "Fees apply to each F-1 student on OPT."
    )
    assert "F-1 students on OPT" in who
    assert "F-1 students" in who


def test_extractive_summary_first_two_sentences_verbatim():
    abstract = FR_FIXTURE["results"][0]["abstract"]
    summary = intelligence_service.extractive_summary(abstract)
    assert summary == (
        "This rule proposes new fees for Optional Practical Training (OPT). "
        "The fees would apply for each F-1 nonimmigrant student."
    )
    assert intelligence_service.extractive_summary(None) == ""
    assert intelligence_service.extractive_summary("  ") == ""


def test_relevance_gate_drops_passing_mentions():
    assert intelligence_service.is_relevant("H-1B Registration", "Employers may register.")
    assert intelligence_service.is_relevant("TPS Designation", "Temporary protected status.")
    assert not intelligence_service.is_relevant(
        "Notice of Revised Environmental Policy Act Procedures",
        "DHS updates its environmental review procedures.",
    )
    doc = {
        "title": "Heightened Requirements for Foreign Importers of Record",
        "document_number": "2026-22735",
        "publication_date": "2026-11-06",
        "abstract": "CBP proposes importer verification requirements.",
        "html_url": "https://www.federalregister.gov/documents/x",
    }
    assert intelligence_service.parse_fr_document(doc) is None


def test_build_fr_params_agency_slugs():
    params = intelligence_service.build_fr_params("H-1B", per_page=5)
    assert ("conditions[term]", "H-1B") in params
    assert ("conditions[agencies][]", "u-s-citizenship-and-immigration-services") in params
    assert ("conditions[agencies][]", "homeland-security-department") in params
    assert ("order", "newest") in params


# --- News ingest --------------------------------------------------------------


def test_refresh_news_ingest_dedupe_and_update(env):
    _, _, session_factory = env
    db = session_factory()
    # Same fixture returned for every term: cross-term dedupe must hold.
    stats = intelligence_service.refresh_news(
        db, fetcher=lambda term: FR_FIXTURE, terms=("OPT", "H-1B"), sleep=lambda _: None
    )
    assert stats.fetched == 6
    assert stats.added == 2
    assert stats.skipped == 4  # 2 broken + 2 cross-term duplicates
    assert stats.errors == {}

    items = intelligence_service.list_news(db)
    assert [item.external_id for item in items] == ["2026-20660", "2026-20001"]
    assert items[0].category == "opt"
    assert items[1].category == "h1b"
    assert items[1].effective_date.isoformat() == "2026-09-15"
    assert "third sentence" not in items[0].summary

    # Re-refresh updates in place instead of duplicating.
    stats = intelligence_service.refresh_news(
        db, fetcher=lambda term: FR_FIXTURE, terms=("OPT",), sleep=lambda _: None
    )
    assert stats.added == 0
    assert stats.updated == 2
    assert db.query(NewsItem).count() == 2
    db.close()


def test_refresh_news_backoff_and_term_isolation(env):
    _, _, session_factory = env
    db = session_factory()
    attempts = {"flaky": 0}
    sleeps = []

    def fetcher(term):
        if term == "flaky":
            attempts["flaky"] += 1
            if attempts["flaky"] < 3:
                raise RuntimeError("boom")
            return FR_FIXTURE
        raise RuntimeError("always down")

    stats = intelligence_service.refresh_news(
        db, fetcher=fetcher, terms=("flaky", "down"), sleep=sleeps.append
    )
    assert stats.added == 2
    assert attempts["flaky"] == 3
    assert sleeps[:2] == [0.5, 1.0]  # exponential backoff
    assert "down" in stats.errors
    db.close()


def test_news_endpoint_filter_and_disclaimer(env):
    client, _, session_factory = env
    db = session_factory()
    intelligence_service.refresh_news(
        db, fetcher=lambda term: FR_FIXTURE, terms=("OPT",), sleep=lambda _: None
    )
    db.close()

    response = client.get("/intelligence/news", headers=as_user("alice"))
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert "not legal advice" in body["disclaimer"]

    response = client.get("/intelligence/news?category=h1b", headers=as_user("alice"))
    assert [item["external_id"] for item in response.json()["items"]] == ["2026-20001"]

    response = client.get("/intelligence/news?category=nope", headers=as_user("alice"))
    assert response.status_code == 422


# --- Live openings ------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "track"),
    [
        ("Software Engineering Intern", "swe"),
        ("Machine Learning Engineer Intern", "ml"),
        ("Data Scientist Intern", "ds"),
        ("Data Engineering Intern", "ds"),
        ("Security Engineering Intern", "security"),
        ("Product Manager Intern", "pm"),
        ("Marketing Intern", None),
    ],
)
def test_classify_track(title, track):
    assert live_service.classify_track(title) == track


def test_live_filter_track_and_f1(env):
    client, _, session_factory = env
    add_job(
        session_factory,
        title="Software Engineering Intern",
        external_id="a",
        url="https://example.com/a",
    )
    add_job(
        session_factory,
        title="Machine Learning Intern",
        external_id="b",
        url="https://example.com/b",
        description="We provide visa sponsorship for this role.",
    )
    add_job(
        session_factory,
        title="Software Engineering Intern",
        external_id="c",
        url="https://example.com/c",
        company="Defense Co",
        description="Must be a U.S. citizen. No sponsorship available.",
    )
    add_job(
        session_factory,
        title="Software Engineering Intern",
        external_id="old",
        url="https://example.com/old",
        first_seen_at=NOW - timedelta(days=30),
    )

    body = client.get("/intelligence/live", headers=as_user("alice")).json()
    assert body["count"] == 3  # 30-day-old posting is outside the window
    assert body["window_days"] == 7

    body = client.get("/intelligence/live?track=ml", headers=as_user("alice")).json()
    assert [item["title"] for item in body["items"]] == ["Machine Learning Intern"]
    assert body["items"][0]["sponsorship"]["status"] == "friendly"
    assert body["items"][0]["f1_open"] is True

    body = client.get("/intelligence/live?f1_open=false", headers=as_user("alice")).json()
    assert [item["company"] for item in body["items"]] == ["Defense Co"]
    assert body["items"][0]["sponsorship"]["status"] == "excluded"

    body = client.get("/intelligence/live?track=SWE&f1_open=true", headers=as_user("alice")).json()
    assert body["count"] == 1

    response = client.get("/intelligence/live?track=nope", headers=as_user("alice"))
    assert response.status_code == 422


def test_live_stats(env):
    client, _, session_factory = env
    add_job(session_factory, external_id="today", url="https://example.com/today")
    add_job(
        session_factory,
        external_id="old",
        url="https://example.com/old",
        first_seen_at=NOW - timedelta(days=3),
    )
    body = client.get("/intelligence/stats", headers=as_user("alice")).json()
    assert body["openings_today"] == 1
    assert body["sources_monitored"] >= 1
    assert body["last_checked_at"] is not None


def test_refresh_live_returns_new_postings(env):
    _, _, session_factory = env
    add_job(session_factory, external_id="before", url="https://example.com/before")
    db = session_factory()

    def fake_refresh(session):
        session.add(
            JobPosting(
                source="lever",
                external_id="new",
                company="New Co",
                title="Data Scientist Intern",
                url="https://example.com/new",
                job_type="internship",
                tags=[],
                first_seen_at=NOW,
                last_seen_at=NOW,
                is_active=True,
            )
        )
        session.commit()
        return RefreshStats(added=1, updated=0, deactivated=0, sources={"lever:x": 1})

    result = live_service.refresh_live(db, refresh_fn=fake_refresh)
    assert result.new_count == 1
    assert result.new_postings[0]["company"] == "New Co"
    assert result.new_postings[0]["track"] == "ds"
    db.close()


# --- SSE ----------------------------------------------------------------------


def test_format_sse_frame():
    frame = live_service.format_sse("opening", {"id": 7, "title": "X"}, event_id=7)
    assert frame == 'event: opening\nid: 7\ndata: {"id": 7, "title": "X"}\n\n'
    assert live_service.format_heartbeat().startswith("event: heartbeat\n")


def test_sse_stream_endpoint(env):
    client, _, session_factory = env
    first_id = add_job(session_factory, external_id="s1", url="https://example.com/s1")
    second_id = add_job(
        session_factory,
        external_id="s2",
        url="https://example.com/s2",
        title="Data Scientist Intern",
    )
    with client.stream(
        "GET",
        f"/intelligence/live/stream?since_id={first_id}&poll_seconds=0.05&max_duration=0.3",
        headers=as_user("alice"),
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        text = "".join(response.iter_text())
    assert "event: ready" in text
    assert "event: opening" in text
    assert f"id: {second_id}" in text
    assert "Data Scientist Intern" in text


# --- Alert rules ----------------------------------------------------------------


def test_alert_crud_and_ownership(env):
    client, _, _ = env
    created = client.post(
        "/intelligence/alerts",
        json={"track": "swe", "f1_open_only": True, "keywords": [" Python ", ""]},
        headers=as_user("alice"),
    )
    assert created.status_code == 201
    rule = created.json()
    assert rule["keywords"] == ["Python"]
    assert rule["is_active"] is True

    assert client.get("/intelligence/alerts", headers=as_user("alice")).json()["count"] == 1
    assert client.get("/intelligence/alerts", headers=as_user("bob")).json()["count"] == 0

    patched = client.patch(
        f"/intelligence/alerts/{rule['id']}",
        json={"is_active": False},
        headers=as_user("alice"),
    )
    assert patched.json()["is_active"] is False

    # Another user cannot touch Alice's rule.
    assert (
        client.patch(
            f"/intelligence/alerts/{rule['id']}",
            json={"is_active": True},
            headers=as_user("bob"),
        ).status_code
        == 404
    )
    assert (
        client.delete(f"/intelligence/alerts/{rule['id']}", headers=as_user("bob")).status_code
        == 404
    )
    assert (
        client.delete(f"/intelligence/alerts/{rule['id']}", headers=as_user("alice")).status_code
        == 204
    )


def test_matches_alert():
    opening = {
        "company": "Acme",
        "title": "Software Engineering Intern",
        "category": "Engineering",
        "tags": ["python"],
        "track": "swe",
        "f1_open": True,
    }
    assert live_service.matches_alert(
        AlertRule(user_id=1, track="swe", f1_open_only=True, keywords=["python"], is_active=True),
        opening,
    )
    assert not live_service.matches_alert(
        AlertRule(user_id=1, track="ml", f1_open_only=False, keywords=[], is_active=True),
        opening,
    )
    assert not live_service.matches_alert(
        AlertRule(user_id=1, track=None, f1_open_only=False, keywords=["rust"], is_active=True),
        opening,
    )
    assert not live_service.matches_alert(
        AlertRule(user_id=1, track="swe", f1_open_only=True, keywords=[], is_active=False),
        opening,
    )
    excluded = {**opening, "f1_open": False}
    assert not live_service.matches_alert(
        AlertRule(user_id=1, track=None, f1_open_only=True, keywords=[], is_active=True),
        excluded,
    )


# --- Opportunities --------------------------------------------------------------


def test_opportunities_seed_idempotent_and_filters(env):
    client, _, session_factory = env
    db = session_factory()
    first = intelligence_service.seed_opportunities(db)
    second = intelligence_service.seed_opportunities(db)
    assert first["total"] >= 20
    assert first["added"] == first["total"]
    assert second == {"added": 0, "updated": first["total"], "total": first["total"]}
    db.close()

    body = client.get("/intelligence/opportunities", headers=as_user("alice")).json()
    assert body["count"] == first["total"]
    assert "verify" in body["disclaimer"]
    # Deadlines are labeled verify, never guessed.
    assert all(item["deadline"] is None for item in body["items"])
    assert all("verify" in (item["deadline_note"] or "").lower() for item in body["items"])

    hackathons = client.get(
        "/intelligence/opportunities?kind=hackathon", headers=as_user("alice")
    ).json()
    assert hackathons["count"] >= 2
    assert all(item["kind"] == "hackathon" for item in hackathons["items"])

    hbcu = client.get("/intelligence/opportunities?hbcu=true", headers=as_user("alice")).json()
    assert hbcu["count"] >= 3
    assert all(item["eligibility"]["hbcu"] for item in hbcu["items"])

    f1 = client.get("/intelligence/opportunities?f1=true", headers=as_user("alice")).json()
    assert all(item["eligibility"]["f1"] != "restricted" for item in f1["items"])
    assert f1["count"] < body["count"]  # at least one restricted entry is filtered out

    swe = client.get("/intelligence/opportunities?track=swe", headers=as_user("alice")).json()
    assert swe["count"] >= 5
    assert (
        client.get("/intelligence/opportunities?kind=nope", headers=as_user("alice")).status_code
        == 422
    )


def test_opportunities_seed_file_shape():
    entries = intelligence_service.load_opportunity_seed()
    assert len(entries) >= 20
    urls = [entry["url"] for entry in entries]
    assert len(set(urls)) == len(urls)
    for entry in entries:
        assert entry["kind"] in ("scholarship", "fellowship", "hackathon")
        assert entry["url"].startswith("https://")
        assert entry["eligibility"]["f1"] in ("open", "verify", "restricted")
        assert "tracks" in entry["eligibility"]


# --- Agent tool -----------------------------------------------------------------


def test_get_visa_news_tool(env):
    _, users, session_factory = env
    db = session_factory()
    intelligence_service.refresh_news(
        db, fetcher=lambda term: FR_FIXTURE, terms=("OPT",), sleep=lambda _: None
    )

    result = agent_tools.execute_tool(db, users["alice"], "get_visa_news", {"limit": 5})
    assert result["tool"] == "get_visa_news"
    assert result["data"]["count"] == 2
    assert "Optional Practical Training Fees" in result["summary"]
    assert "not legal advice" in result["summary"]

    filtered = agent_tools.execute_tool(db, users["alice"], "get_visa_news", {"category": "h1b"})
    assert filtered["data"]["count"] == 1

    invalid = agent_tools.execute_tool(db, users["alice"], "get_visa_news", {"category": "nope"})
    assert invalid["error_type"] == "validation"

    assert "get_visa_news" in {tool["name"] for tool in agent_tools.list_tools()}
    db.close()


def test_news_item_json_roundtrip(env):
    # who_affected / eligibility JSON columns survive a write-read cycle.
    _, _, session_factory = env
    db = session_factory()
    intelligence_service.refresh_news(
        db, fetcher=lambda term: FR_FIXTURE, terms=("OPT",), sleep=lambda _: None
    )
    item = intelligence_service.list_news(db, category="opt")[0]
    assert json.loads(json.dumps(item.who_affected)) == item.who_affected
    db.close()
