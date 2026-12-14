from datetime import datetime, timedelta, timezone

import pytest

from app.services import job_sources
from app.services.flow_service import parse_resume_projects
from app.services.job_sources import RawJob, SourceFetch

NOW = datetime.now(timezone.utc)


def _raw(external_id, title, company, description=None, days_ago=1, **extra):
    return RawJob(
        source="greenhouse",
        external_id=external_id,
        company=company,
        title=title,
        url=f"https://jobs.example.com/{external_id}",
        job_type="internship",
        description=description,
        posted_at=NOW - timedelta(days=days_ago),
        **extra,
    )


@pytest.fixture()
def seeded(auth_client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    jobs = [
        _raw(
            "flow:1",
            "Software Engineer Intern",
            "Stripe",
            description="Python and React on payments. Visa sponsorship is available.",
            location="Remote",
        ),
        _raw(
            "flow:2",
            "Software Engineer Intern",
            "SilentCo",
            description="Python services for clinics.",
            days_ago=2,
        ),
        _raw(
            "flow:3",
            "Software Engineer Intern",
            "ExcludedCo",
            description="Python role. No sponsorship available for this position.",
        ),
        _raw(
            "flow:4",
            "Software Engineer Intern",
            "StaleCo",
            description="Python role posted long ago.",
            days_ago=30,
        ),
        _raw(
            "flow:5",
            "Backend Software Engineer Intern",
            "Stripe",
            description="Python APIs.",
            days_ago=2,
        ),
    ]
    monkeypatch.setattr(
        job_sources,
        "configured_sources",
        lambda: [SourceFetch(name="greenhouse:flow", run=lambda client, now: list(jobs))],
    )
    response = auth_client.post("/internal/jobs/refresh", headers={"X-Cron-Secret": "test-secret"})
    assert response.status_code == 200
    auth_client.patch("/auth/me/preferences", json={"job_keywords": ["python"]})
    return auth_client


def _queue(client):
    response = client.get("/flow/queue")
    assert response.status_code == 200
    return response.json()


def test_queue_requires_auth(client):
    assert client.get("/flow/queue").status_code == 401


def test_queue_ranks_fresh_f1_open_roles_and_excludes_the_rest(seeded):
    queue = _queue(seeded)
    assert queue["fresh_window_days"] == 14
    companies = [item["job"]["company"] for item in queue["items"]]
    # Sponsorship-friendly + keyword match ranks first; the explicit
    # exclusion and the 30-day-old posting never enter the queue.
    assert companies[0] == "Stripe"
    assert "ExcludedCo" not in companies
    assert "StaleCo" not in companies
    assert "SilentCo" in companies

    top = queue["items"][0]
    assert top["job"]["sponsorship"]["status"] == "friendly"
    assert top["job"]["sponsorship"]["f1_cpt_open"] is True
    assert top["stay_score"]["score"] is not None
    assert any("python" in reason for reason in top["reasons"])
    # No resume on file: an honest prompt instead of invented projects.
    assert top["project_picks"] == []
    assert "Projects section" in top["projects_prompt"]
    # Draft is built from real fields and not yet edited.
    assert "Stripe" in top["draft_answer"]
    assert top["draft_edited"] is False

    silent = next(i for i in queue["items"] if i["job"]["company"] == "SilentCo")
    assert silent["job"]["sponsorship"]["status"] == "unstated"
    assert silent["stay_score"]["score"] is None  # unknown company: no guessing


def test_approve_creates_tracked_application_once(seeded):
    job_id = _queue(seeded)["items"][0]["job"]["id"]

    approved = seeded.post(f"/flow/{job_id}/approve")
    assert approved.status_code == 200
    body = approved.json()
    assert body["apply_url"] == "https://jobs.example.com/flow:1"
    assert body["already_approved"] is False

    applications = seeded.get("/applications").json()
    assert len(applications) == 1
    assert applications[0]["id"] == body["application_id"]
    assert applications[0]["company"] == "Stripe"
    assert applications[0]["job_url"] == body["apply_url"]
    assert "Flow Agent" in applications[0]["notes"]

    # Idempotent, and the card leaves the queue.
    again = seeded.post(f"/flow/{job_id}/approve").json()
    assert again["already_approved"] is True
    assert again["application_id"] == body["application_id"]
    assert len(seeded.get("/applications").json()) == 1
    assert all(i["job"]["id"] != job_id for i in _queue(seeded)["items"])

    # An approved card can no longer be skipped or edited.
    assert seeded.post(f"/flow/{job_id}/skip", json={"reason": "other"}).status_code == 409
    assert seeded.patch(f"/flow/{job_id}/draft", json={"draft_text": "x"}).status_code == 409


def test_skip_excludes_and_downranks_similar(seeded):
    items = _queue(seeded)["items"]
    stripe_ids = [i["job"]["id"] for i in items if i["job"]["company"] == "Stripe"]
    assert len(stripe_ids) == 2
    silent_before = next(i for i in items if i["job"]["company"] == "SilentCo")

    skipped = seeded.post(f"/flow/{stripe_ids[0]}/skip", json={"reason": "company"})
    assert skipped.status_code == 200
    assert skipped.json() == {
        "job_id": stripe_ids[0],
        "status": "skipped",
        "reason": "company",
    }

    after = _queue(seeded)["items"]
    assert all(i["job"]["id"] != stripe_ids[0] for i in after)
    # The other Stripe role is downranked below the silent company now.
    remaining_stripe = next(i for i in after if i["job"]["company"] == "Stripe")
    silent_after = next(i for i in after if i["job"]["company"] == "SilentCo")
    assert remaining_stripe["score"] < silent_after["score"]
    assert silent_after["score"] == silent_before["score"]

    # Bad reasons and unknown jobs are rejected.
    assert seeded.post(f"/flow/{stripe_ids[1]}/skip", json={"reason": "meh"}).status_code == 422
    assert seeded.post("/flow/99999/skip", json={"reason": "other"}).status_code == 404


def test_edit_draft_persists_in_queue(seeded):
    job_id = _queue(seeded)["items"][0]["job"]["id"]
    edited = seeded.patch(
        f"/flow/{job_id}/draft", json={"draft_text": "  My own words about Stripe.  "}
    )
    assert edited.status_code == 200
    assert edited.json()["draft_text"] == "My own words about Stripe."

    card = next(i for i in _queue(seeded)["items"] if i["job"]["id"] == job_id)
    assert card["draft_answer"] == "My own words about Stripe."
    assert card["draft_edited"] is True


def test_parse_resume_projects_reads_titles_only():
    text = "\n".join(
        [
            "Jane Student",
            "PROJECTS",
            "RelayPost | TypeScript, Fastify",
            "- Reliable webhook delivery with retries.",
            "StayValid — FastAPI, React",
            "A document expiry tracker for students.",
            "EDUCATION",
            "State University",
        ]
    )
    assert parse_resume_projects(text) == ["RelayPost", "StayValid"]
    assert parse_resume_projects("No sections here") == []
