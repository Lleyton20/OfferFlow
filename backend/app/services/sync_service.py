"""The automatic application sync engine.

Every automatic producer — a pasted recruiting email, a CSV/JSON import, the
browser extension, a webhook, or a future mailbox connector — turns what it
observed into a :class:`SyncEventData` and calls :func:`apply_sync_event`.
That one function owns dedupe, conflict resolution, status transitions,
idempotency, and the audit log, so producers stay dumb and the rules stay in
exactly one place.

Conflict resolution, in order:

1. **Idempotency first.** If ``(user_id, idempotency_key)`` was already
   applied, the original outcome is returned as ``duplicate`` and nothing is
   re-applied — no second status-history row, no field changes. Producers
   that do not supply a key get a generated one; imports derive the key from a
   content hash of the row, so re-importing the same file is a no-op while an
   edited row (e.g. a newer status) is a genuinely new event.
2. **Identity.** An event matches an existing application by normalized
   ``job_url`` first (tracking parameters stripped, same normalization as
   extension capture), else by case-insensitive ``company`` + ``role`` created
   within the last 180 days (a full recruiting cycle; older than that, the
   same company+role is treated as a new application season). An event with a
   company but no role — common for rejection emails — matches only when the
   user has exactly one recent application at that company; ambiguous or
   unknown identity is ``blocked``, never guessed. No match creates a new
   application with the event's status (or ``Applied``).
3. **Fields merge gap-fill only.** ``job_url``, ``location``, ``notes`` and
   ``date_applied`` are only filled when empty; sync never overwrites what the
   user typed by hand. Two deliberate exceptions: ``deadline`` is set whenever
   an event provides one (a newer OA/interview deadline supersedes the old
   one — it is operational data owned by the process, not user prose), and
   ``last_synced_at`` always records that sync touched the application.
4. **Status moves forward only.** Standard stages are ranked
   (``STATUS_RANK``); forward moves, including skipping stages, are allowed.
   ``Offer`` and ``Rejected`` are terminal. A backwards move, leaving a
   terminal stage, or an unrecognized status is ``blocked`` — the status is
   left untouched (gap-fill and deadline still merge) and the refusal is
   logged with its reason — unless the event carries ``force=True``, which is
   how a user-confirmed correction gets through. Same status is a merge/no-op,
   never a duplicate history row. A current status that is free text outside
   the standard stages is treated as unranked: a standard incoming status may
   replace it (the pipeline gains structure), an unrecognized incoming status
   may not replace anything without ``force``.

Every applied or refused event writes one ``SyncEvent`` audit row with outcome
``created`` / ``updated`` (status changed) / ``merged`` (fields filled, status
unchanged) / ``noop`` (nothing to change) / ``blocked``. A replayed
idempotency key writes no new row and reports ``duplicate`` with the original
outcome in ``prior_outcome``.
"""

import csv
import hashlib
import io
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.application import Application, ApplicationStatusEvent
from app.models.sync import SyncEvent
from app.services.capture_service import normalize_job_url

STATUS_RANK: dict[str, int] = {
    "Applied": 0,
    "Online Assessment": 1,
    "Recruiter Screen": 2,
    "Technical Interview": 3,
    "Final Round": 4,
    "Offer": 5,
    # Ranked last so any non-terminal stage may move to Rejected; the terminal
    # rule below is what prevents leaving Rejected (or Offer) again.
    "Rejected": 6,
}
TERMINAL_STATUSES = {"Offer", "Rejected"}

_STATUS_ALIASES = {
    "applied": "Applied",
    "application submitted": "Applied",
    "submitted": "Applied",
    "online assessment": "Online Assessment",
    "oa": "Online Assessment",
    "assessment": "Online Assessment",
    "coding assessment": "Online Assessment",
    "recruiter screen": "Recruiter Screen",
    "phone screen": "Recruiter Screen",
    "recruiter call": "Recruiter Screen",
    "technical interview": "Technical Interview",
    "interview": "Technical Interview",
    "interviewing": "Technical Interview",
    "final round": "Final Round",
    "final interview": "Final Round",
    "onsite": "Final Round",
    "on-site": "Final Round",
    "offer": "Offer",
    "offer extended": "Offer",
    "rejected": "Rejected",
    "rejection": "Rejected",
}

# Same company+role further apart than this is a new application, not a dupe.
DEDUPE_WINDOW = timedelta(days=180)


def canonical_status(status: str | None) -> str | None:
    """Map a producer's status wording to a standard stage, or None if unknown."""
    if not status:
        return None
    return _STATUS_ALIASES.get(re.sub(r"\s+", " ", status.strip().lower()))


def can_transition(current: str, incoming: str | None, force: bool = False) -> tuple[bool, str]:
    """Decide whether ``current`` may move to ``incoming``. Pure; no DB access.

    ``incoming`` must already be canonicalized (see :func:`canonical_status`);
    ``None`` means the producer asked for a status we do not recognize.
    Returns ``(allowed, reason)`` — the reason is written to the audit log.
    """
    if incoming is None:
        if force:
            return True, "unrecognized status applied with force"
        return False, "unrecognized status; not a standard stage"
    if incoming == current:
        return True, "already at this stage"
    if force:
        return True, f"forced transition {current} -> {incoming}"
    if current in TERMINAL_STATUSES:
        return False, f"{current} is terminal; leaving it requires force"
    current_rank = STATUS_RANK.get(current)
    if current_rank is None:
        # Free-text current status: let a standard stage give it structure.
        return True, f"replacing unranked status {current!r} with {incoming}"
    if STATUS_RANK[incoming] > current_rank:
        return True, f"forward transition {current} -> {incoming}"
    return False, f"backwards transition {current} -> {incoming} requires force"


@dataclass
class SyncEventData:
    """One observed application fact from an automatic producer."""

    company: str | None
    role: str | None = None
    status: str | None = None
    event_type: str = "status_update"
    source: str = "api"
    idempotency_key: str | None = None
    job_url: str | None = None
    location: str | None = None
    date_applied: str | None = None  # ISO date
    deadline: str | None = None  # ISO date
    notes: str | None = None
    force: bool = False
    detail: str | None = None


@dataclass
class SyncResult:
    outcome: str  # created/updated/merged/noop/blocked/duplicate
    detail: str
    application: Application | None = None
    sync_event: SyncEvent | None = None
    prior_outcome: str | None = None  # set when outcome == "duplicate"

    @property
    def application_id(self) -> int | None:
        return self.application.id if self.application is not None else None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _find_existing(
    db: Session, user_id: int, event: SyncEventData, job_url: str | None
) -> tuple[Application | None, str | None]:
    """Returns (application, blocked_reason). Exactly one is set, or neither
    when the event should create a new application."""
    if job_url:
        candidates = db.scalars(
            select(Application).where(
                Application.user_id == user_id, Application.job_url.is_not(None)
            )
        )
        for candidate in candidates:
            if normalize_job_url(candidate.job_url) == job_url:
                return candidate, None

    if not event.company:
        return None, "no company identified; cannot match or create an application"

    cutoff = _utcnow() - DEDUPE_WINDOW
    company_matches = list(
        db.scalars(
            select(Application)
            .where(
                Application.user_id == user_id,
                func.lower(Application.company) == event.company.strip().lower(),
                Application.created_at >= cutoff,
            )
            .order_by(Application.created_at.desc())
        )
    )
    if event.role:
        role_key = event.role.strip().lower()
        for candidate in company_matches:
            if candidate.role.strip().lower() == role_key:
                return candidate, None
        return None, None  # known company+role, no match: create
    if len(company_matches) == 1:
        return company_matches[0], None
    if not company_matches:
        return None, f"no role identified and no existing application at {event.company}"
    return None, (
        f"no role identified and {len(company_matches)} applications at {event.company}; ambiguous"
    )


def _write_log(
    db: Session,
    user_id: int,
    event: SyncEventData,
    key: str,
    outcome: str,
    detail: str,
    application: Application | None,
    status: str | None,
) -> SyncEvent:
    log = SyncEvent(
        user_id=user_id,
        idempotency_key=key,
        source=event.source,
        event_type=event.event_type,
        company=event.company.strip() if event.company else None,
        role=event.role.strip() if event.role else None,
        status=status,
        outcome=outcome,
        detail=detail,
        application_id=application.id if application is not None else None,
    )
    db.add(log)
    return log


def _prior_result(db: Session, user_id: int, key: str) -> SyncResult | None:
    prior = db.scalar(
        select(SyncEvent).where(SyncEvent.user_id == user_id, SyncEvent.idempotency_key == key)
    )
    if prior is None:
        return None
    application = db.get(Application, prior.application_id) if prior.application_id else None
    return SyncResult(
        outcome="duplicate",
        detail=f"idempotency key already applied with outcome {prior.outcome!r}; not re-applied",
        application=application,
        sync_event=prior,
        prior_outcome=prior.outcome,
    )


def apply_sync_event(db: Session, user_id: int, event: SyncEventData) -> SyncResult:
    """Apply one sync event and commit. See the module docstring for the rules."""
    key = event.idempotency_key or uuid.uuid4().hex
    prior = _prior_result(db, user_id, key)
    if prior is not None:
        return prior

    incoming_status = canonical_status(event.status)
    job_url = normalize_job_url(event.job_url)
    now = _utcnow()

    application, blocked_reason = _find_existing(db, user_id, event, job_url)

    if blocked_reason is not None:
        log = _write_log(db, user_id, event, key, "blocked", blocked_reason, None, incoming_status)
        return _commit(db, user_id, key, SyncResult("blocked", blocked_reason, None, log))

    if application is None:
        # _find_existing only returns (None, None) with company and role set.
        assert event.company and event.role
        status = incoming_status or (event.status.strip() if event.status else "Applied")
        application = Application(
            user_id=user_id,
            company=event.company.strip(),
            role=event.role.strip(),
            date_applied=event.date_applied or date.today().isoformat(),
            status=status,
            job_url=job_url,
            location=event.location,
            notes=event.notes,
            source=event.source,
            deadline=event.deadline,
            last_synced_at=now,
            strengths=[],
            weaknesses=[],
        )
        db.add(application)
        db.flush()
        db.add(
            ApplicationStatusEvent(application_id=application.id, user_id=user_id, status=status)
        )
        detail = event.detail or f"created from {event.source} ({event.event_type})"
        log = _write_log(db, user_id, event, key, "created", detail, application, incoming_status)
        return _commit(db, user_id, key, SyncResult("created", detail, application, log))

    # Existing application: gap-fill fields, then the status transition.
    changed_fields: list[str] = []
    if job_url and not application.job_url:
        application.job_url = job_url
        changed_fields.append("job_url")
    if event.location and not application.location:
        application.location = event.location
        changed_fields.append("location")
    if event.notes and not application.notes:
        application.notes = event.notes
        changed_fields.append("notes")
    if event.deadline and application.deadline != event.deadline:
        # Deliberate exception to gap-fill: the newest deadline supersedes.
        application.deadline = event.deadline
        changed_fields.append("deadline")

    status_changed = False
    transition_blocked: str | None = None
    if event.status:
        allowed, reason = can_transition(application.status, incoming_status, event.force)
        if allowed and incoming_status is not None and incoming_status != application.status:
            previous = application.status
            application.status = incoming_status
            status_changed = True
            db.add(
                ApplicationStatusEvent(
                    application_id=application.id, user_id=user_id, status=incoming_status
                )
            )
            transition_reason = f"status {previous} -> {incoming_status} ({reason})"
        elif allowed and incoming_status is None and event.force:
            # Forced unrecognized status: store the producer's wording verbatim.
            previous = application.status
            application.status = event.status.strip()
            status_changed = application.status != previous
            if status_changed:
                db.add(
                    ApplicationStatusEvent(
                        application_id=application.id,
                        user_id=user_id,
                        status=application.status,
                    )
                )
            transition_reason = f"status {previous} -> {application.status} ({reason})"
        elif allowed:
            transition_reason = f"status unchanged ({reason})"
        else:
            transition_blocked = reason
            transition_reason = f"status not changed: {reason}"
    else:
        transition_reason = "no status in event"

    application.last_synced_at = now

    if transition_blocked:
        outcome = "blocked"
    elif status_changed:
        outcome = "updated"
    elif changed_fields:
        outcome = "merged"
    else:
        outcome = "noop"
    detail = transition_reason
    if changed_fields:
        detail += f"; filled {', '.join(changed_fields)}"
    if event.detail:
        detail += f"; {event.detail}"
    log = _write_log(db, user_id, event, key, outcome, detail, application, incoming_status)
    return _commit(db, user_id, key, SyncResult(outcome, detail, application, log))


def _commit(db: Session, user_id: int, key: str, result: SyncResult) -> SyncResult:
    try:
        db.commit()
    except IntegrityError:
        # A concurrent producer applied the same idempotency key first; the
        # unique constraint caught it. Report the winner's outcome.
        db.rollback()
        prior = _prior_result(db, user_id, key)
        if prior is not None:
            return prior
        raise
    if result.application is not None:
        db.refresh(result.application)
    if result.sync_event is not None:
        db.refresh(result.sync_event)
    return result


def list_sync_log(db: Session, user_id: int, limit: int = 50) -> list[SyncEvent]:
    return list(
        db.scalars(
            select(SyncEvent)
            .where(SyncEvent.user_id == user_id)
            .order_by(SyncEvent.created_at.desc(), SyncEvent.id.desc())
            .limit(limit)
        )
    )


# ---------------------------------------------------------------------------
# CSV / JSON import: tolerant header mapping, then the same apply path.
# ---------------------------------------------------------------------------

_HEADER_ALIASES = {
    "company": "company",
    "employer": "company",
    "organization": "company",
    "organisation": "company",
    "role": "role",
    "title": "role",
    "jobtitle": "role",
    "position": "role",
    "job": "role",
    "status": "status",
    "stage": "status",
    "dateapplied": "date_applied",
    "applieddate": "date_applied",
    "applicationdate": "date_applied",
    "date": "date_applied",
    "deadline": "deadline",
    "duedate": "deadline",
    "url": "job_url",
    "joburl": "job_url",
    "link": "job_url",
    "joblink": "job_url",
    "location": "location",
    "city": "location",
    "notes": "notes",
    "note": "notes",
    "comments": "notes",
    "source": "source",
    "idempotencykey": "idempotency_key",
    "key": "idempotency_key",
}


def _normalize_header(header: str) -> str | None:
    return _HEADER_ALIASES.get(re.sub(r"[^a-z0-9]", "", header.strip().lower()))


def _normalize_date(value: str | None) -> str | None:
    """Accept ISO, MM/DD/YYYY, and 'Month D, YYYY'; return ISO or None."""
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


@dataclass
class ImportResult:
    results: list[SyncResult] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.outcome] = counts.get(result.outcome, 0) + 1
        if self.errors:
            counts["errors"] = len(self.errors)
        return counts


def _row_to_event(
    row: dict, source: str, row_number: int, errors: list[dict]
) -> SyncEventData | None:
    fields: dict[str, str] = {}
    for header, value in row.items():
        if header is None or value is None:
            continue
        field_name = _normalize_header(str(header))
        text = str(value).strip()
        if field_name and text and field_name not in fields:
            fields[field_name] = text

    if not fields.get("company") or not fields.get("role"):
        errors.append({"row": row_number, "error": "missing company or role; row skipped"})
        return None

    for date_field in ("date_applied", "deadline"):
        if fields.get(date_field):
            normalized = _normalize_date(fields[date_field])
            if normalized is None:
                errors.append(
                    {
                        "row": row_number,
                        "error": f"unrecognized {date_field} {fields[date_field]!r}; ignored",
                    }
                )
                del fields[date_field]
            else:
                fields[date_field] = normalized

    # Content-hash key: re-importing the same row is a duplicate no-op, while
    # editing any field (e.g. advancing the status) makes a new event.
    key = fields.pop("idempotency_key", None)
    if key is None:
        canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"))
        key = f"{source}:{hashlib.sha256(canonical.encode()).hexdigest()}"
    row_source = fields.pop("source", source)
    return SyncEventData(
        company=fields.pop("company"),
        role=fields.pop("role"),
        status=fields.pop("status", None),
        event_type="import_row",
        source=row_source,
        idempotency_key=key,
        job_url=fields.pop("job_url", None),
        location=fields.pop("location", None),
        date_applied=fields.pop("date_applied", None),
        deadline=fields.pop("deadline", None),
        notes=fields.pop("notes", None),
    )


def import_csv(db: Session, user_id: int, content: str) -> ImportResult:
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise ValueError("CSV content has no header row")
    mapped = {_normalize_header(name) for name in reader.fieldnames if name}
    if "company" not in mapped or "role" not in mapped:
        raise ValueError(
            f"CSV must have company and role columns (got headers: {', '.join(reader.fieldnames)})"
        )
    outcome = ImportResult()
    # Row numbers count the header as row 1, matching spreadsheet display.
    for index, row in enumerate(reader, start=2):
        if not any(value and str(value).strip() for value in row.values()):
            continue
        event = _row_to_event(row, "csv_import", index, outcome.errors)
        if event is not None:
            outcome.results.append(apply_sync_event(db, user_id, event))
    return outcome


def import_json(db: Session, user_id: int, content: str) -> ImportResult:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ValueError(f"content is not valid JSON: {exc.msg}") from exc
    if isinstance(parsed, dict) and isinstance(parsed.get("applications"), list):
        parsed = parsed["applications"]
    if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
        raise ValueError("JSON import expects a list of objects")
    outcome = ImportResult()
    for index, row in enumerate(parsed, start=1):
        event = _row_to_event(row, "json_import", index, outcome.errors)
        if event is not None:
            outcome.results.append(apply_sync_event(db, user_id, event))
    return outcome
