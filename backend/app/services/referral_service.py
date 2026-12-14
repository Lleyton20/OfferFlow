"""Referral chain + CPT employer database service (v1).

Rules enforced here:

- Slots: a pledge's used slots are its accepted/completed requests.
  Pending asks never consume a slot, so a pledge can collect more asks
  than it has slots; accepting is where capacity is enforced and it can
  never exceed ``slots_total`` (the pledge row is locked FOR UPDATE on
  databases that support it, so two simultaneous accepts can't both take
  the last slot). Declining an accepted request frees its slot.
- Ownership: only the pledger can respond to a request or delete
  (deactivate) a pledge. Non-owners get the same "not found" as a
  missing row, so ids can't be probed.
- Privacy: responses carry display names only — never emails or user
  ids. CPT reports store no user id at all, only a salted HMAC of it
  (salt from ``REFERRAL_HASH_SALT``, falling back to ``TRUTH_HASH_SALT``
  then ``JWT_SECRET_KEY``, mirroring the Truth Engine), and CPT
  aggregates are suppressed below ``K_ANONYMITY`` distinct contributors,
  with the OPT subgroup suppressed on its own count the same way.
"""

import hashlib
import hmac
import os
from collections import Counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.referrals import (
    SLOT_HOLDING_STATUSES,
    CptReport,
    ReferralPledge,
    ReferralRequest,
)
from app.models.user import User
from app.services.sponsorship import normalize_company

K_ANONYMITY = 5

# Allowed PATCH transitions. Completed/declined are terminal; declining an
# accepted request withdraws the referral and frees the slot.
_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"accepted", "declined"},
    "accepted": {"completed", "declined"},
    "declined": set(),
    "completed": set(),
}


class ReferralError(Exception):
    """Domain error carrying the HTTP status the API should return."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def contributor_hash(user_id: int) -> str:
    """Salted HMAC-SHA256 of a user id for CPT reports. Never reversible
    to the id without the salt, and never exposed by the API."""
    salt = (
        os.getenv("REFERRAL_HASH_SALT")
        or os.getenv("TRUTH_HASH_SALT")
        or os.getenv("JWT_SECRET_KEY", "dev-secret-change-me-in-production-please-32b")
    )
    return hmac.new(
        salt.encode(), f"cpt-contributor:{user_id}".encode(), hashlib.sha256
    ).hexdigest()


def display_name(user: User | None) -> str:
    name = (user.full_name or "").strip() if user else ""
    return name or "Community member"


def _display_names(db: Session, user_ids: set[int]) -> dict[int, str]:
    if not user_ids:
        return {}
    users = db.scalars(select(User).where(User.id.in_(user_ids)))
    return {user.id: display_name(user) for user in users}


# ---------------------------------------------------------------------------
# Pledges
# ---------------------------------------------------------------------------


def pledge_read(pledge: ReferralPledge, pledger_name: str, viewer_id: int) -> dict:
    return {
        "id": pledge.id,
        "company": pledge.company,
        "company_normalized": pledge.company_normalized,
        "role_area": pledge.role_area,
        "slots_total": pledge.slots_total,
        "slots_used": pledge.slots_used,
        "slots_remaining": pledge.slots_remaining,
        "notes": pledge.notes,
        "is_active": pledge.is_active,
        "pledger_name": pledger_name,
        "is_mine": pledge.user_id == viewer_id,
        "created_at": pledge.created_at,
    }


def list_pledges(
    db: Session,
    viewer: User,
    *,
    company: str | None = None,
    include_full: bool = False,
    limit: int = 100,
) -> list[dict]:
    """Active pledges for the board, newest first. By default only ones
    with a slot remaining; ``include_full`` also shows exhausted pledges.
    ``company`` matches on the normalized name (substring)."""
    stmt = (
        select(ReferralPledge)
        .options(selectinload(ReferralPledge.requests))
        .where(ReferralPledge.is_active.is_(True))
        .order_by(ReferralPledge.created_at.desc(), ReferralPledge.id.desc())
    )
    needle = normalize_company(company or "")
    if needle:
        stmt = stmt.where(ReferralPledge.company_normalized.contains(needle))
    pledges = list(db.scalars(stmt))
    if not include_full:
        pledges = [pledge for pledge in pledges if pledge.slots_remaining > 0]
    pledges = pledges[:limit]
    names = _display_names(db, {pledge.user_id for pledge in pledges})
    return [
        pledge_read(pledge, names.get(pledge.user_id, "Community member"), viewer.id)
        for pledge in pledges
    ]


def create_pledge(
    db: Session,
    user: User,
    *,
    company: str,
    role_area: str,
    slots_total: int,
    notes: str | None,
) -> dict:
    normalized = normalize_company(company)
    if not normalized:
        raise ReferralError(422, "Company name could not be understood.")
    pledge = ReferralPledge(
        user_id=user.id,
        company=company,
        company_normalized=normalized,
        role_area=role_area,
        slots_total=slots_total,
        notes=notes,
        is_active=True,
    )
    db.add(pledge)
    db.commit()
    db.refresh(pledge)
    return pledge_read(pledge, display_name(user), user.id)


def delete_pledge(db: Session, user: User, pledge_id: int) -> None:
    """Soft-delete (deactivate) the caller's own pledge. Anyone else's —
    or a missing/already-inactive one — is a 404."""
    pledge = db.get(ReferralPledge, pledge_id)
    if pledge is None or pledge.user_id != user.id or not pledge.is_active:
        raise ReferralError(404, "Pledge not found")
    pledge.is_active = False
    db.commit()


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------


def _request_read(request: ReferralRequest, counterpart_name: str) -> dict:
    return {
        "id": request.id,
        "pledge_id": request.pledge_id,
        "company": request.pledge.company,
        "role_area": request.pledge.role_area,
        "message": request.message,
        "resume_url": request.resume_url,
        "status": request.status,
        "counterpart_name": counterpart_name,
        "created_at": request.created_at,
        "updated_at": request.updated_at,
    }


def create_request(
    db: Session,
    user: User,
    pledge_id: int,
    *,
    message: str,
    resume_url: str | None,
) -> dict:
    """Ask for a referral. Pending asks don't consume slots, so a full
    pledge still accepts asks (the pledger may decline someone else and
    free a slot); capacity bites at accept time. One live ask per person
    per pledge: a second ask while pending/accepted/completed is a 409,
    but re-asking after a decline is allowed."""
    pledge = db.get(ReferralPledge, pledge_id)
    if pledge is None or not pledge.is_active:
        raise ReferralError(404, "Pledge not found")
    if pledge.user_id == user.id:
        raise ReferralError(400, "You cannot request a referral from your own pledge.")
    existing = db.scalar(
        select(ReferralRequest).where(
            ReferralRequest.pledge_id == pledge.id,
            ReferralRequest.requester_id == user.id,
            ReferralRequest.status != "declined",
        )
    )
    if existing is not None:
        raise ReferralError(409, "You already have a request on this pledge.")
    request = ReferralRequest(
        requester_id=user.id,
        pledge_id=pledge.id,
        message=message,
        resume_url=resume_url,
        status="pending",
    )
    db.add(request)
    db.commit()
    db.refresh(request)
    pledger = db.get(User, pledge.user_id)
    return _request_read(request, display_name(pledger))


def list_requests(db: Session, user: User) -> dict:
    """The caller's sent and received requests, newest first each."""
    sent = list(
        db.scalars(
            select(ReferralRequest)
            .options(selectinload(ReferralRequest.pledge))
            .where(ReferralRequest.requester_id == user.id)
            .order_by(ReferralRequest.created_at.desc(), ReferralRequest.id.desc())
        )
    )
    received = list(
        db.scalars(
            select(ReferralRequest)
            .join(ReferralPledge, ReferralRequest.pledge_id == ReferralPledge.id)
            .options(selectinload(ReferralRequest.pledge))
            .where(ReferralPledge.user_id == user.id)
            .order_by(ReferralRequest.created_at.desc(), ReferralRequest.id.desc())
        )
    )
    names = _display_names(
        db,
        {request.pledge.user_id for request in sent}
        | {request.requester_id for request in received},
    )
    return {
        "sent": [
            _request_read(request, names.get(request.pledge.user_id, "Community member"))
            for request in sent
        ],
        "received": [
            _request_read(request, names.get(request.requester_id, "Community member"))
            for request in received
        ],
    }


def respond_to_request(db: Session, user: User, request_id: int, *, status: str) -> dict:
    """The pledger accepts/declines/completes a request. Only the pledger
    may respond; anyone else (including the requester) gets a 404.
    Accepting enforces slot capacity and can never exceed slots_total."""
    request = db.get(ReferralRequest, request_id)
    if request is None:
        raise ReferralError(404, "Request not found")
    # Lock the pledge row so concurrent accepts serialize on capacity
    # (a no-op on SQLite, a real row lock on Postgres).
    pledge = db.scalar(
        select(ReferralPledge).where(ReferralPledge.id == request.pledge_id).with_for_update()
    )
    if pledge is None or pledge.user_id != user.id:
        raise ReferralError(404, "Request not found")
    if status not in _TRANSITIONS.get(request.status, set()):
        raise ReferralError(409, f"A {request.status} request cannot become {status}.")
    if status == "accepted":
        used = db.scalar(
            select(func.count(ReferralRequest.id)).where(
                ReferralRequest.pledge_id == pledge.id,
                ReferralRequest.status.in_(SLOT_HOLDING_STATUSES),
            )
        )
        if (used or 0) >= pledge.slots_total:
            raise ReferralError(409, "No referral slots remaining on this pledge.")
    request.status = status
    db.commit()
    db.refresh(request)
    requester = db.get(User, request.requester_id)
    return _request_read(request, display_name(requester))


# ---------------------------------------------------------------------------
# CPT employer database
# ---------------------------------------------------------------------------


def record_cpt_report(
    db: Session,
    user: User,
    *,
    company: str,
    cpt_accepted: bool,
    opt_accepted: bool | None,
    season: str,
    school_type: str | None,
) -> tuple[dict, bool]:
    """Opt-in report. One per person per company per season: reporting
    again updates the existing row. Returns (read dict, created?)."""
    normalized = normalize_company(company)
    if not normalized:
        raise ReferralError(422, "Company name could not be understood.")
    contributor = contributor_hash(user.id)
    report = db.scalar(
        select(CptReport).where(
            CptReport.contributor_hash == contributor,
            CptReport.company_normalized == normalized,
            CptReport.season == season,
        )
    )
    created = report is None
    if report is None:
        report = CptReport(
            contributor_hash=contributor,
            company_normalized=normalized,
            season=season,
        )
        db.add(report)
    report.company_display = company
    report.cpt_accepted = cpt_accepted
    report.opt_accepted = opt_accepted
    report.school_type = school_type
    db.commit()
    db.refresh(report)
    return (
        {
            "company": report.company_display,
            "company_normalized": report.company_normalized,
            "cpt_accepted": report.cpt_accepted,
            "opt_accepted": report.opt_accepted,
            "season": report.season,
            "school_type": report.school_type,
            "created_at": report.created_at,
            "updated_at": report.updated_at,
        },
        created,
    )


def _confidence(contributors: int) -> str:
    if contributors >= 100:
        return "strong"
    if contributors >= 20:
        return "solid"
    return "early signal"


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def aggregate_cpt_reports(reports: list[CptReport]) -> dict:
    """Pooled stats over one company's reports, k-anonymity suppressed.

    Pure function of the report list so the math is directly testable.
    Below K distinct contributors every count/rate is hidden; the OPT
    rate is hidden unless the subgroup that answered for OPT alone has
    K distinct contributors.
    """
    contributors = len({report.contributor_hash for report in reports})
    if contributors < K_ANONYMITY:
        return {
            "suppressed": True,
            "contributors_range": f"<{K_ANONYMITY}",
            "contributors": None,
            "reports": None,
            "cpt_acceptance_rate": None,
            "opt_acceptance_rate": None,
            "opt_suppressed": True,
            "confidence": None,
        }

    opt_reports = [report for report in reports if report.opt_accepted is not None]
    opt_contributors = len({report.contributor_hash for report in opt_reports})
    opt_suppressed = opt_contributors < K_ANONYMITY
    return {
        "suppressed": False,
        "contributors_range": None,
        "contributors": contributors,
        "reports": len(reports),
        "cpt_acceptance_rate": _rate(
            sum(1 for report in reports if report.cpt_accepted), len(reports)
        ),
        "opt_acceptance_rate": (
            None
            if opt_suppressed
            else _rate(
                sum(1 for report in opt_reports if report.opt_accepted),
                len(opt_reports),
            )
        ),
        "opt_suppressed": opt_suppressed,
        "confidence": _confidence(contributors),
    }


def _company_read(normalized: str, reports: list[CptReport], fallback_display: str) -> dict:
    display = (
        Counter(report.company_display for report in reports).most_common(1)[0][0]
        if reports
        else fallback_display
    )
    return {
        "company": display,
        "company_normalized": normalized,
        **aggregate_cpt_reports(reports),
    }


def cpt_company_stats(db: Session, company: str) -> dict:
    """Pooled (all seasons) stats for one company; display name or
    normalized key both work. Unknown companies return the same
    suppressed shape as below-threshold ones."""
    normalized = normalize_company(company or "")
    reports: list[CptReport] = []
    if normalized:
        reports = list(
            db.scalars(select(CptReport).where(CptReport.company_normalized == normalized))
        )
    return _company_read(normalized, reports, company.strip())


def search_cpt_companies(db: Session, query: str, *, limit: int = 50) -> list[dict]:
    """Companies with CPT reports matching ``query`` (substring of the
    normalized or display name; empty lists all). Suppressed companies
    are flagged with no counts and sort alphabetically after
    unsuppressed ones, so ordering never leaks a hidden count."""
    needle = normalize_company(query or "")
    by_company: dict[str, list[CptReport]] = {}
    for report in db.scalars(select(CptReport)):
        if (
            needle
            and needle not in report.company_normalized
            and needle not in normalize_company(report.company_display)
        ):
            continue
        by_company.setdefault(report.company_normalized, []).append(report)

    results = [
        _company_read(normalized, reports, normalized) for normalized, reports in by_company.items()
    ]
    results.sort(key=lambda r: (r["suppressed"], -(r["reports"] or 0), r["company"].lower()))
    return results[:limit]
