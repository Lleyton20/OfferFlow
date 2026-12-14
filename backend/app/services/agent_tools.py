"""Deterministic tools the in-app assistant can call over the user's own data.

Every tool reads only rows belonging to ``user_id`` and returns a structured
dict plus a human-readable ``summary`` that cites the actual records
(company / role / status / dates) it is based on. Nothing here invents a
status, date, or company: when a record is missing the tool says so.

The same registry powers three callers:
- the deterministic assistant (``agent_service``) when no LLM key is set,
- the LLM assistant (``assistant_ai_service``) via Anthropic tool calling,
- the transparency endpoints ``GET/POST /assistant/tools``.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.application import Application
from app.models.contact import Contact
from app.models.ecosystem import RoadmapProgress
from app.models.intelligence import NEWS_CATEGORIES, NewsItem
from app.models.interview import InterviewSession
from app.models.user import User

STAGES = [
    "Applied",
    "Online Assessment",
    "Recruiter Screen",
    "Technical Interview",
    "Final Round",
    "Offer",
    "Rejected",
]
CLOSED_STATUSES = {"Offer", "Rejected"}
STALE_DAYS = 14


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _today(today: date | None = None) -> date:
    return today or datetime.now(timezone.utc).date()


def parse_date(value: Any) -> date | None:
    """Best-effort parse of the ISO date/datetime strings stored on records."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _as_date(value: datetime | date | None) -> date | None:
    if value is None:
        return None
    return value.date() if isinstance(value, datetime) else value


def _applications(db: Session, user_id: int) -> list[Application]:
    return list(
        db.scalars(
            select(Application)
            .where(Application.user_id == user_id)
            .options(selectinload(Application.status_history))
            .order_by(Application.updated_at.desc(), Application.id.desc())
        )
    )


def _contacts(db: Session, user_id: int) -> list[Contact]:
    return list(
        db.scalars(
            select(Contact)
            .where(Contact.user_id == user_id)
            .order_by(Contact.follow_up_date.asc().nulls_last(), Contact.id)
        )
    )


def _interviews(db: Session, user_id: int) -> list[InterviewSession]:
    return list(
        db.scalars(
            select(InterviewSession)
            .where(InterviewSession.user_id == user_id)
            .order_by(InterviewSession.scheduled_date.asc().nulls_last(), InterviewSession.id)
        )
    )


def last_update_date(application: Application) -> date | None:
    """Most recent sign of movement: a status change or any edit."""
    candidates = [_as_date(application.updated_at), _as_date(application.created_at)]
    candidates += [_as_date(e.created_at) for e in (application.status_history or [])]
    known = [c for c in candidates if c is not None]
    return max(known) if known else parse_date(application.date_applied)


def serialize_application(application: Application, today: date | None = None) -> dict:
    today = _today(today)
    updated = last_update_date(application)
    # ``deadline`` is being added to Application in parallel work; read it
    # defensively so this module works whether or not it has landed yet.
    deadline = getattr(application, "deadline", None)
    return {
        "id": application.id,
        "company": application.company,
        "role": application.role,
        "status": application.status,
        "date_applied": application.date_applied,
        "deadline": deadline,
        "contact_person": application.contact_person,
        "location": application.location,
        "last_updated": updated.isoformat() if updated else None,
        "days_since_update": (today - updated).days if updated else None,
    }


def _cite(app: dict) -> str:
    return f"{app['company']} — {app['role']} ({app['status']}, applied {app['date_applied']})"


def _result(tool: str, summary: str, data: dict) -> dict:
    return {"tool": tool, "summary": summary, "data": data}


def _error(tool: str, message: str, error_type: str = "error", **extra: Any) -> dict:
    return {"tool": tool, "error": message, "error_type": error_type, **extra}


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------


def list_applications(
    db: Session,
    user_id: int,
    status: str | None = None,
    company: str | None = None,
    today: date | None = None,
) -> dict:
    apps = [serialize_application(a, today) for a in _applications(db, user_id)]
    if status:
        apps = [a for a in apps if a["status"].lower() == status.strip().lower()]
    if company:
        needle = company.strip().lower()
        apps = [a for a in apps if needle in a["company"].lower()]

    filters = []
    if status:
        filters.append(f"status '{status}'")
    if company:
        filters.append(f"company matching '{company}'")
    scope = f" with {' and '.join(filters)}" if filters else ""

    if not apps:
        summary = f"No tracked applications{scope}."
    else:
        lines = [f"{len(apps)} tracked application(s){scope}:"]
        lines += [f"- {_cite(a)}" for a in apps]
        summary = "\n".join(lines)
    return _result(
        "list_applications",
        summary,
        {
            "count": len(apps),
            "status_filter": status,
            "company_filter": company,
            "applications": apps,
        },
    )


def get_deadlines(
    db: Session, user_id: int, within_days: int = 14, today: date | None = None
) -> dict:
    """Application deadlines, contact follow-ups, and scheduled interviews
    due within the window. Overdue items are included (flagged) because they
    still need action."""
    today = _today(today)
    horizon = today + timedelta(days=within_days)
    items: list[dict] = []

    applications = _applications(db, user_id)
    by_id = {a.id: a for a in applications}
    for application in applications:
        deadline = parse_date(getattr(application, "deadline", None))
        if deadline and deadline <= horizon and application.status not in CLOSED_STATUSES:
            items.append(
                {
                    "type": "application_deadline",
                    "date": deadline.isoformat(),
                    "days_until": (deadline - today).days,
                    "overdue": deadline < today,
                    "application_id": application.id,
                    "company": application.company,
                    "role": application.role,
                    "status": application.status,
                    "label": f"Deadline for {application.company} — {application.role} ({application.status})",
                }
            )

    for contact in _contacts(db, user_id):
        follow_up = parse_date(contact.follow_up_date)
        if follow_up and follow_up <= horizon:
            where = f" at {contact.company}" if contact.company else ""
            items.append(
                {
                    "type": "contact_follow_up",
                    "date": follow_up.isoformat(),
                    "days_until": (follow_up - today).days,
                    "overdue": follow_up < today,
                    "contact_id": contact.id,
                    "contact_name": contact.name,
                    "company": contact.company,
                    "label": f"Follow up with {contact.name}{where} ({contact.relationship_type})",
                }
            )

    for interview in _interviews(db, user_id):
        scheduled = parse_date(interview.scheduled_date)
        if interview.status == "Scheduled" and scheduled and scheduled <= horizon:
            application = by_id.get(interview.application_id) if interview.application_id else None
            company = application.company if application else None
            items.append(
                {
                    "type": "interview",
                    "date": scheduled.isoformat(),
                    "days_until": (scheduled - today).days,
                    "overdue": scheduled < today,
                    "interview_id": interview.id,
                    "application_id": interview.application_id,
                    "company": company,
                    "label": f"{interview.title} ({interview.interview_type})"
                    + (f" — {company}" if company else ""),
                }
            )

    items.sort(key=lambda i: (i["date"], i["type"], i["label"]))
    if not items:
        summary = (
            f"Nothing due in the next {within_days} days: no application deadlines, "
            "contact follow-ups, or scheduled interviews in that window."
        )
    else:
        lines = [f"{len(items)} item(s) due within {within_days} days (overdue included):"]
        for item in items:
            when = (
                f"{-item['days_until']} day(s) overdue"
                if item["overdue"]
                else "today"
                if item["days_until"] == 0
                else f"in {item['days_until']} day(s)"
            )
            lines.append(f"- {item['date']} ({when}): {item['label']}")
        summary = "\n".join(lines)
    return _result(
        "get_deadlines",
        summary,
        {
            "within_days": within_days,
            "today": today.isoformat(),
            "count": len(items),
            "items": items,
        },
    )


def summarize_pipeline(db: Session, user_id: int, today: date | None = None) -> dict:
    today = _today(today)
    applications = _applications(db, user_id)
    serialized = [serialize_application(a, today) for a in applications]

    counts = {stage: 0 for stage in STAGES}
    for application in applications:
        counts[application.status] = counts.get(application.status, 0) + 1

    total = len(applications)
    active = [a for a in serialized if a["status"] not in CLOSED_STATUSES]
    stale = [
        a
        for a in active
        if a["days_since_update"] is not None and a["days_since_update"] >= STALE_DAYS
    ]
    stale.sort(key=lambda a: -(a["days_since_update"] or 0))

    def ever_reached(stages: set[str]) -> int:
        reached = 0
        for application in applications:
            seen = {e.status for e in (application.status_history or [])} | {application.status}
            if seen & stages:
                reached += 1
        return reached

    progressed = ever_reached(set(STAGES[1:]) - {"Rejected"})
    interviewed = ever_reached({"Technical Interview", "Final Round", "Offer"})
    offers = counts.get("Offer", 0)

    def pct(part: int) -> float | None:
        return round(100 * part / total, 1) if total else None

    conversion = {
        "progressed_beyond_applied": progressed,
        "progressed_beyond_applied_pct": pct(progressed),
        "reached_technical_or_later": interviewed,
        "reached_technical_or_later_pct": pct(interviewed),
        "offers": offers,
        "offer_pct": pct(offers),
    }

    if not total:
        summary = "No applications tracked yet, so there is no pipeline to summarize."
    else:
        stage_bits = ", ".join(f"{stage}: {counts[stage]}" for stage in STAGES if counts[stage])
        extra = {s: c for s, c in counts.items() if s not in STAGES and c}
        if extra:
            stage_bits += ", " + ", ".join(f"{s}: {c}" for s, c in extra.items())
        lines = [
            f"Pipeline: {total} application(s), {len(active)} active. By stage — {stage_bits}.",
            f"Conversion: {progressed}/{total} ({pct(progressed)}%) moved beyond Applied, "
            f"{interviewed}/{total} ({pct(interviewed)}%) reached Technical Interview or later, "
            f"{offers} offer(s).",
        ]
        if stale:
            lines.append(f"Stale (active, no update in {STALE_DAYS}+ days):")
            lines += [
                f"- {_cite(a)} — last updated {a['last_updated']} ({a['days_since_update']} days ago)"
                for a in stale
            ]
        else:
            lines.append(f"No stale active applications (all updated within {STALE_DAYS} days).")
        summary = "\n".join(lines)

    return _result(
        "summarize_pipeline",
        summary,
        {
            "total": total,
            "active": len(active),
            "counts_by_stage": counts,
            "conversion": conversion,
            "stale_days_threshold": STALE_DAYS,
            "stale_applications": stale,
        },
    )


def _find_application(
    db: Session, user_id: int, application_id: int | None, company: str | None
) -> tuple[Application | None, dict | None]:
    """Resolve one application strictly within the user's own records.
    Returns (application, None) or (None, error_dict)."""
    applications = _applications(db, user_id)
    if application_id is not None:
        for application in applications:
            if application.id == application_id:
                return application, None
        return None, _error(
            "draft_followup",
            f"No tracked application with id {application_id}.",
            "not_found",
            tracked_companies=sorted({a.company for a in applications}),
        )
    if company:
        needle = company.strip().lower()
        exact = [a for a in applications if a.company.lower() == needle]
        matches = exact or [a for a in applications if needle in a.company.lower()]
        if len(matches) == 1:
            return matches[0], None
        if len(matches) > 1:
            return None, _error(
                "draft_followup",
                f"Multiple tracked applications match '{company}' — specify which one by application_id.",
                "ambiguous",
                candidates=[serialize_application(a) for a in matches],
            )
        return None, _error(
            "draft_followup",
            f"'{company}' is not tracked in your applications, so I can't draft a follow-up for it.",
            "not_found",
            tracked_companies=sorted({a.company for a in applications}),
        )
    return None, _error(
        "draft_followup",
        "Provide either application_id or company.",
        "validation",
        tracked_companies=sorted({a.company for a in applications}),
    )


def draft_followup(
    db: Session,
    user_id: int,
    application_id: int | None = None,
    company: str | None = None,
    today: date | None = None,
) -> dict:
    application, error = _find_application(db, user_id, application_id, company)
    if error is not None:
        return error
    assert application is not None

    # Prefer a real tracked contact at that company; fall back to the
    # application's contact_person, then a neutral greeting. Never invent a name.
    contacts = [
        c
        for c in _contacts(db, user_id)
        if c.company and c.company.lower() == application.company.lower()
    ]
    preferred = {"Recruiter", "Hiring Manager"}
    contacts.sort(key=lambda c: (c.relationship_type not in preferred, c.id))
    contact = contacts[0] if contacts else None
    contact_name = contact.name if contact else application.contact_person
    greeting_name = contact_name.split()[0] if contact_name else None

    user = db.get(User, user_id)
    sign_off_name = (user.full_name or "").strip() if user else ""
    updated = last_update_date(application)

    subject = f"Following up: {application.role} application at {application.company}"
    body_lines = [
        f"Hi {greeting_name}," if greeting_name else "Hello,",
        "",
        f"I hope you're well. I'm following up on my application for the "
        f"{application.role} role at {application.company}, which I submitted on "
        f"{application.date_applied}. My application is currently at the "
        f"{application.status} stage"
        + (f" (last updated {updated.isoformat()})" if updated else "")
        + ".",
        "",
        "I remain very interested in the opportunity and would welcome any update "
        "on next steps or timing. Please let me know if there's anything else I "
        "can provide.",
        "",
        "Thank you for your time and consideration.",
        "",
        "Best regards,",
    ]
    if sign_off_name:
        body_lines.append(sign_off_name)
    body = "\n".join(body_lines)

    app_data = serialize_application(application, today)
    summary = (
        f"Draft follow-up for {_cite(app_data)}"
        + (
            f", addressed to {contact_name}"
            if contact_name
            else " (no tracked contact, neutral greeting)"
        )
        + f":\n\nSubject: {subject}\n\n{body}"
    )
    return _result(
        "draft_followup",
        summary,
        {
            "application": app_data,
            "contact": (
                {
                    "id": contact.id,
                    "name": contact.name,
                    "company": contact.company,
                    "role": contact.role,
                    "relationship_type": contact.relationship_type,
                    "follow_up_date": contact.follow_up_date,
                }
                if contact
                else None
            ),
            "subject": subject,
            "body": body,
        },
    )


def suggest_next_actions(
    db: Session, user_id: int, limit: int = 10, today: date | None = None
) -> dict:
    today = _today(today)
    actions: list[dict] = []

    deadlines = get_deadlines(db, user_id, within_days=7, today=today)["data"]["items"]
    for item in deadlines:
        if item["type"] == "contact_follow_up" and item["overdue"]:
            rank, kind = 1, "overdue_follow_up"
            title = f"Send the overdue follow-up: {item['label']}"
        elif item["overdue"]:
            rank, kind = 2, "overdue_item"
            title = f"Address the overdue item: {item['label']}"
        else:
            rank, kind = 3, "upcoming"
            title = f"Prepare for: {item['label']}"
        actions.append(
            {
                "rank": rank,
                "type": kind,
                "title": title,
                "detail": f"{item['label']} — due {item['date']}"
                + (
                    f" ({-item['days_until']} day(s) overdue)"
                    if item["overdue"]
                    else f" (in {item['days_until']} day(s))"
                ),
                "date": item["date"],
                "application_id": item.get("application_id"),
                "contact_id": item.get("contact_id"),
                "company": item.get("company"),
            }
        )

    pipeline = summarize_pipeline(db, user_id, today=today)["data"]
    for app in pipeline["stale_applications"]:
        actions.append(
            {
                "rank": 4,
                "type": "stale_application",
                "title": f"Check in on the stale application: {app['company']} — {app['role']}",
                "detail": f"{_cite(app)} — no update since {app['last_updated']} "
                f"({app['days_since_update']} days ago). Consider a polite follow-up.",
                "date": app["last_updated"],
                "application_id": app["id"],
                "contact_id": None,
                "company": app["company"],
            }
        )

    if pipeline["total"] == 0:
        actions.append(
            {
                "rank": 5,
                "type": "get_started",
                "title": "Add your first application",
                "detail": "No applications are tracked yet, so there is nothing to follow up on.",
                "date": None,
                "application_id": None,
                "contact_id": None,
                "company": None,
            }
        )

    actions.sort(key=lambda a: (a["rank"], a["date"] or "9999-12-31", a["title"]))
    actions = actions[:limit]
    for i, action in enumerate(actions, start=1):
        action["priority"] = i

    if not actions:
        summary = (
            "Nothing pressing in your tracked data: no overdue follow-ups, nothing due "
            f"in the next 7 days, and no active application stale for {STALE_DAYS}+ days."
        )
    else:
        lines = ["Suggested next actions, in priority order:"]
        lines += [f"{a['priority']}. {a['title']} — {a['detail']}" for a in actions]
        summary = "\n".join(lines)
    return _result("suggest_next_actions", summary, {"count": len(actions), "actions": actions})


def get_roadmap_progress(db: Session, user_id: int, roadmap_id: str | None = None) -> dict:
    """Completed roadmap steps for the user, grouped by roadmap.

    Roadmap content (step titles and totals) lives in the frontend, so
    this reports completed step ids and counts only — never a percentage
    or a total it cannot know. Pass ``roadmap_id`` to scope to one roadmap.
    """
    query = select(RoadmapProgress).where(RoadmapProgress.user_id == user_id)
    if roadmap_id:
        query = query.where(RoadmapProgress.roadmap_id == roadmap_id.strip())
    rows = list(
        db.scalars(
            query.order_by(
                RoadmapProgress.roadmap_id,
                RoadmapProgress.completed_at,
                RoadmapProgress.id,
            )
        )
    )

    roadmaps: list[dict] = []
    by_id: dict[str, dict] = {}
    for row in rows:
        entry = by_id.get(row.roadmap_id)
        if entry is None:
            entry = {"roadmap_id": row.roadmap_id, "completed_count": 0, "completed_steps": []}
            by_id[row.roadmap_id] = entry
            roadmaps.append(entry)
        entry["completed_count"] += 1
        entry["completed_steps"].append(
            {
                "step_id": row.step_id,
                "completed_at": row.completed_at.isoformat() if row.completed_at else None,
            }
        )
    counts = {entry["roadmap_id"]: entry["completed_count"] for entry in roadmaps}

    if not rows:
        scope = f" on the '{roadmap_id}' roadmap" if roadmap_id else ""
        summary = (
            f"No roadmap steps marked complete yet{scope}. "
            "Open a roadmap in the ecosystem hub and check off steps as you finish them."
        )
    else:
        lines = [f"Roadmap progress: {len(rows)} step(s) completed."]
        for entry in roadmaps:
            steps = ", ".join(step["step_id"] for step in entry["completed_steps"])
            lines.append(
                f"- {entry['roadmap_id']}: {entry['completed_count']} step(s) done ({steps})."
            )
        summary = "\n".join(lines)
    return _result(
        "get_roadmap_progress",
        summary,
        {
            "roadmap_id": roadmap_id,
            "total_completed": len(rows),
            "counts_by_roadmap": counts,
            "roadmaps": roadmaps,
        },
    )


def get_visa_news(
    db: Session,
    user_id: int,
    category: str | None = None,
    limit: int = 5,
) -> dict:
    """Latest visa/policy news from the intelligence feed.

    Unlike the other tools this reads shared public records (Federal
    Register documents), not the user's own rows — ``user_id`` is accepted
    for the uniform tool signature. Summaries are extractive (the source
    abstract's first sentences); the tool reports what the document says
    and links to it, and never states a legal conclusion or advice.
    """
    if category is not None:
        category = category.strip().lower()
        if category not in NEWS_CATEGORIES:
            return _error(
                "get_visa_news",
                f"Unknown category '{category}'. Valid: {', '.join(NEWS_CATEGORIES)}.",
                "validation",
            )
    query = select(NewsItem).order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
    if category:
        query = query.where(NewsItem.category == category)
    rows = list(db.scalars(query.limit(limit)))
    items = [
        {
            "id": row.id,
            "title": row.title,
            "url": row.url,
            "category": row.category,
            "published_at": row.published_at.date().isoformat() if row.published_at else None,
            "effective_date": row.effective_date.isoformat() if row.effective_date else None,
            "summary": row.summary,
            "who_affected": list(row.who_affected or []),
            "source": row.source,
        }
        for row in rows
    ]
    scope = f" in category '{category}'" if category else ""
    if not items:
        summary = (
            f"No visa/policy news items{scope} in the intelligence feed yet. "
            "The feed refreshes from the Federal Register; check back after "
            "the next refresh."
        )
    else:
        lines = [f"Latest visa/policy news{scope} ({len(items)} item(s), newest first):"]
        for item in items:
            lines.append(
                f"- {item['published_at']} [{item['category']}] {item['title']} "
                f"— affects: {', '.join(item['who_affected'])}. {item['url']}"
            )
        lines.append(
            "Summaries come from each document's own abstract; this is not "
            "legal advice — read the linked source and check with your "
            "school's international office before acting."
        )
        summary = "\n".join(lines)
    return _result(
        "get_visa_news",
        summary,
        {"category": category, "count": len(items), "items": items},
    )


# --------------------------------------------------------------------------
# Registry + dispatcher
# --------------------------------------------------------------------------

# Anthropic tool-calling schemas (also served by GET /assistant/tools).
TOOL_SCHEMAS: list[dict] = [
    {
        "name": "list_applications",
        "description": (
            "List the user's tracked job applications, optionally filtered by exact "
            "stage/status (Applied, Online Assessment, Recruiter Screen, Technical "
            "Interview, Final Round, Offer, Rejected) or by company name substring."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "status": {
                    "type": "string",
                    "description": "Exact application stage to filter by.",
                },
                "company": {
                    "type": "string",
                    "description": "Company name (substring, case-insensitive).",
                },
            },
        },
    },
    {
        "name": "get_deadlines",
        "description": (
            "Application deadlines, contact follow-up dates, and scheduled interviews "
            "due within the given number of days (overdue items included and flagged)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "within_days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 365,
                    "description": "Look-ahead window in days (default 14).",
                }
            },
        },
    },
    {
        "name": "summarize_pipeline",
        "description": (
            "Counts by stage, conversion rates, and stale active applications "
            "(no update in 14+ days) across the user's tracked applications."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "draft_followup",
        "description": (
            "Draft a polite follow-up message for one tracked application, using its "
            "real company, role, status, dates, and tracked contact. Identify it by "
            "application_id or company name."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "application_id": {
                    "type": "integer",
                    "description": "Id of the tracked application.",
                },
                "company": {
                    "type": "string",
                    "description": "Company name of the tracked application.",
                },
            },
        },
    },
    {
        "name": "suggest_next_actions",
        "description": (
            "Ranked next actions from the user's data: overdue follow-ups first, then "
            "items due within 7 days, then stale active applications."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Maximum number of actions to return (default 10).",
                }
            },
        },
    },
    {
        "name": "get_roadmap_progress",
        "description": (
            "The user's completed career-roadmap steps, grouped by roadmap with "
            "counts and step ids. Optionally scope to one roadmap_id (swe, "
            "data-science, ml-ai, security, product, f1-visa). Step totals live "
            "in the frontend content, so no percentages are reported."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "roadmap_id": {
                    "type": "string",
                    "description": "Optional roadmap slug to scope the progress to.",
                }
            },
        },
    },
    {
        "name": "get_visa_news",
        "description": (
            "Latest visa/policy news from the intelligence feed (Federal Register "
            "documents from USCIS/DHS), optionally filtered by category: cpt, opt, "
            "stem-opt, h1b, f1-status, visa-bulletin, or policy. Summaries are the "
            "source documents' own abstract text with links; not legal advice."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Optional news category slug to filter by.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "Maximum items to return (default 5).",
                },
            },
        },
    },
]

_TOOL_FUNCTIONS: dict[str, Callable[..., dict]] = {
    "list_applications": list_applications,
    "get_deadlines": get_deadlines,
    "summarize_pipeline": summarize_pipeline,
    "draft_followup": draft_followup,
    "suggest_next_actions": suggest_next_actions,
    "get_roadmap_progress": get_roadmap_progress,
    "get_visa_news": get_visa_news,
}

# Argument validation spec: name -> (kind, min, max). Kinds: "str", "int".
_ARG_SPECS: dict[str, dict[str, tuple[str, int | None, int | None]]] = {
    "list_applications": {"status": ("str", None, None), "company": ("str", None, None)},
    "get_deadlines": {"within_days": ("int", 1, 365)},
    "summarize_pipeline": {},
    "draft_followup": {"application_id": ("int", 1, None), "company": ("str", None, None)},
    "suggest_next_actions": {"limit": ("int", 1, 50)},
    "get_roadmap_progress": {"roadmap_id": ("str", None, None)},
    "get_visa_news": {"category": ("str", None, None), "limit": ("int", 1, 20)},
}


def list_tools() -> list[dict]:
    """Public registry for GET /assistant/tools and LLM tool calling."""
    return [dict(schema) for schema in TOOL_SCHEMAS]


def execute_tool(db: Session, user_id: int, name: str, args: Any = None) -> dict:
    """Validate and run one tool. Never raises: unknown tools, bad argument
    names/types/ranges, and unexpected failures all come back as error dicts."""
    if name not in _TOOL_FUNCTIONS:
        return _error(
            name if isinstance(name, str) else "unknown",
            f"Unknown tool '{name}'. Available tools: {', '.join(sorted(_TOOL_FUNCTIONS))}.",
            "unknown_tool",
        )
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return _error(name, "Tool arguments must be a JSON object.", "validation")

    spec = _ARG_SPECS[name]
    unknown = sorted(set(args) - set(spec))
    if unknown:
        return _error(
            name,
            f"Unknown argument(s) for {name}: {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(spec)) or '(none)'}.",
            "validation",
        )

    cleaned: dict[str, Any] = {}
    for key, value in args.items():
        if value is None:
            continue
        kind, low, high = spec[key]
        if kind == "str":
            if not isinstance(value, str) or not value.strip():
                return _error(name, f"Argument '{key}' must be a non-empty string.", "validation")
            cleaned[key] = value.strip()
        else:  # int (bool is an int subclass — reject it explicitly)
            if isinstance(value, bool) or not isinstance(value, int):
                return _error(name, f"Argument '{key}' must be an integer.", "validation")
            if low is not None and value < low:
                return _error(name, f"Argument '{key}' must be at least {low}.", "validation")
            if high is not None and value > high:
                return _error(name, f"Argument '{key}' must be at most {high}.", "validation")
            cleaned[key] = value

    try:
        return _TOOL_FUNCTIONS[name](db, user_id, **cleaned)
    except Exception:  # a tool failure must never crash the chat turn
        db.rollback()
        return _error(name, f"Tool '{name}' failed to run on your data.", "tool_failure")
