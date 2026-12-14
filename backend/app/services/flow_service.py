"""Flow Agent approval queue: fresh, F-1-open roles ranked for one user,
each with a drafted answer the user approves, edits, or skips.

Everything here is deterministic and explainable, like job discovery:
ranking reuses ``job_service`` profile/scoring, sponsorship wording comes
from ``services/sponsorship.py``, and the Stay Score reuses the exact
scoring helpers behind ``GET /stay-score``. Nothing is auto-submitted:
approving only creates a tracked application and hands back the official
apply link for the user to finish themselves.

Freshness: a posting counts as fresh when it was posted (or, when the
source gives no posted date, first seen here) within ``FRESH_WINDOW_DAYS``.
Explicit sponsorship exclusions never enter the queue; silent postings do,
labeled unstated, because silence is not an exclusion.
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.stay_score import _base_score, _postings_adjustment, _postings_summary
from app.models.application import Application
from app.models.flow import FlowDecision
from app.models.job import JobInteraction, JobPosting
from app.models.resume import Resume
from app.models.user import User
from app.schemas.application import ApplicationCreate
from app.services import application_service, job_service
from app.services.sponsorship import classify_posting, lookup_employer, normalize_company

FRESH_WINDOW_DAYS = 14
# Candidate pool scanned per queue build, newest first. Bounds the work of
# classifying descriptions; older postings fall out of the fresh window
# long before this cap matters at current volumes.
MAX_CANDIDATES = 500
MAX_PER_COMPANY = 2

SKIP_REASONS: list[tuple[str, str]] = [
    ("not_my_track", "Not my track"),
    ("location", "Location doesn't work"),
    ("company", "Not interested in this company"),
    ("sponsorship_concern", "Sponsorship concern"),
    ("already_applied_elsewhere", "Already applied another way"),
    ("other", "Other"),
]

# Sponsorship signal moves a card up: a posting that mentions sponsorship
# is worth more of the user's limited applications than a silent one.
_SPONSORSHIP_BONUS = {"friendly": 3.0, "h1b_history": 2.0, "unstated": 0.0}
# Skip learning v1: each past skip downranks similar postings still in the
# queue. The skipped posting itself is excluded outright.
_SKIP_COMPANY_PENALTY = 4.0
_SKIP_TRACK_PENALTY = 2.0
_SKIP_LOCATION_PENALTY = 2.0

PROJECTS_PROMPT = (
    "No projects could be read from your resume yet. Add a Projects section "
    "to your resume (Resumes page) and Flow will suggest which ones to lead "
    "with for each role."
)


@dataclass
class FlowCardData:
    job: JobPosting
    score: float
    reasons: list[str]
    sponsorship: object  # SponsorshipResult
    stay_score: dict
    project_picks: list[dict]
    projects_prompt: str | None
    draft_answer: str
    draft_edited: bool


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _stay_score(db: Session, company: str, cache: dict[str, dict]) -> dict:
    key = normalize_company(company)
    if key in cache:
        return cache[key]
    record = lookup_employer(company)
    if record is None:
        result = {
            "score": None,
            "label": "No H-1B history in our dataset",
            "evidence": None,
        }
    else:
        postings = _postings_summary(db, company, record)
        score = max(0, min(100, _base_score(record) + _postings_adjustment(postings)))
        if record.approvals is not None:
            year = f", {record.year}" if record.year else ""
            evidence = (
                f"{record.company}: {record.approvals:,} H-1B approvals ({record.source}{year})"
            )
        else:
            evidence = f"{record.company} is a known H-1B sponsor ({record.source})"
        result = {"score": score, "label": "Sponsors H-1B (history)", "evidence": evidence}
    cache[key] = result
    return result


_HEADING_RE = re.compile(r"^[A-Z][A-Z /&\-]{2,}$")
_BULLET_PREFIXES = ("•", "-", "*", "–", "·")


def parse_resume_projects(extracted_text: str) -> list[str]:
    """Project names from a resume's Projects section, in resume order.

    Only lines that read as titles (short, not bullets, not sentences)
    count, and only the part before a ``|``/``—``/``:`` separator is kept
    as the name. Returns [] when there is no readable Projects section —
    callers prompt the user instead of inventing projects.
    """
    lines = [line.strip() for line in (extracted_text or "").splitlines()]
    start = next(
        (i for i, line in enumerate(lines) if line.lower().rstrip(":") == "projects"),
        None,
    )
    if start is None:
        return []
    names: list[str] = []
    for line in lines[start + 1 :]:
        if not line:
            continue
        if _HEADING_RE.match(line):
            break
        if line.startswith(_BULLET_PREFIXES) or len(line) > 80 or line.endswith("."):
            continue
        name = re.split(r"\s*[|—–]\s*|\s*:\s*", line, maxsplit=1)[0].strip()
        if 2 <= len(name) <= 60 and name not in names:
            names.append(name)
        if len(names) >= 10:
            break
    return names


def _project_picks(
    projects: list[str], haystack: str, skills: set[str]
) -> tuple[list[dict], str | None]:
    if not projects:
        return [], PROJECTS_PROMPT
    ranked = []
    for index, name in enumerate(projects):
        tokens = {t for t in re.findall(r"[a-z][a-z+#]*", name.lower()) if len(t) > 2}
        hits = sorted(t for t in tokens if t in haystack or t in skills)
        ranked.append((len(hits), -index, name, hits))
    ranked.sort(reverse=True)
    picks = [
        {
            "name": name,
            "reason": (
                f"Matches this posting on {', '.join(hits[:3])}"
                if hits
                else "From your resume's Projects section"
            ),
        }
        for _, _, name, hits in ranked[:3]
    ]
    return picks, None


def draft_answer(user: User, job: JobPosting, matched_skills: list[str]) -> str:
    """A deterministic "why this company" draft built only from real
    profile/posting fields. Clauses with no data behind them are omitted."""
    sentences = [f"I'm interested in the {job.title} role at {job.company}."]
    if user.university and user.grad_year:
        sentences.append(f"I'm a student at {user.university} graduating in {user.grad_year}.")
    elif user.university:
        sentences.append(f"I'm a student at {user.university}.")
    elif user.grad_year:
        sentences.append(f"I graduate in {user.grad_year}.")
    if matched_skills:
        sentences.append(
            f"My background includes {', '.join(matched_skills[:4])}, which "
            "lines up with what this posting asks for."
        )
    if job.location:
        sentences.append(f"The {job.location} location works for me.")
    sentences.append("I'd welcome the chance to talk about how I could contribute to the team.")
    return " ".join(sentences)


def build_queue(db: Session, user: User, limit: int = 10) -> list[FlowCardData]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=FRESH_WINDOW_DAYS)
    profile = job_service.build_profile(db, user)

    decisions = {
        d.job_id: d for d in db.scalars(select(FlowDecision).where(FlowDecision.user_id == user.id))
    }
    dismissed = {
        i.job_id
        for i in db.scalars(
            select(JobInteraction).where(
                JobInteraction.user_id == user.id,
                JobInteraction.state.in_(("dismissed", "applied")),
            )
        )
    }

    # Skip learning signals, from this user's own past skips.
    skipped_jobs = [d for d in decisions.values() if d.status == "skipped"]
    skip_company_counts: Counter = Counter()
    skip_categories: Counter = Counter()
    skip_locations: Counter = Counter()
    if skipped_jobs:
        past = {
            job.id: job
            for job in db.scalars(
                select(JobPosting).where(JobPosting.id.in_([d.job_id for d in skipped_jobs]))
            )
        }
        for decision in skipped_jobs:
            past_job = past.get(decision.job_id)
            if past_job is None:
                continue
            skip_company_counts[normalize_company(past_job.company)] += 1
            if decision.skip_reason == "not_my_track" and past_job.category:
                skip_categories[past_job.category.lower()] += 1
            if decision.skip_reason == "location" and past_job.location:
                skip_locations[past_job.location.lower()] += 1

    candidates = list(
        db.scalars(
            select(JobPosting)
            .where(
                JobPosting.is_active.is_(True),
                JobPosting.job_type.in_(profile.job_types),
                JobPosting.first_seen_at >= cutoff,
            )
            .order_by(JobPosting.first_seen_at.desc(), JobPosting.id.desc())
            .limit(MAX_CANDIDATES)
        )
    )

    latest_resume = db.scalar(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
    )
    projects = parse_resume_projects(latest_resume.extracted_text) if latest_resume else []

    scored: list[tuple[float, JobPosting, list[str], object, str, list[str]]] = []
    for job in candidates:
        decision = decisions.get(job.id)
        if decision is not None and decision.status in ("approved", "skipped"):
            continue
        if job.id in dismissed:
            continue
        if (
            job.url in profile.applied_urls
            or (
                job.company.lower(),
                job.title.lower(),
            )
            in profile.applied
        ):
            continue
        posted = _aware(job.posted_at or job.first_seen_at)
        if posted < cutoff:
            continue
        sponsorship = classify_posting(job.company, job.title, job.description)
        if not sponsorship.f1_cpt_open:
            continue

        features = job_service.extract_features(
            job.company, job.title, job.category, job.description, job.last_seen_at
        )
        score, reasons = job_service.score_job(job, features, profile, now)
        score += _SPONSORSHIP_BONUS.get(sponsorship.status, 0.0)
        if sponsorship.status == "friendly":
            reasons.append("Posting mentions sponsorship")
        elif sponsorship.status == "h1b_history":
            reasons.append("Employer has H-1B sponsorship history")
        else:
            reasons.append("Sponsorship unstated — verify on the posting")
        age_days = max(0, (now - posted).days)
        if age_days > 3:
            reasons.append(f"Posted {age_days} days ago")
        if job.location and "remote" in job.location.lower():
            reasons.append("Remote-friendly location")

        score -= _SKIP_COMPANY_PENALTY * skip_company_counts[normalize_company(job.company)]
        if job.category:
            score -= _SKIP_TRACK_PENALTY * skip_categories[job.category.lower()]
        if job.location:
            score -= _SKIP_LOCATION_PENALTY * skip_locations[job.location.lower()]

        matched_skills = sorted(profile.skills & set(features.skills))
        scored.append(
            (round(score, 2), job, reasons, sponsorship, features.haystack, matched_skills)
        )

    scored.sort(key=lambda item: item[0], reverse=True)

    cards: list[FlowCardData] = []
    per_company: Counter = Counter()
    stay_cache: dict[str, dict] = {}
    for score, job, reasons, sponsorship, haystack, matched_skills in scored:
        key = job.company.lower()
        if per_company[key] >= MAX_PER_COMPANY:
            continue
        per_company[key] += 1
        picks, prompt = _project_picks(projects, haystack, profile.skills)
        decision = decisions.get(job.id)
        edited = bool(decision and decision.draft_text)
        cards.append(
            FlowCardData(
                job=job,
                score=score,
                reasons=reasons,
                sponsorship=sponsorship,
                stay_score=_stay_score(db, job.company, stay_cache),
                project_picks=picks,
                projects_prompt=prompt,
                draft_answer=(
                    decision.draft_text if edited else draft_answer(user, job, matched_skills)
                ),
                draft_edited=edited,
            )
        )
        if len(cards) == limit:
            break
    return cards


def _decision_for(db: Session, user_id: int, job_id: int) -> FlowDecision | None:
    return db.scalar(
        select(FlowDecision).where(FlowDecision.user_id == user_id, FlowDecision.job_id == job_id)
    )


def approve(db: Session, user: User, job: JobPosting) -> tuple[int, bool]:
    """Create the tracked application (once) and mark the card approved.

    Returns (application_id, already_approved). Approving never submits
    anything to the employer — the caller hands back the official link.
    """
    decision = _decision_for(db, user.id, job.id)
    if decision is not None and decision.status == "approved" and decision.application_id:
        return decision.application_id, True

    existing = db.scalar(
        select(Application).where(Application.user_id == user.id, Application.job_url == job.url)
    )
    if existing is not None:
        if decision is None:
            decision = FlowDecision(user_id=user.id, job_id=job.id)
            db.add(decision)
        decision.status = "approved"
        decision.skip_reason = None
        decision.application_id = existing.id
        db.commit()
        return existing.id, True

    sponsorship = classify_posting(job.company, job.title, job.description)
    application = application_service.create_application(
        db,
        user.id,
        ApplicationCreate(
            company=job.company,
            role=job.title,
            date_applied=date.today().isoformat(),
            status="Applied",
            job_description=job.description,
            notes=(
                "Approved in Flow Agent — finish and submit on the official "
                f"posting. Sponsorship: {sponsorship.label}."
                + (f" Evidence: {sponsorship.evidence}" if sponsorship.evidence else "")
            ),
            job_url=job.url,
            location=job.location,
        ),
    )
    if decision is None:
        decision = FlowDecision(user_id=user.id, job_id=job.id)
        db.add(decision)
    decision.status = "approved"
    decision.skip_reason = None
    decision.application_id = application.id
    db.commit()
    return application.id, False


class AlreadyApprovedError(Exception):
    """Skipping/editing a card that was already approved."""


def skip(db: Session, user: User, job: JobPosting, reason: str) -> None:
    decision = _decision_for(db, user.id, job.id)
    if decision is not None and decision.status == "approved":
        raise AlreadyApprovedError
    if decision is None:
        decision = FlowDecision(user_id=user.id, job_id=job.id)
        db.add(decision)
    decision.status = "skipped"
    decision.skip_reason = reason
    db.commit()


def save_draft(db: Session, user: User, job: JobPosting, draft_text: str) -> None:
    decision = _decision_for(db, user.id, job.id)
    if decision is not None and decision.status == "approved":
        raise AlreadyApprovedError
    if decision is None:
        decision = FlowDecision(user_id=user.id, job_id=job.id, status="pending")
        db.add(decision)
    elif decision.status == "skipped":
        # Editing a skipped card brings it back as pending with the new draft.
        decision.status = "pending"
        decision.skip_reason = None
    decision.draft_text = draft_text.strip()
    db.commit()
