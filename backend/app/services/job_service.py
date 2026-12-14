"""Job discovery: refreshing postings from public sources and recommending them.

Recommendations are deterministic and explainable — every score comes with the
reasons behind it — rather than an opaque model call, so a user can see why a
posting was suggested and the ranking is cheap enough to compute per request.
"""

import logging
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.models.application import Application
from app.models.job import JobInteraction, JobPosting
from app.models.resume import Resume
from app.models.user import User
from app.services import job_sources
from app.services.capture_service import normalize_job_url
from app.services.sponsorship import SponsorshipResult, classify_posting

logger = logging.getLogger(__name__)

RECOMMENDATION_WINDOW = timedelta(days=45)
MAX_PER_COMPANY = 2
JOB_TYPES = ("internship", "new_grad", "fellowship")

# Skills and domains worth matching on. Kept deliberately small and specific:
# generic words ("team", "experience") would match everything and rank nothing.
SKILLS = {
    "python",
    "java",
    "javascript",
    "typescript",
    "react",
    "node",
    "sql",
    "c++",
    "c#",
    "go",
    "golang",
    "rust",
    "kotlin",
    "swift",
    "ruby",
    "scala",
    "aws",
    "gcp",
    "azure",
    "docker",
    "kubernetes",
    "linux",
    "pytorch",
    "tensorflow",
    "spark",
    "tableau",
    "excel",
    "figma",
    "ios",
    "android",
    "graphql",
    "postgres",
    "fastapi",
    "django",
    "flask",
    "machine learning",
    "deep learning",
    "nlp",
    "computer vision",
    "llm",
    "data science",
    "data engineering",
    "analytics",
    "statistics",
    "security",
    "embedded",
    "fpga",
    "verilog",
    "robotics",
    "distributed systems",
    "backend",
    "frontend",
    "full stack",
    "infrastructure",
    "devops",
    "product management",
    "product design",
    "ux",
    "finance",
    "trading",
    "quantitative",
    "marketing",
    "sales",
    "consulting",
    "operations",
    "research",
    "hardware",
    "mobile",
}

ROLE_WORDS = {
    "software",
    "engineer",
    "engineering",
    "developer",
    "data",
    "scientist",
    "analyst",
    "product",
    "design",
    "designer",
    "machine",
    "learning",
    "ai",
    "ml",
    "research",
    "quant",
    "quantitative",
    "security",
    "hardware",
    "mobile",
    "frontend",
    "backend",
    "infrastructure",
    "business",
    "finance",
    "marketing",
    "operations",
    "manager",
}

_WORD = re.compile(r"[a-z][a-z+#]*")


@dataclass
class RefreshStats:
    added: int = 0
    updated: int = 0
    deactivated: int = 0
    sources: dict[str, int | str] = field(default_factory=dict)


@dataclass
class Profile:
    skills: set[str]
    role_words: Counter
    keywords: set[str]
    job_types: set[str]
    applied: set[tuple[str, str]]
    applied_urls: set[str]


@dataclass
class Recommendation:
    job: JobPosting
    score: float
    reasons: list[str]
    state: str | None = None
    sponsorship: SponsorshipResult | None = None


def _skills_in(text: str) -> set[str]:
    lowered = f" {text.lower()} "
    return {skill for skill in SKILLS if f" {skill} " in lowered or f" {skill}," in lowered}


def _role_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w in ROLE_WORDS}


# --- Refresh -----------------------------------------------------------------


def _store(
    db: Session,
    prefix: str,
    raw_jobs: list[job_sources.RawJob],
    now: datetime,
    stats: RefreshStats,
) -> int:
    """Upserts one source's postings and retires the ones that have disappeared from it."""
    platform = raw_jobs[0].source
    existing = {
        job.external_id: job
        for job in db.scalars(
            select(JobPosting).where(
                JobPosting.source == platform, JobPosting.external_id.like(f"{prefix}%")
            )
        )
    }
    known_urls = set(db.scalars(select(JobPosting.url)))

    seen: set[str] = set()
    for raw in raw_jobs:
        if raw.external_id in seen:
            continue
        seen.add(raw.external_id)
        url = normalize_job_url(raw.url) or raw.url
        job = existing.get(raw.external_id)
        if job is not None:
            job.title, job.location, job.url = raw.title, raw.location, url
            job.description = raw.description or job.description
            job.last_seen_at, job.is_active = now, True
            stats.updated += 1
            continue
        # The same opening often appears in a community list and on the company's own
        # board. Keep whichever arrived first.
        if url in known_urls:
            continue
        known_urls.add(url)
        db.add(
            JobPosting(
                source=raw.source,
                external_id=raw.external_id,
                company=raw.company,
                title=raw.title,
                location=raw.location,
                url=url,
                job_type=raw.job_type,
                category=raw.category,
                description=raw.description,
                tags=raw.tags,
                posted_at=raw.posted_at,
                first_seen_at=now,
                last_seen_at=now,
                is_active=True,
            )
        )
        stats.added += 1

    for external_id, job in existing.items():
        if external_id not in seen and job.is_active:
            job.is_active = False
            stats.deactivated += 1
    return len(seen)


_refresh_lock = threading.Lock()


def refresh_jobs(db: Session, sources: list[job_sources.SourceFetch] | None = None) -> RefreshStats:
    """Pulls every configured source. One failing source never aborts the others.

    Only one refresh runs at a time: the background loop and the scheduled endpoint
    can both trigger one, and two at once would race on inserting the same postings.
    """
    if not _refresh_lock.acquire(blocking=False):
        return RefreshStats(sources={"skipped": "a refresh is already running"})
    try:
        return _refresh(db, sources)
    finally:
        _refresh_lock.release()


def _refresh(db: Session, sources: list[job_sources.SourceFetch] | None) -> RefreshStats:
    stats = RefreshStats()
    now = datetime.now(timezone.utc)
    with job_sources.http_client() as client:
        for source in sources or job_sources.configured_sources():
            try:
                raw_jobs = source.run(client, now)
            except Exception as exc:  # noqa: BLE001 — any source failure is isolated and reported
                logger.warning("Job source %s failed: %s", source.name, exc)
                stats.sources[source.name] = f"error: {type(exc).__name__}"
                continue
            if not raw_jobs:
                stats.sources[source.name] = 0
                continue
            # Source names are "<platform>:<feed>" and external ids are "<feed>:<id>".
            prefix = source.name.partition(":")[2] + ":"
            stats.sources[source.name] = _store(db, prefix, raw_jobs, now, stats)
            db.commit()
    return stats


# --- Recommendations ---------------------------------------------------------


def _preferred_types(user: User, today: date) -> set[str]:
    if user.grad_year is None:
        return set(JOB_TYPES)
    years_left = user.grad_year - today.year
    if years_left >= 2:
        return {"internship", "fellowship"}
    if years_left == 1:
        return set(JOB_TYPES)
    return {"new_grad", "fellowship"}


def build_profile(db: Session, user: User) -> Profile:
    applications = list(db.scalars(select(Application).where(Application.user_id == user.id)))
    latest_resume = db.scalar(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
    )

    keywords = {k.strip().lower() for k in user.job_keywords if k.strip()}
    skills = {k for k in keywords if k in SKILLS}
    if latest_resume is not None:
        skills |= _skills_in(latest_resume.extracted_text or "")

    role_words: Counter = Counter()
    for application in applications:
        role_words.update(_role_words(application.role))
        skills |= _skills_in(application.job_description or "")
    for keyword in keywords:
        role_words.update(_role_words(keyword))

    return Profile(
        skills=skills,
        role_words=role_words,
        keywords=keywords,
        job_types=_preferred_types(user, date.today()),
        applied={(a.company.lower(), a.role.lower()) for a in applications},
        applied_urls={a.job_url for a in applications if a.job_url},
    )


@dataclass(frozen=True)
class JobFeatures:
    """What scoring needs from a posting, extracted once and cached until it changes."""

    version: datetime
    haystack: str
    role_words: frozenset[str]
    skills: frozenset[str]
    sponsorship: SponsorshipResult


# Postings change only on refresh (every 6 hours), so extracting skills from each
# description on every request is wasted work. Keyed by id, invalidated by last_seen_at.
_features: dict[int, JobFeatures] = {}


def extract_features(
    company: str,
    title: str,
    category: str | None,
    description: str | None,
    version: datetime,
) -> JobFeatures:
    haystack = " ".join(filter(None, [title, category, description]))
    return JobFeatures(
        version=version,
        haystack=haystack.lower(),
        role_words=frozenset(_role_words(title)),
        skills=frozenset(_skills_in(haystack)),
        # Classified here, while the (deferred) description is already in
        # hand, so recommendations never re-fetch it just for the badge.
        sponsorship=classify_posting(company, title, description),
    )


def _features_for(db: Session, jobs: list[JobPosting]) -> dict[int, JobFeatures]:
    missing = [j for j in jobs if (f := _features.get(j.id)) is None or f.version != j.last_seen_at]
    if missing:
        # Descriptions are the bulk of each row, so they're only fetched for postings
        # this process hasn't seen yet.
        rows = db.execute(
            select(JobPosting.id, JobPosting.description).where(
                JobPosting.id.in_([j.id for j in missing])
            )
        )
        descriptions = {job_id: description for job_id, description in rows}
        for job in missing:
            _features[job.id] = extract_features(
                job.company, job.title, job.category, descriptions.get(job.id), job.last_seen_at
            )
    return {j.id: _features[j.id] for j in jobs}


def score_job(
    job: JobPosting, features: JobFeatures, profile: Profile, now: datetime
) -> tuple[float, list[str]]:
    reasons: list[str] = []
    score = 0.0

    keyword_hits = sorted(k for k in profile.keywords if k in features.haystack)
    if keyword_hits:
        score += 4 * len(keyword_hits)
        reasons.append(f"Matches your interest in {', '.join(keyword_hits[:3])}")

    overlap = {w for w in features.role_words if profile.role_words[w]}
    if overlap:
        score += sum(min(profile.role_words[w], 3) for w in overlap)
        reasons.append("Similar to roles you've applied to")

    skill_hits = sorted(profile.skills & features.skills)
    if skill_hits:
        score += 1.5 * min(len(skill_hits), 6)
        reasons.append(f"Uses {', '.join(skill_hits[:4])}")

    if job.job_type == "fellowship":
        score += 1
    posted = job.posted_at or job.first_seen_at
    if posted is not None:
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        age_days = max(0, (now - posted).days)
        score += max(0.0, 3 - age_days / 7)
        if age_days <= 3:
            reasons.append("Posted in the last few days")
    return score, reasons


def recommend(
    db: Session,
    user: User,
    job_type: str | None = None,
    limit: int = 30,
    since: datetime | None = None,
    f1_cpt_only: bool = False,
) -> list[Recommendation]:
    profile = build_profile(db, user)
    now = datetime.now(timezone.utc)
    types = {job_type} if job_type else profile.job_types

    interactions = {
        i.job_id: i.state
        for i in db.scalars(select(JobInteraction).where(JobInteraction.user_id == user.id))
    }
    stmt = (
        select(JobPosting)
        .options(defer(JobPosting.description))
        .where(
            JobPosting.is_active.is_(True),
            JobPosting.job_type.in_(types),
            JobPosting.first_seen_at >= (since or now - RECOMMENDATION_WINDOW),
        )
    )
    jobs = list(db.scalars(stmt))
    features = _features_for(db, jobs)

    has_signal = bool(profile.keywords or profile.skills or profile.role_words)
    ranked: list[Recommendation] = []
    for job in jobs:
        if interactions.get(job.id) in ("dismissed", "applied"):
            continue
        if (
            job.url in profile.applied_urls
            or (job.company.lower(), job.title.lower()) in profile.applied
        ):
            continue
        sponsorship = features[job.id].sponsorship
        if f1_cpt_only and not sponsorship.f1_cpt_open:
            continue
        score, reasons = score_job(job, features[job.id], profile, now)
        # With nothing to personalize on yet, recency alone ranks a useful starter list.
        if has_signal and score < 3:
            continue
        ranked.append(
            Recommendation(
                job=job,
                score=round(score, 2),
                reasons=reasons,
                state=interactions.get(job.id),
                sponsorship=sponsorship,
            )
        )

    ranked.sort(key=lambda r: r.score, reverse=True)
    # A big employer can post dozens of near-identical roles; cap each company so one
    # name never crowds out the rest of the list.
    per_company: Counter = Counter()
    picks: list[Recommendation] = []
    for rec in ranked:
        key = rec.job.company.lower()
        if per_company[key] >= MAX_PER_COMPANY:
            continue
        per_company[key] += 1
        picks.append(rec)
        if len(picks) == limit:
            break
    return picks


def list_saved(db: Session, user_id: int) -> list[JobInteraction]:
    return list(
        db.scalars(
            select(JobInteraction)
            .where(JobInteraction.user_id == user_id, JobInteraction.state == "saved")
            .order_by(JobInteraction.created_at.desc())
        )
    )


def set_interaction(db: Session, user_id: int, job_id: int, state: str | None) -> bool:
    if db.get(JobPosting, job_id) is None:
        return False
    interaction = db.scalar(
        select(JobInteraction).where(
            JobInteraction.user_id == user_id, JobInteraction.job_id == job_id
        )
    )
    if state is None:
        if interaction is not None:
            db.delete(interaction)
    elif interaction is None:
        db.add(JobInteraction(user_id=user_id, job_id=job_id, state=state))
    else:
        interaction.state = state
    db.commit()
    return True


def sponsorship_for_jobs(db: Session, jobs: list[JobPosting]) -> dict[int, SponsorshipResult]:
    """Classifies postings outside the recommendation path (e.g. saved jobs),
    fetching every description in one bulk query rather than per job."""
    if not jobs:
        return {}
    descriptions = dict(
        db.execute(
            select(JobPosting.id, JobPosting.description).where(
                JobPosting.id.in_([job.id for job in jobs])
            )
        ).all()
    )
    return {
        job.id: classify_posting(job.company, job.title, descriptions.get(job.id)) for job in jobs
    }


# Sponsorship counts over all active postings, cached until the active set
# changes. A refresh bumps last_seen_at on every posting it re-sees and
# deactivations change the count, so (count, max id, max last_seen_at) is a
# sound invalidation key; classification then runs at most once per refresh
# instead of on every stats request.
_sponsorship_counts_cache: dict[tuple, dict[str, int]] = {}


def _sponsorship_counts(db: Session) -> dict[str, int]:
    active = JobPosting.is_active.is_(True)
    count, max_id, max_seen = db.execute(
        select(func.count(), func.max(JobPosting.id), func.max(JobPosting.last_seen_at)).where(
            active
        )
    ).one()
    key = (count, max_id, max_seen)
    cached = _sponsorship_counts_cache.get(key)
    if cached is not None:
        return cached
    counts = {"excluded": 0, "friendly": 0, "h1b_history": 0, "unstated": 0}
    rows = db.execute(
        select(JobPosting.company, JobPosting.title, JobPosting.description).where(active)
    )
    for company, title, description in rows:
        counts[classify_posting(company, title, description).status] += 1
    _sponsorship_counts_cache.clear()
    _sponsorship_counts_cache[key] = counts
    return counts


def discovery_stats(db: Session) -> dict:
    active = JobPosting.is_active.is_(True)
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    rows = db.execute(
        select(JobPosting.job_type, func.count()).where(active).group_by(JobPosting.job_type)
    )
    by_type = {job_type: count for job_type, count in rows}
    new_this_week = db.scalar(
        select(func.count())
        .select_from(JobPosting)
        .where(active, JobPosting.first_seen_at >= week_ago)
    )
    last_seen = db.scalar(select(func.max(JobPosting.last_seen_at)).where(active))
    if last_seen is not None and last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    return {
        "active": sum(by_type.values()),
        "new_this_week": new_this_week or 0,
        "by_type": by_type,
        "last_refreshed_at": last_seen,
        "sponsorship": _sponsorship_counts(db),
    }


# --- Digests -----------------------------------------------------------------


@dataclass
class DigestStats:
    sent: int = 0
    skipped_no_matches: int = 0
    email_disabled: bool = False


def send_digests(db: Session, app_url: str, max_items: int = 8) -> DigestStats:
    """Emails each opted-in user the recommendations that appeared since their last digest."""
    from app.services import email_service

    stats = DigestStats(email_disabled=not email_service.is_configured())
    if stats.email_disabled:
        return stats

    now = datetime.now(timezone.utc)
    from app.services import notification_service

    users = db.scalars(select(User).where(User.digest_enabled.is_(True)))
    for user in users:
        # Notification preferences are the newer opt-out: a saved row that
        # disables the email channel or new-matches category wins even if
        # digest_enabled was flipped back on through the older endpoint.
        if not notification_service.email_digest_allowed(db, user):
            continue
        since = user.last_digest_at or now - timedelta(days=1)
        if since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)
        picks = recommend(db, user, limit=max_items, since=since)
        if not picks:
            stats.skipped_no_matches += 1
            continue
        items = [
            email_service.DigestItem(
                company=p.job.company,
                title=p.job.title,
                location=p.job.location,
                url=p.job.url,
                reason=p.reasons[0] if p.reasons else None,
            )
            for p in picks
        ]
        first_name = (user.full_name or "there").split(" ")[0]
        if email_service.send_job_digest(user.email, first_name, items, app_url):
            user.last_digest_at = now
            stats.sent += 1
    db.commit()
    return stats
