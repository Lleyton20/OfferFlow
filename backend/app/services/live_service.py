"""Live openings feed (Phase 5): recent postings, SSE stream, alert matching.

Polling design (the scheduler itself is wired by the caller, not here):

- ``refresh_live(db)`` is the unit of work a scheduler loop calls. It runs
  the existing discovery refresh (``job_service.refresh_jobs`` — SimplifyJobs
  lists + Greenhouse/Lever/Ashby boards) and returns the postings that are
  new since before the refresh, so the loop can fan them out to alert rules
  (``matches_alert``) and connected SSE clients.
- Recommended interval: ``LIVE_POLL_SECONDS`` env var, default 60 seconds
  (``live_poll_seconds()``). The upstream sources are public lists/boards,
  not a push API, so polling is the honest mechanism; 60s keeps the feed
  feeling live without hammering them. On failure the loop should back off
  exponentially (60s -> 120s -> 240s, capped ~15 min) and reset on success;
  ``refresh_jobs`` already isolates per-source failures, so a total failure
  is rare. Only one refresh runs at a time (``job_service`` lock).
- The SSE endpoint does not hold a database transaction open: it polls for
  ``job_postings.id > last_id`` every ``poll_seconds`` (default 15) on its
  own short queries and emits a heartbeat each cycle so proxies keep the
  connection open. Clients reconnect with ``since_id`` = last id received.
"""

import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.intelligence import TRACKS, AlertRule
from app.models.job import JobPosting
from app.services import job_service, job_sources
from app.services.sponsorship import classify_posting

logger = logging.getLogger(__name__)

LIVE_WINDOW_DAYS = 7
# Track/f1 filtering is keyword classification in Python, so the feed scans
# a bounded slice of the most recent postings before applying filters.
SCAN_LIMIT = 1000
DEFAULT_POLL_SECONDS = 60


def live_poll_seconds() -> int:
    """Scheduler interval from LIVE_POLL_SECONDS (default 60, min 15)."""
    try:
        return max(15, int(os.getenv("LIVE_POLL_SECONDS", str(DEFAULT_POLL_SECONDS))))
    except ValueError:
        return DEFAULT_POLL_SECONDS


# --- Track classification ----------------------------------------------------
# Precedence: security > ml > ds > pm > swe, so "Machine Learning Engineer"
# is ml (not swe), "Security Engineer" is security, "Data Scientist" is ds,
# and a plain "Software Engineer" falls through to swe.
_TRACK_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    (
        "security",
        re.compile(
            r"security|cybersecurity|infosec|penetration test|red team|"
            r"detection (and|&) response|threat",
            re.I,
        ),
    ),
    (
        "ml",
        re.compile(
            r"machine learning|\bml\b|deep learning|computer vision|\bnlp\b|"
            r"artificial intelligence|\bai engineer\b|applied scientist",
            re.I,
        ),
    ),
    (
        "ds",
        re.compile(
            r"data scien|data analy|data engineer|analytics|statistic|"
            r"business intelligence|\bbi analyst\b",
            re.I,
        ),
    ),
    (
        "pm",
        re.compile(r"product manager|product management|program manager|\bpm\b", re.I),
    ),
    (
        "swe",
        re.compile(
            r"software|developer|full[ -]?stack|front[ -]?end|back[ -]?end|"
            r"\bios\b|android|mobile engineer|platform engineer|"
            r"infrastructure engineer|site reliability|\bsre\b|devops",
            re.I,
        ),
    ),
)


def classify_track(
    title: str,
    category: str | None = None,
    tags: list[str] | None = None,
) -> str | None:
    """Track slug from title/category/tags keywords, or None if unclear."""
    haystack = " ".join(part for part in [title, category, " ".join(tags or [])] if part)
    for track, pattern in _TRACK_PATTERNS:
        if pattern.search(haystack):
            return track
    return None


def normalize_track(value: str | None) -> str | None:
    if value is None:
        return None
    track = value.strip().lower()
    if track not in TRACKS:
        raise ValueError(f"Unknown track '{value}'. Valid: {', '.join(TRACKS)}")
    return track


def serialize_opening(job: JobPosting) -> dict:
    """JSON-ready live opening with track + sponsorship badge. Datetimes are
    ISO strings so the same dict works for REST and SSE payloads."""
    sponsorship = classify_posting(job.company, job.title, job.description)
    return {
        "id": job.id,
        "company": job.company,
        "title": job.title,
        "location": job.location,
        "url": job.url,
        "source": job.source,
        "job_type": job.job_type,
        "category": job.category,
        "track": classify_track(job.title, job.category, job.tags),
        "tags": list(job.tags or []),
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "first_seen_at": job.first_seen_at.isoformat() if job.first_seen_at else None,
        "sponsorship": asdict(sponsorship),
        "f1_open": sponsorship.f1_cpt_open,
    }


def list_live(
    db: Session,
    track: str | None = None,
    f1_open: bool | None = None,
    limit: int = 50,
    days: int = LIVE_WINDOW_DAYS,
    now: datetime | None = None,
) -> list[dict]:
    """Active postings first seen in the last ``days`` days, newest first,
    optionally filtered by track and/or F-1 openness."""
    wanted_track = normalize_track(track)
    now = now or datetime.now(timezone.utc)
    jobs = list(
        db.scalars(
            select(JobPosting)
            .where(
                JobPosting.is_active.is_(True),
                JobPosting.first_seen_at >= now - timedelta(days=days),
            )
            .order_by(JobPosting.first_seen_at.desc(), JobPosting.id.desc())
            .limit(SCAN_LIMIT)
        )
    )
    openings = [serialize_opening(job) for job in jobs]
    if wanted_track:
        openings = [opening for opening in openings if opening["track"] == wanted_track]
    if f1_open is not None:
        openings = [opening for opening in openings if opening["f1_open"] == f1_open]
    return openings[:limit]


def live_stats(db: Session, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    openings_today = db.scalar(
        select(func.count())
        .select_from(JobPosting)
        .where(JobPosting.is_active.is_(True), JobPosting.first_seen_at >= start_of_day)
    )
    last_checked = db.scalar(select(func.max(JobPosting.last_seen_at)))
    if last_checked is not None and last_checked.tzinfo is None:
        last_checked = last_checked.replace(tzinfo=timezone.utc)
    return {
        "openings_today": openings_today or 0,
        # Configured discovery feeds (SimplifyJobs lists + company boards);
        # counting them needs no network call.
        "sources_monitored": len(job_sources.configured_sources()),
        "last_checked_at": last_checked,
    }


@dataclass
class LiveRefreshResult:
    new_count: int = 0
    new_postings: list[dict] = field(default_factory=list)
    added: int = 0
    updated: int = 0
    deactivated: int = 0
    sources: dict = field(default_factory=dict)


def refresh_live(
    db: Session,
    refresh_fn: Callable[[Session], job_service.RefreshStats] | None = None,
) -> LiveRefreshResult:
    """Run one discovery refresh and return the postings it newly added.

    ``refresh_fn`` is injectable for tests; production uses
    ``job_service.refresh_jobs`` (which commits and locks internally)."""
    max_id_before = db.scalar(select(func.max(JobPosting.id))) or 0
    stats = (refresh_fn or job_service.refresh_jobs)(db)
    new_jobs = list(
        db.scalars(
            select(JobPosting)
            .where(JobPosting.id > max_id_before, JobPosting.is_active.is_(True))
            .order_by(JobPosting.id)
        )
    )
    result = LiveRefreshResult(
        new_count=len(new_jobs),
        new_postings=[serialize_opening(job) for job in new_jobs],
        added=stats.added,
        updated=stats.updated,
        deactivated=stats.deactivated,
        sources=dict(stats.sources),
    )
    logger.info("Live refresh: %d new posting(s)", result.new_count)
    return result


# --- Alert matching ----------------------------------------------------------


def matches_alert(rule: AlertRule, opening: dict) -> bool:
    """Does a serialized live opening satisfy an alert rule? Inactive rules
    never match; keywords match any-of, case-insensitively, against
    company + title + category + tags."""
    if not rule.is_active:
        return False
    if rule.track and opening.get("track") != rule.track:
        return False
    if rule.f1_open_only and not opening.get("f1_open"):
        return False
    keywords = [keyword.strip().lower() for keyword in (rule.keywords or []) if keyword.strip()]
    if keywords:
        haystack = " ".join(
            str(part)
            for part in [
                opening.get("company"),
                opening.get("title"),
                opening.get("category"),
                " ".join(opening.get("tags") or []),
            ]
            if part
        ).lower()
        if not any(keyword in haystack for keyword in keywords):
            return False
    return True


def matching_alerts(db: Session, user_id: int, opening: dict) -> list[AlertRule]:
    rules = db.scalars(
        select(AlertRule).where(AlertRule.user_id == user_id, AlertRule.is_active.is_(True))
    )
    return [rule for rule in rules if matches_alert(rule, opening)]


# --- SSE stream --------------------------------------------------------------


def format_sse(event: str, data: dict, event_id: int | None = None) -> str:
    """One Server-Sent Events frame."""
    lines = [f"event: {event}"]
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"data: {json.dumps(data)}")
    return "\n".join(lines) + "\n\n"


def format_heartbeat(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return format_sse("heartbeat", {"ts": now.isoformat()})


def stream_live_events(
    db: Session,
    since_id: int | None = None,
    poll_seconds: float = 15.0,
    max_duration_seconds: float | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> Iterator[str]:
    """Yield SSE frames: a ``ready`` frame, then one ``opening`` frame per
    new posting (id > last emitted), with a ``heartbeat`` every poll cycle
    that finds nothing. ``max_duration_seconds`` bounds the stream (tests,
    and a safety valve for proxies); None streams until disconnect.

    With ``since_id=None`` the stream starts at the current newest posting
    (no backlog replay); pass a last-received id to catch up."""
    started = monotonic()
    last_id = (db.scalar(select(func.max(JobPosting.id))) or 0) if since_id is None else since_id
    yield format_sse("ready", {"last_id": last_id, "poll_seconds": poll_seconds})

    while True:
        if max_duration_seconds is not None and monotonic() - started >= max_duration_seconds:
            return
        # Fresh read each cycle; expire cached rows so new commits show up.
        db.expire_all()
        new_jobs = list(
            db.scalars(
                select(JobPosting)
                .where(JobPosting.id > last_id, JobPosting.is_active.is_(True))
                .order_by(JobPosting.id)
                .limit(100)
            )
        )
        if new_jobs:
            for job in new_jobs:
                yield format_sse("opening", serialize_opening(job), event_id=job.id)
                last_id = job.id
        else:
            yield format_heartbeat()
        if max_duration_seconds is not None:
            remaining = max_duration_seconds - (monotonic() - started)
            if remaining <= 0:
                return
            sleep(min(poll_seconds, remaining))
        else:
            sleep(poll_seconds)
