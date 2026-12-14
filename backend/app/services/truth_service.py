"""Truth Engine service: consent, anonymized derivation, aggregation.

Rules enforced here (Phase 9):

- Consent gating: events are derived only while ``TruthConsent.opted_in``
  is true. Opting out deletes the user's derived events. Demo accounts
  never contribute (their applications are fabricated seed data).
- Anonymization: derivation copies only aggregate-friendly fields (see
  ``app.models.truth``). The contributor is a salted HMAC of the user id;
  the salt comes from ``TRUTH_HASH_SALT`` and falls back to
  ``JWT_SECRET_KEY`` so hashes are stable across restarts in an existing
  deployment. Rotating the salt orphans old hashes for counting purposes,
  but opt-out/refresh deletion also matches by source application, so a
  user's events can always be removed.
- k-anonymity: company statistics are suppressed below ``K_ANONYMITY``
  distinct contributors — no counts, no rates, only
  ``contributors_range="<5"``. The F-1 subgroup rate is suppressed the
  same way on its own distinct-contributor count.
- Sample rows (``source="sample"``, fictional companies) are excluded
  from every statistic unless ``include_sample=True`` is passed for the
  demo page; responses then carry ``sample=True`` when sample rows were
  actually counted.
"""

import hashlib
import hmac
import os
import re
import statistics
from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.application import Application
from app.models.truth import STAGE_LABELS, STAGE_RANKS, OutcomeEvent, TruthConsent
from app.models.user import User
from app.services.sponsorship import classify_posting, normalize_company
from app.services.sync_service import canonical_status

K_ANONYMITY = 5

# Interview = reached a recruiter screen or beyond; OA = assessment or beyond.
_OA_RANK = STAGE_RANKS["Online Assessment"]
_INTERVIEW_RANK = STAGE_RANKS["Recruiter Screen"]
_OFFER_RANK = STAGE_RANKS["Offer"]

_SEASON_RE = re.compile(r"\b(spring|summer|fall|autumn|winter)\s*(20\d{2})\b", re.IGNORECASE)

# Role-title keyword -> track, checked in order (security/ML/DS/PM before
# the generic SWE bucket so "ML Engineer" is not swallowed by "engineer").
_TRACK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("security", re.compile(r"\b(security|infosec|cyber|appsec|soc)\b", re.IGNORECASE)),
    (
        "ml",
        re.compile(
            r"\b(machine learning|ml|ai|deep learning|nlp|computer vision)\b", re.IGNORECASE
        ),
    ),
    (
        "ds",
        re.compile(r"\b(data scien\w*|data analy\w*|analytics|statistic\w*)\b", re.IGNORECASE),
    ),
    ("pm", re.compile(r"\b(product manager|product management|pm)\b", re.IGNORECASE)),
    (
        "swe",
        re.compile(
            r"\b(software|swe|engineer\w*|developer|full[- ]?stack|front[- ]?end|"
            r"back[- ]?end|ios|android|mobile|platform|infrastructure|devops|sre)\b",
            re.IGNORECASE,
        ),
    ),
]


# ---------------------------------------------------------------------------
# Identity / derivation helpers (pure)
# ---------------------------------------------------------------------------


def contributor_hash(user_id: int) -> str:
    """Salted HMAC-SHA256 of a user id. Never reversible to the id without
    the salt, and never exposed by the API."""
    salt = os.getenv("TRUTH_HASH_SALT") or os.getenv(
        "JWT_SECRET_KEY", "dev-secret-change-me-in-production-please-32b"
    )
    return hmac.new(
        salt.encode(), f"truth-contributor:{user_id}".encode(), hashlib.sha256
    ).hexdigest()


def infer_track(role: str) -> str:
    for track, pattern in _TRACK_PATTERNS:
        if pattern.search(role or ""):
            return track
    return "other"


def _parse_applied_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def infer_season(role: str, applied: date | None) -> str:
    """Recruiting season slug, e.g. "summer-2027".

    An explicit "Summer 2027" in the role title wins. Otherwise the season
    is inferred from when the application was submitted, assuming the
    common summer-internship cycle: Aug-Dec applications target next
    summer, Jan-Jul applications target that same summer.
    """
    match = _SEASON_RE.search(role or "")
    if match:
        term = match.group(1).lower().replace("autumn", "fall")
        return f"{term}-{match.group(2)}"
    base = applied or datetime.now(timezone.utc).date()
    year = base.year + 1 if base.month >= 8 else base.year
    return f"summer-{year}"


def week_bucket(applied: date | None, fallback: datetime | None) -> str:
    base = applied or (fallback.date() if fallback else datetime.now(timezone.utc).date())
    iso_year, iso_week, _ = base.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def _stage_facts(application: Application) -> tuple[int, bool, bool, datetime | None]:
    """(stage_reached rank, responded, rejected, first response time).

    Considers the full status history plus the current status, so a
    rejection after an OA keeps stage_reached at the OA rank while still
    counting as responded/rejected. Free-text statuses are canonicalized
    with the sync engine's aliases; unrecognized ones are ignored.
    """
    rank = 0
    responded = False
    rejected = False
    first_response_at: datetime | None = None

    entries: list[tuple[str, datetime | None]] = [
        (event.status, event.created_at) for event in application.status_history
    ]
    entries.append((application.status, application.updated_at))
    for raw_status, when in entries:
        status = canonical_status(raw_status) or (
            raw_status if raw_status in STAGE_RANKS or raw_status == "Rejected" else None
        )
        if status is None:
            continue
        if status == "Rejected":
            rejected = True
            responded = True
        elif STAGE_RANKS[status] > 0:
            responded = True
            rank = max(rank, STAGE_RANKS[status])
        if (
            responded
            and when is not None
            and status != "Applied"
            and (first_response_at is None or when < first_response_at)
        ):
            first_response_at = when
    return rank, responded, rejected, first_response_at


def derive_event_fields(
    application: Application, consent: TruthConsent, user_id: int
) -> dict | None:
    """Anonymized OutcomeEvent fields for one application, or None when the
    company name normalizes to nothing (nothing meaningful to aggregate)."""
    company_normalized = normalize_company(application.company or "")
    if not company_normalized:
        return None
    applied = _parse_applied_date(application.date_applied)
    rank, responded, rejected, first_response_at = _stage_facts(application)
    days_to_response: int | None = None
    if responded and applied is not None and first_response_at is not None:
        days_to_response = max(0, (first_response_at.date() - applied).days)
    return {
        "company_normalized": company_normalized,
        "company_display": application.company.strip()[:200],
        "track": infer_track(application.role),
        "season": infer_season(application.role, applied),
        "stage_reached": rank,
        "responded": responded,
        "rejected": rejected,
        "days_to_response": days_to_response,
        "sponsorship_status": classify_posting(
            application.company, application.role, application.job_description
        ).status,
        "school_type": consent.school_type if consent.share_school_type else None,
        "f1": consent.f1 if consent.share_f1 else None,
        "week_bucket": week_bucket(applied, application.created_at),
        "contributor_hash": contributor_hash(user_id),
        "source": "derived",
        "source_application_id": application.id,
    }


# ---------------------------------------------------------------------------
# Consent
# ---------------------------------------------------------------------------


def get_consent(db: Session, user_id: int) -> TruthConsent | None:
    return db.scalar(select(TruthConsent).where(TruthConsent.user_id == user_id))


def _delete_derived_events(db: Session, user: User) -> int:
    """Delete every derived event belonging to this user, matching by
    contributor hash and by source application (the latter keeps deletion
    working even if the hash salt was rotated)."""
    own_application_ids = select(Application.id).where(Application.user_id == user.id)
    result = db.execute(
        delete(OutcomeEvent).where(
            OutcomeEvent.source == "derived",
            (OutcomeEvent.contributor_hash == contributor_hash(user.id))
            | (OutcomeEvent.source_application_id.in_(own_application_ids)),
        )
    )
    return result.rowcount or 0


def set_consent(
    db: Session,
    user: User,
    *,
    opted_in: bool,
    share_school_type: bool,
    share_f1: bool,
    school_type: str | None,
    f1: bool | None,
) -> tuple[TruthConsent, int]:
    """Upsert consent and apply it immediately: opting in derives events
    from the user's current applications; opting out deletes them.
    Self-declared values are stored only while their share flag is on.
    Returns (consent, outcomes_contributed)."""
    consent = get_consent(db, user.id)
    if consent is None:
        consent = TruthConsent(user_id=user.id)
        db.add(consent)
    consent.opted_in = opted_in
    consent.share_school_type = share_school_type
    consent.share_f1 = share_f1
    consent.school_type = school_type if share_school_type else None
    consent.f1 = f1 if share_f1 else None
    consent.updated_at = datetime.now(timezone.utc)
    db.flush()

    if opted_in:
        contributed = refresh_user_events(db, user, consent)["outcomes_contributed"]
    else:
        _delete_derived_events(db, user)
        contributed = 0
    db.commit()
    db.refresh(consent)
    return consent, contributed


def refresh_user_events(db: Session, user: User, consent: TruthConsent) -> dict:
    """Re-derive the user's events from their current applications.

    Idempotent: one event per application (unique source_application_id),
    unchanged rows are left untouched, events for deleted applications are
    removed. Caller commits. Assumes consent.opted_in is true; demo
    accounts derive nothing.
    """
    if user.is_demo:
        removed = _delete_derived_events(db, user)
        return {"outcomes_contributed": 0, "created": 0, "updated": 0, "removed": removed}

    applications = list(
        db.scalars(
            select(Application)
            .options(selectinload(Application.status_history))
            .where(Application.user_id == user.id)
        )
    )
    desired: dict[int, dict] = {}
    for application in applications:
        fields = derive_event_fields(application, consent, user.id)
        if fields is not None:
            desired[application.id] = fields

    own_application_ids = [application.id for application in applications]
    existing = list(
        db.scalars(
            select(OutcomeEvent).where(
                OutcomeEvent.source == "derived",
                (OutcomeEvent.contributor_hash == contributor_hash(user.id))
                | (OutcomeEvent.source_application_id.in_(own_application_ids or [-1])),
            )
        )
    )
    existing_by_application = {
        event.source_application_id: event
        for event in existing
        if event.source_application_id is not None
    }

    created = updated = removed = 0
    for event in existing:
        if event.source_application_id not in desired:
            db.delete(event)
            removed += 1
    for application_id, fields in desired.items():
        event = existing_by_application.get(application_id)
        if event is None:
            db.add(OutcomeEvent(**fields))
            created += 1
            continue
        changed = False
        for key, value in fields.items():
            if getattr(event, key) != value:
                setattr(event, key, value)
                changed = True
        if changed:
            event.updated_at = datetime.now(timezone.utc)
            updated += 1
    db.flush()
    return {
        "outcomes_contributed": len(desired),
        "created": created,
        "updated": updated,
        "removed": removed,
    }


def my_contribution(db: Session, user: User) -> dict:
    consent = get_consent(db, user.id)
    opted_in = bool(consent and consent.opted_in)
    contributed = 0
    if opted_in:
        contributed = len(
            list(
                db.scalars(
                    select(OutcomeEvent.id).where(
                        OutcomeEvent.source == "derived",
                        OutcomeEvent.contributor_hash == contributor_hash(user.id),
                    )
                )
            )
        )
    return {
        "opted_in": opted_in,
        "outcomes_contributed": contributed,
        # Give-to-get: contributing at least one outcome unlocks the
        # company statistics in the UI. The aggregate endpoints themselves
        # only ever return k-anonymous data.
        "unlocked": opted_in and contributed > 0,
    }


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _events_query(include_sample: bool):
    stmt = select(OutcomeEvent)
    if not include_sample:
        stmt = stmt.where(OutcomeEvent.source != "sample")
    return stmt


def _confidence(contributors: int) -> str:
    if contributors >= 100:
        return "strong"
    if contributors >= 20:
        return "solid"
    return "early signal"


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def aggregate_events(events: list[OutcomeEvent]) -> dict:
    """Statistics over one company's events, with k-anonymity suppression.

    Pure function of the event list so the math is directly testable.
    Below K distinct contributors every count/rate is hidden; the F-1
    subgroup rate is hidden unless that subgroup alone has K distinct
    contributors.
    """
    contributors = len({event.contributor_hash for event in events})
    sample = any(event.source == "sample" for event in events)
    if contributors < K_ANONYMITY:
        return {
            "suppressed": True,
            "contributors_range": f"<{K_ANONYMITY}",
            "contributors": None,
            "applications": None,
            "response_rate": None,
            "oa_rate": None,
            "interview_rate": None,
            "offer_rate": None,
            "median_days_to_response": None,
            "f1_interview_rate": None,
            "f1_suppressed": True,
            "funnel": None,
            "confidence": None,
            "sample": sample,
        }

    total = len(events)
    funnel = {
        STAGE_LABELS[rank]: sum(1 for e in events if e.stage_reached >= rank)
        for rank in sorted(STAGE_LABELS)
    }
    funnel["rejected"] = sum(1 for e in events if e.rejected)
    response_days = [e.days_to_response for e in events if e.days_to_response is not None]

    f1_events = [e for e in events if e.f1 is True]
    f1_contributors = len({e.contributor_hash for e in f1_events})
    f1_suppressed = f1_contributors < K_ANONYMITY
    f1_interview_rate = (
        None
        if f1_suppressed
        else _rate(sum(1 for e in f1_events if e.stage_reached >= _INTERVIEW_RANK), len(f1_events))
    )

    return {
        "suppressed": False,
        "contributors_range": None,
        "contributors": contributors,
        "applications": total,
        "response_rate": _rate(sum(1 for e in events if e.responded), total),
        "oa_rate": _rate(sum(1 for e in events if e.stage_reached >= _OA_RANK), total),
        "interview_rate": _rate(
            sum(1 for e in events if e.stage_reached >= _INTERVIEW_RANK), total
        ),
        "offer_rate": _rate(sum(1 for e in events if e.stage_reached >= _OFFER_RANK), total),
        "median_days_to_response": (
            float(statistics.median(response_days)) if response_days else None
        ),
        "f1_interview_rate": f1_interview_rate,
        "f1_suppressed": f1_suppressed,
        "funnel": funnel,
        "confidence": _confidence(contributors),
        "sample": sample,
    }


def company_stats(
    db: Session,
    company: str,
    *,
    include_sample: bool = False,
    season: str | None = None,
    track: str | None = None,
) -> dict:
    """Stats for one company (display name or normalized key both work).
    Unknown companies return the same suppressed shape as small ones."""
    normalized = normalize_company(company or "")
    events: list[OutcomeEvent] = []
    if normalized:
        stmt = _events_query(include_sample).where(OutcomeEvent.company_normalized == normalized)
        if season:
            stmt = stmt.where(OutcomeEvent.season == season)
        if track:
            stmt = stmt.where(OutcomeEvent.track == track)
        events = list(db.scalars(stmt))
    display = (
        Counter(event.company_display for event in events).most_common(1)[0][0]
        if events
        else company.strip()
    )
    return {
        "company": display,
        "company_normalized": normalized,
        "season": season,
        "track": track,
        **aggregate_events(events),
    }


def search_companies(
    db: Session, query: str, *, include_sample: bool = False, limit: int = 50
) -> list[dict]:
    """Companies with outcome data matching ``query`` (substring of the
    normalized or display name; empty query lists all). Suppressed
    companies are flagged and carry no counts; they sort alphabetically
    after unsuppressed ones so ordering never leaks a hidden count."""
    events = list(db.scalars(_events_query(include_sample)))
    needle = normalize_company(query or "")
    by_company: dict[str, list[OutcomeEvent]] = {}
    for event in events:
        if (
            needle
            and needle not in event.company_normalized
            and needle not in normalize_company(event.company_display)
        ):
            continue
        by_company.setdefault(event.company_normalized, []).append(event)

    results: list[dict] = []
    for normalized, company_events in by_company.items():
        stats = aggregate_events(company_events)
        results.append(
            {
                "company": Counter(e.company_display for e in company_events).most_common(1)[0][0],
                "company_normalized": normalized,
                "suppressed": stats["suppressed"],
                "contributors_range": stats["contributors_range"],
                "contributors": stats["contributors"],
                "applications": stats["applications"],
                "sample": stats["sample"],
            }
        )
    results.sort(
        key=lambda r: (
            r["suppressed"],
            -(r["applications"] or 0),
            r["company"].lower(),
        )
    )
    return results[:limit]


# ---------------------------------------------------------------------------
# Sample seed (demo page only)
# ---------------------------------------------------------------------------

# Fictional companies, clearly labeled "(sample)" in the display name and
# source="sample" on every row. Northwind/Globex clear k-anonymity so the
# demo page can show real-shaped stats; Initech stays below K to demo the
# suppressed state. (stage_reached, responded, rejected, days, f1)
_SAMPLE_PLAN: dict[str, list[tuple[int, bool, bool, int | None, bool | None]]] = {
    "Northwind Labs (sample)": [
        (5, True, False, 21, True),
        (4, True, True, 14, True),
        (3, True, True, 10, True),
        (3, True, False, 12, True),
        (2, True, True, 7, True),
        (2, True, False, 9, False),
        (1, True, True, 5, False),
        (1, True, False, 6, None),
        (0, True, True, 18, None),
        (0, False, False, None, False),
        (0, False, False, None, None),
        (0, False, False, None, True),
    ],
    "Globex (sample)": [
        (5, True, False, 25, False),
        (3, True, True, 11, False),
        (2, True, True, 8, None),
        (1, True, True, 4, None),
        (0, True, True, 15, False),
        (0, False, False, None, None),
        (0, False, False, None, None),
        (0, False, False, None, None),
    ],
    "Initech (sample)": [
        (3, True, False, 9, True),
        (1, True, True, 6, True),
        (0, False, False, None, None),
    ],
}


def seed_sample(db: Session) -> int:
    """Insert the fictional sample events if none exist. Idempotent;
    returns how many rows were created (0 when already seeded)."""
    existing = db.scalar(select(OutcomeEvent.id).where(OutcomeEvent.source == "sample").limit(1))
    if existing is not None:
        return 0
    created = 0
    for display, rows in _SAMPLE_PLAN.items():
        normalized = normalize_company(display)
        for index, (rank, responded, rejected, days, f1) in enumerate(rows):
            db.add(
                OutcomeEvent(
                    company_normalized=normalized,
                    company_display=display,
                    track="swe",
                    season="summer-2027",
                    stage_reached=rank,
                    responded=responded,
                    rejected=rejected,
                    days_to_response=days,
                    sponsorship_status="unstated",
                    school_type=None,
                    f1=f1,
                    week_bucket="2026-W50",
                    contributor_hash=hashlib.sha256(
                        f"truth-sample:{normalized}:{index}".encode()
                    ).hexdigest(),
                    source="sample",
                    source_application_id=None,
                )
            )
            created += 1
    db.commit()
    return created
