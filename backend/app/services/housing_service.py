"""Housing match scoring, cohort seasons, and connection privacy helpers.

Match scoring (0-100), applied only to profiles that already pass the hard
requirements — same city (case-insensitive) and at least one overlapping
day between the two date ranges:

- ``date_overlap`` 0-30: 30 x overlap_days / shorter stay length, so a
  candidate covering your whole stay scores the full 30.
- ``budget`` 0-20: 20 x (1 - |a-b| / max(a,b)) on budget_max_cents.
- ``sleep_schedule`` 0-15: same 15, either "flexible" 7.5, opposite 0.
- ``cleanliness`` 0-10: 10 x (1 - |a-b| / 4) on the 1-5 scale.
- ``guests`` 0-10: same preference 10, adjacent on the
  frequent>occasional>rare>no_guests scale 5, further apart 0.
- ``languages`` 0-10: sharing at least one language earns 5 plus 5 x
  Jaccard similarity of the two language sets; no shared language 0.
- ``school`` 0-5: same school (case-insensitive) 5, different 0.

Missing optional fields score a neutral half of that component rather than
0, so leaving a field blank never sinks an otherwise good match.
Gender preference is stored/shown but never scored (profiles carry no
gender field to match it against).
"""

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.housing import ConnectionRequest, RoommateProfile

_GUESTS_ORDER = {"frequent": 0, "occasional": 1, "rare": 2, "no_guests": 3}


def normalize_city(city: str) -> str:
    return " ".join(city.strip().lower().split())


def season_for_date(day: date) -> str:
    """Cohort season slug for a start date, e.g. 2027-06-01 -> summer-2027.

    December belongs to the winter that ends the following year, so
    2026-12-15 -> winter-2027, grouping it with Jan/Feb 2027 arrivals.
    """
    if day.month == 12:
        return f"winter-{day.year + 1}"
    if day.month in (1, 2):
        return f"winter-{day.year}"
    if day.month in (3, 4, 5):
        return f"spring-{day.year}"
    if day.month in (6, 7, 8):
        return f"summer-{day.year}"
    return f"fall-{day.year}"


def overlap_days(start_a: date, end_a: date | None, start_b: date, end_b: date | None) -> int:
    """Inclusive overlapping days between two ranges; a None end is
    open-ended, so overlap is then bounded by the other range (or, if both
    are open-ended, counted from the later start to that same day = 1...
    callers with two open ends should treat any overlap as unbounded;
    listings use this only for filtering, profiles always have end dates).
    """
    latest_start = max(start_a, start_b)
    ends = [end for end in (end_a, end_b) if end is not None]
    if not ends:
        return 1  # both open-ended: they overlap indefinitely
    earliest_end = min(ends)
    return max(0, (earliest_end - latest_start).days + 1)


def score_match(
    me: RoommateProfile, other: RoommateProfile
) -> tuple[float, dict[str, float], list[str], int] | None:
    """Score ``other`` against ``me``; None when a hard requirement fails
    (different city or no date overlap). Returns
    (score, breakdown, reasons, overlap_days)."""
    if normalize_city(me.city) != normalize_city(other.city):
        return None
    overlap = overlap_days(me.start_date, me.end_date, other.start_date, other.end_date)
    if overlap <= 0:
        return None

    breakdown: dict[str, float] = {}
    reasons: list[str] = [f"overlapping dates ({overlap} days)"]

    my_days = (me.end_date - me.start_date).days + 1
    their_days = (other.end_date - other.start_date).days + 1
    breakdown["date_overlap"] = round(30 * overlap / min(my_days, their_days), 2)

    if me.budget_max_cents and other.budget_max_cents:
        diff = abs(me.budget_max_cents - other.budget_max_cents)
        breakdown["budget"] = round(
            20 * (1 - diff / max(me.budget_max_cents, other.budget_max_cents)), 2
        )
        if diff == 0:
            reasons.append("same budget")
    else:
        breakdown["budget"] = 10.0

    if me.sleep_schedule and other.sleep_schedule:
        if me.sleep_schedule == other.sleep_schedule:
            breakdown["sleep_schedule"] = 15.0
            reasons.append("same sleep schedule")
        elif "flexible" in (me.sleep_schedule, other.sleep_schedule):
            breakdown["sleep_schedule"] = 7.5
        else:
            breakdown["sleep_schedule"] = 0.0
    else:
        breakdown["sleep_schedule"] = 7.5

    if me.cleanliness is not None and other.cleanliness is not None:
        breakdown["cleanliness"] = round(10 * (1 - abs(me.cleanliness - other.cleanliness) / 4), 2)
        if me.cleanliness == other.cleanliness:
            reasons.append("same cleanliness level")
    else:
        breakdown["cleanliness"] = 5.0

    if me.guests_preference and other.guests_preference:
        distance = abs(_GUESTS_ORDER[me.guests_preference] - _GUESTS_ORDER[other.guests_preference])
        breakdown["guests"] = 10.0 if distance == 0 else 5.0 if distance == 1 else 0.0
        if distance == 0:
            reasons.append("same guests preference")
    else:
        breakdown["guests"] = 5.0

    my_langs = {lang.strip().lower() for lang in (me.languages or []) if lang.strip()}
    their_langs = {lang.strip().lower() for lang in (other.languages or []) if lang.strip()}
    if my_langs and their_langs:
        shared = my_langs & their_langs
        if shared:
            jaccard = len(shared) / len(my_langs | their_langs)
            breakdown["languages"] = round(5 + 5 * jaccard, 2)
            reasons.append(f"shared language: {sorted(shared)[0].title()}")
        else:
            breakdown["languages"] = 0.0
    else:
        breakdown["languages"] = 5.0

    if me.school and other.school:
        if me.school.strip().lower() == other.school.strip().lower():
            breakdown["school"] = 5.0
            reasons.append("same school")
        else:
            breakdown["school"] = 0.0
    else:
        breakdown["school"] = 2.5

    return round(sum(breakdown.values()), 2), breakdown, reasons, overlap


def pair_connections(db: Session, user_a: int, user_b: int) -> list[ConnectionRequest]:
    """All connection rows between a pair, either direction, either kind."""
    return list(
        db.scalars(
            select(ConnectionRequest).where(
                or_(
                    (ConnectionRequest.requester_id == user_a)
                    & (ConnectionRequest.recipient_id == user_b),
                    (ConnectionRequest.requester_id == user_b)
                    & (ConnectionRequest.recipient_id == user_a),
                )
            )
        )
    )


def is_blocked(db: Session, user_a: int, user_b: int) -> bool:
    return any(row.status == "blocked" for row in pair_connections(db, user_a, user_b))


def has_accepted_connection(db: Session, user_a: int, user_b: int) -> bool:
    if user_a == user_b:
        return True
    return any(row.status == "accepted" for row in pair_connections(db, user_a, user_b))


def blocked_user_ids(db: Session, user_id: int) -> set[int]:
    """Everyone in a blocked pair with ``user_id`` (either direction)."""
    rows = db.scalars(
        select(ConnectionRequest).where(
            ConnectionRequest.status == "blocked",
            or_(
                ConnectionRequest.requester_id == user_id,
                ConnectionRequest.recipient_id == user_id,
            ),
        )
    )
    ids: set[int] = set()
    for row in rows:
        ids.add(row.recipient_id if row.requester_id == user_id else row.requester_id)
    return ids


def accepted_user_ids(db: Session, user_id: int) -> set[int]:
    """Everyone with an accepted connection to ``user_id`` (either kind)."""
    rows = db.scalars(
        select(ConnectionRequest).where(
            ConnectionRequest.status == "accepted",
            or_(
                ConnectionRequest.requester_id == user_id,
                ConnectionRequest.recipient_id == user_id,
            ),
        )
    )
    ids: set[int] = set()
    for row in rows:
        ids.add(row.recipient_id if row.requester_id == user_id else row.requester_id)
    return ids
