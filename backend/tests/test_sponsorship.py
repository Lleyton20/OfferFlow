import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services import job_sources
from app.services.job_sources import RawJob, SourceFetch
from app.services.sponsorship import classify_posting, lookup_employer, normalize_company

NOW = datetime.now(timezone.utc)


# --- Classifier --------------------------------------------------------------


@pytest.mark.parametrize(
    ("company", "description", "status"),
    [
        # Explicit no sponsorship, several phrasings.
        ("Acme", "We will not sponsor visas now or in the future.", "excluded"),
        ("Acme", "No visa sponsorship is available for this role.", "excluded"),
        ("Acme", "Candidates are not eligible for immigration sponsorship.", "excluded"),
        ("Acme", "Sponsorship: No", "excluded"),
        (
            "Acme",
            "Must be legally authorized to work in the US without sponsorship "
            "now or in the future.",
            "excluded",
        ),
        ("Acme", "Permanent work authorization is required.", "excluded"),
        # Citizenship / U.S. Person / ITAR / clearance.
        ("Acme", "U.S. citizens only.", "excluded"),
        ("Acme", "Open to citizens or permanent residents only.", "excluded"),
        ("DefenseCo", "Must be a U.S. Person; work is subject to ITAR.", "excluded"),
        ("DefenseCo", "This role involves export-controlled technology.", "excluded"),
        ("Acme", "An active security clearance is required.", "excluded"),
        # F-1 / CPT / OPT excluded.
        ("Acme", "F-1 students are not eligible for this internship.", "excluded"),
        ("Acme", "CPT/OPT candidates will not be considered.", "excluded"),
        # Friendly language.
        ("Acme", "Visa sponsorship is available for this role.", "friendly"),
        ("Acme", "Sponsorship: Yes", "friendly"),
        ("Acme", "We sponsor H-1B visas for qualified candidates.", "friendly"),
        ("Acme", "CPT and OPT welcome; international students encouraged to apply.", "friendly"),
        # Silent posting, known vs unknown employer.
        ("Microsoft", "Build cloud services with Python.", "h1b_history"),
        ("Acme", "Build APIs with Python and React.", "unstated"),
        ("Acme", None, "unstated"),
    ],
)
def test_classify_posting(company, description, status):
    result = classify_posting(company, "Software Engineer Intern", description)
    assert result.status == status
    assert result.f1_cpt_open is (status != "excluded")
    if status in ("excluded", "friendly", "h1b_history"):
        assert result.evidence
    else:
        assert result.evidence is None
        assert result.label == "Sponsorship unstated"


def test_exclusion_wins_over_friendly_and_history():
    # Role-specific exclusion beats company boilerplate and dataset history.
    result = classify_posting(
        "Microsoft",
        "Software Engineer Intern",
        "We sponsor H-1B visas generally. No sponsorship is available for this internship.",
    )
    assert result.status == "excluded"
    assert result.label == "Posting excludes sponsorship"
    assert "No sponsorship" in result.evidence


def test_friendly_beats_history_and_labels():
    result = classify_posting("Microsoft", "SWE Intern", "Visa sponsorship is available.")
    assert (result.status, result.label) == ("friendly", "Sponsorship mentioned")
    history = classify_posting("Microsoft", "SWE Intern", "Build services.")
    assert (history.status, history.label) == ("h1b_history", "Sponsors H-1B (history)")
    assert "verify on posting" in history.evidence  # curated seed, honestly labeled


@pytest.mark.parametrize(
    ("company", "expected"),
    [
        ("Amazon.com, Inc.", "Amazon"),
        ("Google LLC", "Google"),
        ("Alphabet", "Google"),
        ("Meta Platforms, Inc.", "Meta"),
        ("Amazon Web Services", "Amazon"),
        ("JPMorgan Chase & Co.", "JPMorgan Chase"),
        ("The Goldman Sachs Group, Inc.", "Goldman Sachs"),
        ("Totally Unknown Startup", None),
    ],
)
def test_company_normalization_and_aliases(company, expected):
    record = lookup_employer(company)
    assert (record.company if record else None) == expected


def test_normalize_company():
    assert normalize_company("Amazon.com, Inc.") == "amazon"
    assert normalize_company("Google LLC") == "google"
    # USCIS petitioner-name variants resolve to the same key as postings.
    assert normalize_company("JPMORGAN CHASE & CO") == normalize_company("JPMorgan Chase")
    assert normalize_company("Ernst & Young LLP") == normalize_company("Ernst and Young")
    assert normalize_company("BANK OF AMERICA, N.A.") == "bank of america"
    assert normalize_company("Anthropic, PBC") == "anthropic"
    assert normalize_company("I.B.M. Corporation") == "ibm"
    assert normalize_company("McDonald's Corporation") == "mcdonalds"
    assert normalize_company("U.S. Bancorp") == "us bancorp"  # leading "us" is kept
    assert normalize_company("Oracle America, Inc.") == normalize_company("Oracle America")


# --- USCIS import script -----------------------------------------------------


def test_import_uscis_csv_aggregates_and_keeps_real_counts(tmp_path):
    script = Path(__file__).resolve().parent.parent / "scripts" / "import_uscis_h1b.py"
    spec = importlib.util.spec_from_file_location("import_uscis_h1b", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    csv_path = tmp_path / "h1b.csv"
    csv_path.write_text(
        "Fiscal Year,Employer (Petitioner) Name,Petitioner City,Initial Approval,"
        "Initial Denial,Continuing Approval,Continuing Denial\n"
        "2025,EXAMPLE CORP,Seattle,10,1,5,0\n"
        "2025,EXAMPLE CORP,Austin,3,0,2,0\n"
        "2025,GOOGLE LLC,Mountain View,100,2,50,1\n"
        "2025,ZERO LLC,Nowhere,0,4,0,0\n"
    )
    dataset, report = module.import_csv(csv_path)
    by_company = {e["company"]: e for e in dataset["employers"]}
    assert by_company["EXAMPLE CORP"]["approvals"] == 20
    assert by_company["EXAMPLE CORP"]["denials"] == 1
    assert by_company["GOOGLE LLC"]["approvals"] == 150
    assert by_company["GOOGLE LLC"]["year"] == 2025
    assert "USCIS" in by_company["GOOGLE LLC"]["source"]
    assert "ZERO LLC" not in by_company
    assert report.errors == []


# --- API ---------------------------------------------------------------------


@pytest.fixture()
def cron(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    return {"X-Cron-Secret": "test-secret"}


def _seed(client, cron, monkeypatch):
    jobs = [
        RawJob(
            source="greenhouse",
            external_id="mix:excluded",
            company="Acme",
            title="Software Engineer Intern",
            url="https://jobs.example.com/excluded",
            job_type="internship",
            posted_at=NOW - timedelta(days=1),
            description="Python. We will not sponsor visas now or in the future.",
        ),
        RawJob(
            source="greenhouse",
            external_id="mix:friendly",
            company="Globex",
            title="Software Engineer Intern",
            url="https://jobs.example.com/friendly",
            job_type="internship",
            posted_at=NOW - timedelta(days=1),
            description="Python. Visa sponsorship is available.",
        ),
        RawJob(
            source="greenhouse",
            external_id="mix:history",
            company="Microsoft",
            title="Software Engineer Intern",
            url="https://jobs.example.com/history",
            job_type="internship",
            posted_at=NOW - timedelta(days=1),
            description="Python and cloud services.",
        ),
        RawJob(
            source="greenhouse",
            external_id="mix:unstated",
            company="Initech",
            title="Software Engineer Intern",
            url="https://jobs.example.com/unstated",
            job_type="internship",
            posted_at=NOW - timedelta(days=1),
            description="Python and React.",
        ),
    ]
    source = SourceFetch(name="greenhouse:mix", run=lambda client_, now: list(jobs))
    monkeypatch.setattr(job_sources, "configured_sources", lambda: [source])
    response = client.post("/internal/jobs/refresh", headers=cron)
    assert response.status_code == 200


def test_recommendations_carry_sponsorship_and_f1_filter(auth_client, cron, monkeypatch):
    _seed(auth_client, cron, monkeypatch)
    recs = auth_client.get("/jobs/recommendations").json()
    by_company = {r["job"]["company"]: r["job"]["sponsorship"] for r in recs}
    assert by_company["Acme"]["status"] == "excluded"
    assert by_company["Acme"]["f1_cpt_open"] is False
    assert by_company["Globex"]["status"] == "friendly"
    assert by_company["Microsoft"]["status"] == "h1b_history"
    assert by_company["Initech"] == {
        "status": "unstated",
        "label": "Sponsorship unstated",
        "evidence": None,
        "f1_cpt_open": True,
    }

    filtered = auth_client.get("/jobs/recommendations", params={"f1_cpt_only": "true"}).json()
    companies = {r["job"]["company"] for r in filtered}
    assert "Acme" not in companies
    assert {"Globex", "Microsoft", "Initech"} <= companies
    assert all(r["job"]["sponsorship"]["f1_cpt_open"] for r in filtered)


def test_saved_jobs_carry_sponsorship_badge(auth_client, cron, monkeypatch):
    _seed(auth_client, cron, monkeypatch)
    recs = auth_client.get("/jobs/recommendations").json()
    acme = next(r["job"] for r in recs if r["job"]["company"] == "Acme")
    assert auth_client.post(f"/jobs/{acme['id']}/save").status_code == 204

    saved = auth_client.get("/jobs/saved").json()
    assert len(saved) == 1
    assert saved[0]["sponsorship"]["status"] == "excluded"
    assert saved[0]["sponsorship"]["label"] == "Posting excludes sponsorship"
    assert saved[0]["sponsorship"]["evidence"]


def test_stats_include_sponsorship_counts(auth_client, cron, monkeypatch):
    _seed(auth_client, cron, monkeypatch)
    stats = auth_client.get("/jobs/stats").json()
    assert stats["active"] == 4
    assert stats["sponsorship"] == {
        "excluded": 1,
        "friendly": 1,
        "h1b_history": 1,
        "unstated": 1,
    }
