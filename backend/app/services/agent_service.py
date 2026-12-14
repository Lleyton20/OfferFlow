"""Deterministic assistant: answers chat questions from the user's tracked
data via ``agent_tools``, with no LLM and no API key required.

This is the default mode (demo accounts, or no ANTHROPIC_API_KEY configured),
so the assistant always works. Guardrail: it only ever reports records that
exist — asked about a company/application that isn't tracked, it says so
plainly and lists what is tracked instead of inventing a status or date.
"""

import re

from sqlalchemy.orm import Session

from app.services import agent_tools

MODE = "deterministic"

_STAGE_ALIASES = [
    ("Online Assessment", ["online assessment", "assessment", " oa ", "coding challenge"]),
    ("Recruiter Screen", ["recruiter screen", "phone screen", "recruiter call"]),
    ("Technical Interview", ["technical interview", "technical round", "technical"]),
    ("Final Round", ["final round", "final interview", "onsite", "on-site", "final"]),
    ("Offer", ["offer"]),
    ("Rejected", ["rejected", "rejection"]),
    ("Applied", ["applied stage", "just applied"]),
]

# Words that can follow "status of ..." etc. without naming a company.
_NON_COMPANY = {
    "my", "the", "a", "an", "it", "this", "that", "me", "resume", "pipeline",
    "search", "application", "applications", "interview", "interviews",
    "contact", "contacts", "job", "jobs", "offer", "offers",
}


def _tracked_companies(db: Session, user_id: int) -> list[str]:
    result = agent_tools.list_applications(db, user_id)
    return sorted({a["company"] for a in result["data"]["applications"]})


def _mentioned_company(text: str, companies: list[str]) -> str | None:
    """Longest tracked company name appearing in the message, if any."""
    lowered = text.lower()
    matches = [c for c in companies if c.lower() in lowered]
    return max(matches, key=len) if matches else None


def _candidate_company(text: str) -> str | None:
    """Extract a company the user seems to be asking about, e.g.
    "status of my Google application" -> "Google". Conservative: only
    well-known phrasings, and never generic words like "my resume"."""
    patterns = [
        r"(?:status|update|news|progress)\s+(?:of|on|for|with|at)\s+(?:my\s+|the\s+)?(.+?)(?:\s+application|\s+role|\?|$)",
        r"(?:applied|apply|applying)\s+to\s+(.+?)(?:\?|$)",
        r"(?:heard|hear)\s+(?:back\s+)?from\s+(.+?)(?:\?|$)",
        r"(?:application|role|job)\s+(?:at|with|for)\s+(.+?)(?:\?|$)",
        r"(?:follow[\s-]?up|draft|write|email|message)\b.*?\b(?:for|at|with|to)\s+(.+?)(?:\?|$)",
        r"what about\s+(.+?)(?:\?|$)",
    ]
    lowered = text.strip().lower().rstrip(".!")
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if not match:
            continue
        candidate = match.group(1).strip(" .?!,'\"")
        candidate = re.sub(r"^(my|the|a|an)\s+", "", candidate)
        candidate = re.sub(r"\s+(application|role|job|internship)$", "", candidate).strip()
        words = candidate.split()
        if not words or words[0] in _NON_COMPANY or len(words) > 4:
            continue
        if any(w in {"should", "do", "next", "week", "today", "pipeline", "resume"} for w in words):
            continue
        # Recover the user's capitalization from the original message.
        original = re.search(re.escape(candidate), text, re.IGNORECASE)
        return original.group(0) if original else candidate.title()
    return None


def _not_tracked(db: Session, user_id: int, candidate: str) -> str:
    companies = _tracked_companies(db, user_id)
    if companies:
        return (
            f"'{candidate}' isn't tracked in your applications, so I don't have a "
            f"status or dates for it — I only report what's in your data. "
            f"Companies you are tracking: {', '.join(companies)}."
        )
    return (
        f"'{candidate}' isn't tracked — you don't have any applications logged yet, "
        "so I don't have a status or dates for it."
    )


def _menu(db: Session, user_id: int) -> str:
    companies = _tracked_companies(db, user_id)
    tracked = (
        f"You're tracking {len(companies)} compan{'y' if len(companies) == 1 else 'ies'}: "
        f"{', '.join(companies)}."
        if companies
        else "You don't have any applications tracked yet."
    )
    return (
        "I answer from your tracked OfferFlow data. You can ask me to:\n"
        "- Summarize your pipeline (\"How does my pipeline look?\")\n"
        "- Show what's due (\"What deadlines do I have in the next 14 days?\")\n"
        "- Suggest next actions (\"What should I do next?\")\n"
        "- List applications by stage (\"Show my Technical Interview applications\")\n"
        "- Check a company (\"What's the status of my Datadog application?\")\n"
        "- Draft a follow-up (\"Draft a follow-up for Datadog\")\n"
        "- Check roadmap progress (\"How is my roadmap progress?\")\n"
        f"{tracked}"
    )


def _company_detail(db: Session, user_id: int, company: str) -> str:
    result = agent_tools.list_applications(db, user_id, company=company)
    apps = result["data"]["applications"]
    lines = [f"Here's what you have tracked for {company}:"]
    for app in apps:
        line = (
            f"- {app['company']} — {app['role']}: {app['status']}, "
            f"applied {app['date_applied']}"
        )
        if app.get("deadline"):
            line += f", deadline {app['deadline']}"
        if app.get("last_updated"):
            line += f", last updated {app['last_updated']}"
        if app.get("contact_person"):
            line += f", contact {app['contact_person']}"
        lines.append(line + ".")
    deadlines = agent_tools.get_deadlines(db, user_id, within_days=30)["data"]["items"]
    related = [i for i in deadlines if (i.get("company") or "").lower() == company.lower()]
    for item in related:
        lines.append(f"- {item['date']}: {item['label']}.")
    return "\n".join(lines)



# Roadmap ids mirror frontend/src/data/ecosystem.ts; aliases let a question
# like "my security roadmap" scope the progress tool to one roadmap.
_ROADMAP_ALIASES = [
    ("f1-visa", ["f1-visa", "f-1", "f1", "visa"]),
    ("data-science", ["data-science", "data science", "data analyst"]),
    ("ml-ai", ["ml-ai", "machine learning", "ml/ai", "ai/ml", " ml ", " ai "]),
    ("security", ["security", "cybersecurity", "cyber security"]),
    ("product", ["product management", "product manager", "product"]),
    ("swe", ["software engineering", "swe"]),
]


def _mentioned_roadmap(lowered: str) -> str | None:
    for roadmap_id, aliases in _ROADMAP_ALIASES:
        if any(alias in lowered for alias in aliases):
            return roadmap_id
    return None

def _within_days(text: str) -> int:
    match = re.search(r"(?:next|within|in)\s+(\d{1,3})\s*days?", text)
    if match:
        return max(1, min(365, int(match.group(1))))
    if "tomorrow" in text:
        return 1
    if "this week" in text or "next week" in text or "7 days" in text:
        return 7
    if "this month" in text or "next month" in text or "30 days" in text:
        return 30
    return 14


def get_reply(db: Session, user_id: int, message: str) -> dict:
    """Route one user message to a tool and return
    ``{content, mode, intent, tool}``. ``mode`` is always 'deterministic'."""
    text = (message or "").strip()
    lowered = f" {text.lower()} "
    companies = _tracked_companies(db, user_id)
    mentioned = _mentioned_company(text, companies)

    def reply(content: str, intent: str, tool: str | None = None) -> dict:
        return {"content": content, "mode": MODE, "intent": intent, "tool": tool}

    # 1. Draft a follow-up (needs a drafting verb; a bare "what should I
    #    follow up on" is a next-actions question, handled below).
    wants_draft = bool(
        re.search(r"\b(draft|write|compose|template)\b", lowered)
        or re.search(r"\bfollow[\s-]?up\s+(email|message|note)\b", lowered)
        or re.search(r"\b(email|message)\b.*\bfollow", lowered)
    )
    if wants_draft:
        company = mentioned or _candidate_company(text)
        if company and not mentioned:
            return reply(_not_tracked(db, user_id, company), "not_tracked")
        if not company:
            tracked = ", ".join(companies) if companies else "none yet"
            return reply(
                "Which application should I draft a follow-up for? "
                f"Tracked companies: {tracked}. Try \"Draft a follow-up for <company>\".",
                "draft_followup",
            )
        result = agent_tools.execute_tool(db, user_id, "draft_followup", {"company": company})
        if "error" in result:
            return reply(result["error"], "draft_followup", "draft_followup")
        return reply(result["summary"], "draft_followup", "draft_followup")


    # 1b. Roadmap progress. "roadmap" always routes here; bare "progress"
    # does too, unless the question is clearly about an application/company
    # ("progress of my Google application" is a company lookup, below).
    wants_roadmap = bool(re.search(r"\broadmaps?\b", lowered)) or (
        bool(re.search(r"\bprogress\b", lowered))
        and not mentioned
        and not re.search(
            r"\b(application|applications|company|pipeline|search|interview|offer)\b",
            lowered,
        )
    )
    if wants_roadmap:
        roadmap_id = _mentioned_roadmap(lowered)
        args = {"roadmap_id": roadmap_id} if roadmap_id else {}
        result = agent_tools.execute_tool(db, user_id, "get_roadmap_progress", args)
        return reply(result["summary"], "roadmap_progress", "get_roadmap_progress")

    # 2. Deadlines / what's due.
    if re.search(
        r"\b(deadline|deadlines|due|upcoming|calendar|scheduled|this week|next week)\b",
        lowered,
    ) and not re.search(r"\bshould i (do|follow)\b", lowered):
        result = agent_tools.execute_tool(
            db, user_id, "get_deadlines", {"within_days": _within_days(lowered)}
        )
        return reply(result["summary"], "deadlines", "get_deadlines")

    # 3. Next actions.
    if re.search(
        r"(what should i|next action|next step|priorit|focus on|follow up on|"
        r"to-?do|what'?s next|do next)",
        lowered,
    ):
        result = agent_tools.execute_tool(db, user_id, "suggest_next_actions", {})
        return reply(result["summary"], "next_actions", "suggest_next_actions")

    # 4. A specific tracked company.
    if mentioned:
        return reply(_company_detail(db, user_id, mentioned), "company_lookup")

    # 5. Asked about a company that isn't tracked — say so, never invent.
    candidate = _candidate_company(text)
    if candidate:
        return reply(_not_tracked(db, user_id, candidate), "not_tracked")

    # 6. List by stage.
    for stage, aliases in _STAGE_ALIASES:
        if any(alias in lowered for alias in aliases):
            result = agent_tools.execute_tool(
                db, user_id, "list_applications", {"status": stage}
            )
            return reply(result["summary"], "list_by_stage", "list_applications")

    # 7. Pipeline summary.
    if re.search(
        r"\b(pipeline|summary|overview|how many|conversion|stale|progress|"
        r"how'?s my|how is my|search going|status of my search)\b",
        lowered,
    ):
        result = agent_tools.execute_tool(db, user_id, "summarize_pipeline", {})
        return reply(result["summary"], "pipeline", "summarize_pipeline")

    # 8. List everything.
    if re.search(r"\b(list|show|all)\b.*\b(applications|companies|roles)\b", lowered) or re.search(
        r"\bmy applications\b", lowered
    ):
        result = agent_tools.execute_tool(db, user_id, "list_applications", {})
        return reply(result["summary"], "list_applications", "list_applications")

    # 9. Greetings / help / anything else: a menu grounded in real data.
    return reply(_menu(db, user_id), "menu")
