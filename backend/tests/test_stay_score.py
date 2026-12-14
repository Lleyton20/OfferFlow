"""Public Stay Score endpoint (GET /stay-score).

The router is mounted on a throwaway app here rather than imported through
app.main, so these tests pin the endpoint's own contract: no auth, per-IP
rate limit, honest null score for unknown companies, and the postings
aggregate.
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import stay_score
from app.database import get_db
from app.models.job import JobPosting
from app.rate_limit import RateLimiter
from app.services.sponsorship import EmployerRecord

DISCLAIMER = "History is not a guarantee — verify sponsorship on the posting. Not legal advice."


@pytest.fixture()
def session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'stay_score.db'}", connect_args={"check_same_thread": False}
    )
    JobPosting.__table__.create(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def client(session_factory):
    stay_score.stay_score_limiter.reset()
    app = FastAPI()
    app.include_router(stay_score.router)

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    stay_score.stay_score_limiter.reset()


def _seed_posting(session_factory, company, description, *, is_active=True, external_id=None):
    db = session_factory()
    try:
        db.add(
            JobPosting(
                source="test",
                external_id=external_id or f"{company}:{description[:24]}:{is_active}",
                company=company,
                title="Software Engineer Intern",
                url="https://jobs.example.com/posting",
                job_type="internship",
                description=description,
                tags=[],
                is_active=is_active,
            )
        )
        db.commit()
    finally:
        db.close()


def test_known_company_seed_score_no_auth(client):
    # No Authorization header, no cookie: the endpoint is public.
    response = client.get("/stay-score", params={"company": "Microsoft"})
    assert response.status_code == 200
    body = response.json()
    assert body["company"] == "Microsoft"
    assert body["matched_company"] == "Microsoft"
    assert body["status"] == "h1b_history"
    assert body["label"] == "Sponsors H-1B (history)"
    assert "known H-1B sponsor" in body["evidence"]
    assert "curated seed" in body["evidence"]  # honestly labeled, not dressed up
    # Seed-only record: flat base, no invented approval count.
    assert body["stay_score"] == stay_score.SEED_BASE_SCORE == 70
    assert body["approvals"] is None
    assert body["approvals_year"] is None
    assert body["denials"] is None
    assert body["data_kind"] == "curated_seed"  # seed-only, labeled as such
    assert body["source"] == "curated seed — verify on posting"
    assert body["postings"] == {"active": 0, "excluded": 0, "friendly": 0, "unstated": 0}
    assert "Seed-only" in body["methodology"]
    assert "no approval numbers are invented" in body["methodology"]
    assert "CPT" in body["cpt_opt_note"]
    assert body["how_it_works"]
    assert body["disclaimer"] == DISCLAIMER


def test_alias_resolves_to_canonical_company(client):
    body = client.get("/stay-score", params={"company": "Google LLC"}).json()
    assert body["company"] == "Google LLC"  # queried name echoed as given
    assert body["matched_company"] == "Google"
    assert body["status"] == "h1b_history"
    assert body["stay_score"] == 70


def test_unknown_company_honest_null(client):
    body = client.get("/stay-score", params={"company": "Totally Unknown Startup"}).json()
    assert body["company"] == "Totally Unknown Startup"
    assert body["matched_company"] is None
    assert body["status"] == "unknown"
    assert body["label"] == "No H-1B history in our dataset"
    assert body["evidence"] is None
    assert body["stay_score"] is None  # never guessed
    assert body["approvals"] is None
    assert body["denials"] is None
    assert body["data_kind"] is None
    assert body["source"] is None
    assert body["postings"] == {"active": 0, "excluded": 0, "friendly": 0, "unstated": 0}
    assert "No score" in body["methodology"]
    assert "not evidence" in body["methodology"]
    assert body["disclaimer"] == DISCLAIMER


def test_unknown_company_friendly_postings_still_no_score(client, session_factory):
    # Friendly posting wording is reported, but without dataset history the
    # score stays null rather than being built on one posting.
    _seed_posting(session_factory, "Acme Labs", "Visa sponsorship is available for this role.")
    body = client.get("/stay-score", params={"company": "Acme"}).json()
    assert body["status"] == "unknown"
    assert body["stay_score"] is None
    assert body["postings"] == {"active": 1, "excluded": 0, "friendly": 1, "unstated": 0}


def test_postings_aggregate_counts_and_neutral_mix(client, session_factory):
    _seed_posting(
        session_factory, "Microsoft", "Build cloud services. Visa sponsorship is available."
    )
    _seed_posting(
        session_factory, "Microsoft Corporation", "We will not sponsor visas for this role."
    )
    # Silent posting from a known sponsor: counts as unstated (the posting
    # itself says nothing), diluting the adjustment.
    _seed_posting(session_factory, "Microsoft", "Build cloud services with Python.")
    # Inactive and other-company postings never count.
    _seed_posting(
        session_factory, "Microsoft", "No visa sponsorship is available.", is_active=False
    )
    _seed_posting(session_factory, "Globex", "Visa sponsorship is available.")

    body = client.get("/stay-score", params={"company": "Microsoft"}).json()
    assert body["postings"] == {"active": 3, "excluded": 1, "friendly": 1, "unstated": 1}
    # round(20 * (1 - 1) / 3) == 0: the mix is neutral, base score stands.
    assert body["stay_score"] == 70


def test_postings_aggregate_matches_alias_company_names(client, session_factory):
    # A posting filed under an alias counts for the canonical company.
    _seed_posting(session_factory, "Alphabet", "Build search infrastructure with Python.")
    body = client.get("/stay-score", params={"company": "Google"}).json()
    assert body["postings"] == {"active": 1, "excluded": 0, "friendly": 0, "unstated": 1}


def test_friendly_postings_raise_and_exclusions_lower(client, session_factory):
    _seed_posting(session_factory, "Microsoft", "Visa sponsorship is available.")
    _seed_posting(session_factory, "Microsoft", "Build cloud services with Python.")
    body = client.get("/stay-score", params={"company": "Microsoft"}).json()
    assert body["postings"] == {"active": 2, "excluded": 0, "friendly": 1, "unstated": 1}
    assert body["stay_score"] == 70 + 10  # round(20 * 1 / 2)


def test_excluding_postings_lower_score(client, session_factory):
    _seed_posting(session_factory, "Microsoft", "No visa sponsorship is available.")
    _seed_posting(session_factory, "Microsoft", "Build cloud services with Python.")
    body = client.get("/stay-score", params={"company": "Microsoft"}).json()
    assert body["postings"] == {"active": 2, "excluded": 1, "friendly": 0, "unstated": 1}
    assert body["stay_score"] == 70 - 10


def test_adjustment_is_bounded():
    all_friendly = stay_score.PostingsSummary(active=50, friendly=50)
    all_excluded = stay_score.PostingsSummary(active=50, excluded=50)
    assert stay_score._postings_adjustment(all_friendly) == 20
    assert stay_score._postings_adjustment(all_excluded) == -20
    assert stay_score._postings_adjustment(stay_score.PostingsSummary()) == 0


def test_real_approvals_use_log_scaled_base(client, monkeypatch):
    record = EmployerRecord(
        company="Example Corp",
        approvals=1234,
        year=2024,
        source="USCIS H-1B Employer Data Hub",
        denials=16,
        initial_approvals=1000,
        continuing_approvals=234,
        initial_denials=11,
        continuing_denials=5,
    )
    monkeypatch.setattr(stay_score, "lookup_employer", lambda company: record)
    body = client.get("/stay-score", params={"company": "Example Corp"}).json()
    assert body["matched_company"] == "Example Corp"
    assert body["approvals"] == 1234
    assert body["approvals_year"] == 2024
    assert body["denials"] == 16
    assert body["initial_approvals"] == 1000
    assert body["continuing_approvals"] == 234
    assert body["initial_denials"] == 11
    assert body["continuing_denials"] == 5
    assert body["data_kind"] == "uscis"
    assert body["source"] == "USCIS H-1B Employer Data Hub"
    # Counts + fiscal year + source ride along with the score.
    assert "1,234 H-1B approvals in FY2024 · USCIS H-1B Employer Data Hub" in body["evidence"]
    assert body["stay_score"] == 86  # round(40 + 15 * log10(1234))
    assert "log-scaled" in body["methodology"]
    assert "1,000 initial + 234 continuing" in body["methodology"]
    assert "not part of the formula" in body["methodology"]  # denials: context only


def test_base_score_log_scale_and_cap():
    def record(approvals):
        return EmployerRecord(company="X", approvals=approvals, year=2025, source="USCIS")

    assert stay_score._base_score(record(None)) == 70  # seed-only flat base
    assert stay_score._base_score(record(0)) == 40  # real zero floors, not seed 70
    assert stay_score._base_score(record(1)) == 40
    assert stay_score._base_score(record(2)) == 45  # small counts stay low
    assert stay_score._base_score(record(10)) == 55
    assert stay_score._base_score(record(100)) == 70
    assert stay_score._base_score(record(1000)) == 85
    assert stay_score._base_score(record(10_000_000)) == 95  # capped


def test_rate_limit_shape(client, monkeypatch):
    # The shipped budget is 60/hour per IP; shrink it to prove the 429 shape.
    assert stay_score.stay_score_limiter.limit == 60
    assert stay_score.stay_score_limiter.window == 3600
    monkeypatch.setattr(stay_score, "stay_score_limiter", RateLimiter(limit=2, window_seconds=3600))

    assert client.get("/stay-score", params={"company": "Microsoft"}).status_code == 200
    assert client.get("/stay-score", params={"company": "Google"}).status_code == 200
    limited = client.get("/stay-score", params={"company": "Apple"})
    assert limited.status_code == 429
    assert limited.json() == {"detail": "Too many requests. Please try again shortly."}
    assert int(limited.headers["Retry-After"]) > 0


def test_company_param_required_and_not_blank(client):
    assert client.get("/stay-score").status_code == 422
    assert client.get("/stay-score", params={"company": "   "}).status_code == 422


def test_final_score_clamped_to_100(client, session_factory, monkeypatch):
    # Huge real counts (base capped at 95) + all-friendly postings (+20)
    # would exceed 100 without the clamp.
    record = EmployerRecord(company="Example Corp", approvals=10_000_000, year=2024, source="USCIS")
    monkeypatch.setattr(stay_score, "lookup_employer", lambda company: record)
    _seed_posting(session_factory, "Example Corp", "Visa sponsorship is available.")
    body = client.get("/stay-score", params={"company": "Example Corp"}).json()
    assert body["stay_score"] == 100
