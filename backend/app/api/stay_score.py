"""Public Stay Score: does this company sponsor, in one honest number?

``GET /stay-score?company=...`` needs no auth — it is the shareable,
no-signup answer to "will this company sponsor me?" — so it is rate-limited
per IP instead (60/hour). It reuses the sponsorship service
(``app/services/sponsorship.py``): the H-1B employer dataset for company
history and the posting classifier for the company's active postings.

Scoring, deliberately conservative and fully documented in the response's
``methodology`` field:

- Unknown company (no dataset match): ``stay_score`` is null. We do not
  guess, and absence from the dataset is not evidence a company never
  sponsors.
- Known sponsor, seed-only record (no verified approval count in the
  dataset): flat base score of 70, labeled as curated seed in the response
  (``data_kind: "curated_seed"``). No approval numbers are invented.
- Known sponsor with real approval counts (a USCIS H-1B Employer Data Hub
  import; ``data_kind: "uscis"``): log-scaled base,
  ``40 + 15 * log10(approvals)``, capped at 95 — 10 approvals is 55, 100 is
  70, 1,000 is 85, and 0-1 approvals floor at 40. The response carries the
  counts themselves (approvals, denials, initial/continuing split), the
  fiscal year, and the source, so the score never floats free of its data.
  Denials are reported for context; they are not part of the formula.
- Postings adjustment: the company's active postings on OfferFlow (up to
  500 most recent, searched among the 20,000 most recent active postings)
  are classified; the score moves by ``round(20 * (friendly - excluded) /
  classified)``, bounded to +/-20. Silent postings (including ones whose
  only signal is the company's own H-1B history) count as ``unstated`` and
  dilute the adjustment toward zero. The final score is clamped to 0-100.

The response models live in this module rather than ``app/schemas/`` so the
endpoint ships as a single self-contained file.
"""

import logging
import math
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.job import JobPosting
from app.rate_limit import RateLimiter, client_ip
from app.services.sponsorship import (
    LABELS,
    EmployerRecord,
    classify_posting,
    employer_evidence,
    lookup_employer,
    normalize_company,
)

router = APIRouter(tags=["stay-score"])

logger = logging.getLogger(__name__)

# Public and unauthenticated, so the budget is per IP: generous for a person
# checking a handful of companies, tight enough to blunt scripted scraping.
stay_score_limiter = RateLimiter(limit=60, window_seconds=3600)  # per IP

SEED_BASE_SCORE = 70
APPROVALS_BASE_CAP = 95
MAX_POSTINGS_ADJUSTMENT = 20
# Bulk + capped aggregate: scan (id, company) for at most this many of the
# most recent active postings, then classify at most this many of the
# company's own. Keeps a public endpoint's worst case bounded.
MAX_POSTINGS_SCANNED = 20_000
MAX_POSTINGS_CLASSIFIED = 500

DISCLAIMER = "History is not a guarantee — verify sponsorship on the posting. Not legal advice."

CPT_OPT_NOTE = (
    "H-1B history speaks to sponsorship after graduation. For an internship, "
    "what matters is whether the posting accepts F-1 students on CPT (or OPT "
    "after graduation) — check the posting's work-authorization wording. "
    "Silence on sponsorship is not an exclusion."
)

HOW_IT_WORKS = (
    "We match the company name — aliases and suffixes like LLC or Inc. "
    "included — against our H-1B employer dataset, then classify the "
    "sponsorship wording of the company's active postings on OfferFlow "
    f"(up to {MAX_POSTINGS_CLASSIFIED} most recent): postings that mention "
    "sponsorship raise the score, postings that exclude it lower the score, "
    "and silent postings leave it closer to the base. If the company is not "
    "in the dataset we return no score rather than guessing."
)

_ADJUSTMENT_TEXT = (
    f"Postings adjustment: round({MAX_POSTINGS_ADJUSTMENT} * (friendly - excluded) / "
    f"classified) over up to {MAX_POSTINGS_CLASSIFIED} of the company's most recent "
    f"active postings, bounded to +/-{MAX_POSTINGS_ADJUSTMENT}; the final score is "
    "clamped to 0-100."
)


class PostingsSummary(BaseModel):
    """Sponsorship-wording counts over the company's classified active
    postings. ``active`` is the number classified, so it always equals
    ``excluded + friendly + unstated``; all zeros when the company has no
    active postings here (or the postings table is unavailable)."""

    active: int = 0
    excluded: int = 0
    friendly: int = 0
    unstated: int = 0


class StayScoreResponse(BaseModel):
    company: str  # as queried (trimmed)
    matched_company: str | None  # canonical dataset name, or null if unknown
    status: Literal["h1b_history", "unknown"]
    label: str
    evidence: str | None
    stay_score: int | None  # 0-100, or null when unknown — never guessed
    approvals: int | None  # real dataset count, or null when seed-only/unknown
    approvals_year: int | None  # fiscal year of the counts, when known
    denials: int | None  # same fiscal year, context only (not in the formula)
    initial_approvals: int | None
    continuing_approvals: int | None
    initial_denials: int | None
    continuing_denials: int | None
    # "uscis" / "reported_counts" when real counts back the score,
    # "curated_seed" for a seed-only known sponsor, null when unknown.
    data_kind: Literal["uscis", "reported_counts", "curated_seed"] | None
    source: str | None
    postings: PostingsSummary
    methodology: str
    cpt_opt_note: str
    how_it_works: str
    disclaimer: str


def _base_score(record: EmployerRecord) -> int:
    if record.approvals is None:
        return SEED_BASE_SCORE
    # Log-scaled so volume matters without the largest sponsors pinning the
    # scale: 0-1 approvals -> 40 (floor), 10 -> 55, 100 -> 70, 1,000 -> 85.
    scaled = 40 + 15 * math.log10(max(1, record.approvals))
    return min(APPROVALS_BASE_CAP, round(scaled))


def _postings_adjustment(postings: PostingsSummary) -> int:
    if postings.active == 0:
        return 0
    raw = round(MAX_POSTINGS_ADJUSTMENT * (postings.friendly - postings.excluded) / postings.active)
    return max(-MAX_POSTINGS_ADJUSTMENT, min(MAX_POSTINGS_ADJUSTMENT, raw))


def _is_same_company(posting_company: str, queried: str, record: EmployerRecord | None) -> bool:
    """True when a posting belongs to the queried company. Alias-aware via
    the dataset (an "Alphabet" posting counts for "Google"), plus a
    normalized prefix match for name variants the dataset does not list
    ("Acme Labs" for "Acme")."""
    if record is not None:
        posting_record = lookup_employer(posting_company)
        if posting_record is not None and posting_record.company == record.company:
            return True
    normalized = normalize_company(posting_company)
    targets = {normalize_company(queried)}
    if record is not None:
        targets.add(normalize_company(record.company))
    return any(
        normalized == target
        or normalized.startswith(target + " ")
        or target.startswith(normalized + " ")
        for target in targets
        if target and normalized
    )


def _postings_summary(db: Session, queried: str, record: EmployerRecord | None) -> PostingsSummary:
    """Classify the company's active postings in bulk. Two bounded queries:
    (id, company) for the most recent active postings to find the company's
    own (alias matching has to happen in Python), then title + description
    for at most MAX_POSTINGS_CLASSIFIED of them. Degrades to zeros if the
    postings table is unavailable — the dataset answer still stands."""
    try:
        recent = db.execute(
            select(JobPosting.id, JobPosting.company)
            .where(JobPosting.is_active.is_(True))
            .order_by(JobPosting.first_seen_at.desc(), JobPosting.id.desc())
            .limit(MAX_POSTINGS_SCANNED)
        ).all()
        matched_ids = [
            job_id
            for job_id, posting_company in recent
            if _is_same_company(posting_company, queried, record)
        ][:MAX_POSTINGS_CLASSIFIED]
        if not matched_ids:
            return PostingsSummary()
        rows = db.execute(
            select(JobPosting.company, JobPosting.title, JobPosting.description).where(
                JobPosting.id.in_(matched_ids)
            )
        ).all()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("Stay Score postings aggregate unavailable: %s", exc)
        return PostingsSummary()

    summary = PostingsSummary()
    for posting_company, title, description in rows:
        status = classify_posting(posting_company, title, description).status
        summary.active += 1
        if status == "excluded":
            summary.excluded += 1
        elif status == "friendly":
            summary.friendly += 1
        else:
            # "unstated", and "h1b_history" (the posting itself is silent;
            # only the company's history speaks) both read as unstated here.
            summary.unstated += 1
    return summary


def _methodology(queried: str, record: EmployerRecord | None) -> str:
    if record is None:
        return (
            f"No score: {queried} is not in our H-1B employer dataset, so we "
            "don't guess. Absence from the dataset is not evidence that a "
            "company never sponsors — check the posting itself."
        )
    if record.approvals is None:
        base = (
            f"Seed-only score: {record.company} is in our curated seed of known "
            "H-1B sponsors, but the dataset has no verified approval count for "
            f"it yet, so it gets a flat base score of {SEED_BASE_SCORE}/100 — "
            "no approval numbers are invented. Importing USCIS H-1B Employer "
            "Data Hub figures replaces this flat base with a count-based one."
        )
    else:
        year = f" in FY{record.year}" if record.year else ""
        split = ""
        if record.initial_approvals is not None or record.continuing_approvals is not None:
            split = (
                f" ({record.initial_approvals or 0:,} initial + "
                f"{record.continuing_approvals or 0:,} continuing approvals)"
            )
        denials = (
            f" {record.denials:,} denials in the same fiscal year are shown "
            "for context and are not part of the formula."
            if record.denials is not None
            else ""
        )
        base = (
            f"Base score is log-scaled from {record.approvals:,} reported H-1B "
            f"approvals{year} ({record.source}){split}: "
            f"40 + 15 * log10(approvals), capped at {APPROVALS_BASE_CAP}."
            f"{denials}"
        )
    return f"{base} {_ADJUSTMENT_TEXT}"


@router.get("/stay-score", response_model=StayScoreResponse)
def stay_score(
    request: Request,
    company: str = Query(min_length=1, max_length=200),
    db: Session = Depends(get_db),
) -> StayScoreResponse:
    """Public, no auth: a company's sponsorship history as one honest score."""
    stay_score_limiter.check(client_ip(request))
    queried = company.strip()
    if not queried:
        raise HTTPException(status_code=422, detail="company must not be blank")

    record = lookup_employer(queried)
    postings = _postings_summary(db, queried, record)

    score: int | None = None
    if record is not None:
        score = max(0, min(100, _base_score(record) + _postings_adjustment(postings)))

    return StayScoreResponse(
        company=queried,
        matched_company=record.company if record else None,
        status="h1b_history" if record else "unknown",
        label=LABELS["h1b_history"] if record else "No H-1B history in our dataset",
        evidence=employer_evidence(record) if record else None,
        stay_score=score,
        approvals=record.approvals if record else None,
        approvals_year=record.year if record else None,
        denials=record.denials if record else None,
        initial_approvals=record.initial_approvals if record else None,
        continuing_approvals=record.continuing_approvals if record else None,
        initial_denials=record.initial_denials if record else None,
        continuing_denials=record.continuing_denials if record else None,
        data_kind=record.data_kind if record else None,
        source=record.source if record else None,
        postings=postings,
        methodology=_methodology(queried, record),
        cpt_opt_note=CPT_OPT_NOTE,
        how_it_works=HOW_IT_WORKS,
        disclaimer=DISCLAIMER,
    )
