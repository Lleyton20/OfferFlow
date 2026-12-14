"""Visa/policy intelligence ingest + curated opportunities (Phases 4 and 6).

News source: the Federal Register API (https://www.federalregister.gov/api/v1).
Documents are pulled per search term, restricted to the USCIS and DHS agency
slugs, newest first. USCIS/DHS publish no RSS feed and the State Department
visa bulletin page blocks automated reads, so the Federal Register — where
the actual rules and notices are published — is the one authoritative,
machine-readable source; category ``visa-bulletin`` still exists for
documents that discuss the bulletin / priority dates.

Summaries are deterministic and extractive: the first two sentences of the
document's own abstract, verbatim. This module never paraphrases a rule into
a legal conclusion; ``who_affected`` is a keyword-derived label of the
groups the text mentions, and the API always links back to the source.

Refresh is injectable for tests: ``fetcher(term) -> payload dict``. The
default fetcher uses httpx (environment proxies honored, matching the job
sources). Each term is retried with exponential backoff; one failing term
never aborts the others. Rows dedupe on ``external_id`` (the Federal
Register document number) across terms and across refreshes.
"""

import json
import logging
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.intelligence import NEWS_CATEGORIES, NewsItem, Opportunity

logger = logging.getLogger(__name__)

FEDERAL_REGISTER_API = "https://www.federalregister.gov/api/v1/documents.json"
SOURCE_SLUG = "federal_register"
# Verified agency slugs for conditions[agencies][] (2026-12-14).
AGENCY_SLUGS = (
    "u-s-citizenship-and-immigration-services",
    "homeland-security-department",
)
SEARCH_TERMS = ("H-1B", "F-1", "OPT", "CPT", "STEM", "visa")
_FIELDS = (
    "title",
    "document_number",
    "publication_date",
    "abstract",
    "html_url",
    "agencies",
    "effective_on",
    "type",
)
USER_AGENT = "OfferFlow/1.0 (visa policy intelligence; +https://github.com/Lleyton20/OfferFlow)"

Fetcher = Callable[[str], dict]


@dataclass
class NewsRefreshStats:
    fetched: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    errors: dict[str, str] = field(default_factory=dict)


def build_fr_params(
    term: str, per_page: int = 20
) -> list[tuple[str, str | int | float | bool | None]]:
    """Query params for one term search. A list of pairs because
    ``conditions[agencies][]`` and ``fields[]`` repeat."""
    params: list[tuple[str, str | int | float | bool | None]] = [
        ("conditions[term]", term),
        ("per_page", str(per_page)),
        ("order", "newest"),
    ]
    params += [("conditions[agencies][]", slug) for slug in AGENCY_SLUGS]
    params += [("fields[]", name) for name in _FIELDS]
    return params


def _fetch_via_urllib(term: str, per_page: int, timeout: float) -> dict:
    query = urllib.parse.urlencode(build_fr_params(term, per_page=per_page))
    request = urllib.request.Request(
        f"{FEDERAL_REGISTER_API}?{query}", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https API
        return json.loads(response.read())


def default_fetcher(per_page: int = 20, timeout: float = 30.0) -> Fetcher:
    def fetch(term: str) -> dict:
        try:
            response = httpx.get(
                FEDERAL_REGISTER_API,
                params=build_fr_params(term, per_page=per_page),
                timeout=timeout,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
        except httpx.InvalidURL:
            # Some environments export a proxy URL httpx cannot parse
            # (unencoded credentials); urllib handles the same proxy fine.
            return _fetch_via_urllib(term, per_page, timeout)
        response.raise_for_status()
        return response.json()

    return fetch


# --- Classification ----------------------------------------------------------

# Precedence matters: a STEM OPT rule mentions OPT, a CPT rule mentions F-1,
# an H-1B rule mentions visas. Most specific category wins.
_CATEGORY_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("visa-bulletin", re.compile(r"visa bulletin|priority date|final action date", re.I)),
    ("stem-opt", re.compile(r"stem[ -]?opt|stem extension", re.I)),
    ("cpt", re.compile(r"curricular practical training|\bCPT\b")),
    ("opt", re.compile(r"optional practical training|\bOPT\b")),
    ("h1b", re.compile(r"h-?1b|specialty occupation", re.I)),
    (
        "f1-status",
        re.compile(
            r"\bf-?1\b|nonimmigrant student|student visa|sevp|"
            r"student and exchange visitor",
            re.I,
        ),
    ),
)

_WHO_PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"stem[ -]?opt|stem extension", re.I), "F-1 students on STEM OPT"),
    (re.compile(r"curricular practical training|\bCPT\b"), "F-1 students using CPT"),
    (re.compile(r"optional practical training|\bOPT\b"), "F-1 students on OPT"),
    (re.compile(r"h-?1b|specialty occupation", re.I), "H-1B workers and their employers"),
    (
        re.compile(r"\bf-?1\b|nonimmigrant student|student visa|sevp", re.I),
        "F-1 students",
    ),
    (
        re.compile(r"visa bulletin|priority date|final action date", re.I),
        "Employment-based green card applicants",
    ),
    (
        re.compile(r"employment authorization document|\bEAD\b", re.I),
        "Employment authorization (EAD) applicants",
    ),
    (re.compile(r"asylum|refugee", re.I), "Asylum seekers and refugees"),
    (
        re.compile(r"green card|permanent resident|adjustment of status", re.I),
        "Green card applicants and permanent residents",
    ),
)


# A term search matches full document text, so e.g. "visa" also returns
# DHS notices that merely mention visas in passing (environmental reviews,
# importer rules). A document only enters the feed when its title or
# abstract is actually about immigration status/work authorization.
_RELEVANCE = re.compile(
    r"h-?1b|\bf-?1\b|optional practical training|curricular practical training|"
    r"\bOPT\b|\bCPT\b|stem[ -]?opt|visa|immigr|nonimmigrant|"
    r"employment authorization|asylum|refugee|temporary protected status|"
    r"parole|green card|permanent resident|adjustment of status|"
    r"naturalization|citizenship|deport|removal proceedings|sevp|"
    r"student and exchange visitor|specialty occupation|priority date",
    re.I,
)


def is_relevant(title: str, abstract: str | None) -> bool:
    return bool(_RELEVANCE.search(f"{title}\n{abstract or ''}"))


def classify_news(title: str, abstract: str | None) -> tuple[str, list[str]]:
    """Keyword category + who-affected labels from title + abstract only."""
    text = f"{title}\n{abstract or ''}"
    category = "policy"
    for name, pattern in _CATEGORY_PATTERNS:
        if pattern.search(text):
            category = name
            break
    who: list[str] = []
    for pattern, label in _WHO_PATTERNS:
        if pattern.search(text) and label not in who:
            who.append(label)
    if not who:
        who = ["See the source document for who is affected"]
    return category, who


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(])")


def extractive_summary(abstract: str | None, sentences: int = 2) -> str:
    """First ``sentences`` sentences of the abstract, verbatim. Empty when
    the source published no abstract — never invent a summary."""
    if not abstract or not abstract.strip():
        return ""
    text = " ".join(abstract.split())
    parts = _SENTENCE_END.split(text)
    return " ".join(parts[:sentences]).strip()


# --- Ingest ------------------------------------------------------------------


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def parse_fr_document(doc: dict) -> dict | None:
    """One Federal Register result -> NewsItem fields, or None if unusable."""
    external_id = (doc.get("document_number") or "").strip()
    title = " ".join((doc.get("title") or "").split())
    url = (doc.get("html_url") or "").strip()
    published = _parse_date(doc.get("publication_date"))
    if not external_id or not title or not url or published is None:
        return None
    abstract = doc.get("abstract")
    abstract = (
        " ".join(abstract.split()) if isinstance(abstract, str) and abstract.strip() else None
    )
    if not is_relevant(title, abstract):
        return None
    category, who_affected = classify_news(title, abstract)
    return {
        "source": SOURCE_SLUG,
        "external_id": external_id,
        "title": title,
        "url": url,
        "published_at": datetime(
            published.year, published.month, published.day, tzinfo=timezone.utc
        ),
        "category": category,
        "summary": extractive_summary(abstract),
        "who_affected": who_affected,
        "effective_date": _parse_date(doc.get("effective_on")),
        "raw_abstract": abstract,
    }


def _fetch_with_backoff(
    fetcher: Fetcher,
    term: str,
    max_retries: int,
    sleep: Callable[[float], None],
) -> dict:
    """Retry one term with exponential backoff (0.5s, 1s, 2s, ...)."""
    delay = 0.5
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return fetcher(term)
        except Exception as exc:  # noqa: BLE001 - retried, then reported per term
            last_exc = exc
            if attempt < max_retries:
                sleep(delay)
                delay *= 2
    assert last_exc is not None
    raise last_exc


def refresh_news(
    db: Session,
    fetcher: Fetcher | None = None,
    terms: tuple[str, ...] = SEARCH_TERMS,
    per_page: int = 20,
    max_retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> NewsRefreshStats:
    """Pull each term, dedupe on external_id, upsert. Commits once at the end
    (per-term failures are isolated and reported in ``stats.errors``)."""
    fetch = fetcher or default_fetcher(per_page=per_page)
    stats = NewsRefreshStats()
    seen_this_run: set[str] = set()

    for term in terms:
        try:
            payload = _fetch_with_backoff(fetch, term, max_retries, sleep)
        except Exception as exc:  # noqa: BLE001 - one term never aborts the rest
            logger.warning("Federal Register fetch for %r failed: %s", term, exc)
            stats.errors[term] = f"{type(exc).__name__}: {exc}"
            continue
        results = payload.get("results") if isinstance(payload, dict) else None
        for doc in results or []:
            stats.fetched += 1
            parsed = parse_fr_document(doc) if isinstance(doc, dict) else None
            if parsed is None:
                stats.skipped += 1
                continue
            if parsed["external_id"] in seen_this_run:
                stats.skipped += 1
                continue
            seen_this_run.add(parsed["external_id"])
            existing = db.scalar(
                select(NewsItem).where(NewsItem.external_id == parsed["external_id"])
            )
            if existing is None:
                db.add(NewsItem(**parsed))
                stats.added += 1
            else:
                for key, value in parsed.items():
                    setattr(existing, key, value)
                stats.updated += 1
    db.commit()
    logger.info(
        "News refresh: %d fetched, %d added, %d updated, %d skipped, errors=%s",
        stats.fetched,
        stats.added,
        stats.updated,
        stats.skipped,
        stats.errors,
    )
    return stats


def list_news(
    db: Session,
    category: str | None = None,
    limit: int = 30,
) -> list[NewsItem]:
    if category is not None and category not in NEWS_CATEGORIES:
        raise ValueError(f"Unknown category '{category}'. Valid: {', '.join(NEWS_CATEGORIES)}")
    query = select(NewsItem).order_by(NewsItem.published_at.desc(), NewsItem.id.desc())
    if category:
        query = query.where(NewsItem.category == category)
    return list(db.scalars(query.limit(limit)))


# --- Opportunities -----------------------------------------------------------

_OPPORTUNITIES_PATH = Path(__file__).resolve().parent.parent / "data" / "opportunities.json"


def load_opportunity_seed(path: Path | None = None) -> list[dict]:
    data = json.loads((path or _OPPORTUNITIES_PATH).read_text())
    return data.get("opportunities", [])


def seed_opportunities(db: Session, entries: list[dict] | None = None) -> dict:
    """Idempotent upsert of the curated catalog, keyed by URL. Safe to run
    on every deploy / first feed read; edits in the JSON propagate."""
    added = updated = 0
    for entry in entries if entries is not None else load_opportunity_seed():
        fields = {
            "kind": entry["kind"],
            "name": entry["name"],
            "org": entry["org"],
            "url": entry["url"],
            "deadline": _parse_date(entry.get("deadline")),
            "deadline_note": entry.get("deadline_note"),
            "eligibility": entry.get("eligibility") or {},
            "amount": entry.get("amount"),
            "description": entry.get("description"),
            "is_active": True,
        }
        existing = db.scalar(select(Opportunity).where(Opportunity.url == fields["url"]))
        if existing is None:
            db.add(Opportunity(**fields))
            added += 1
        else:
            for key, value in fields.items():
                setattr(existing, key, value)
            updated += 1
    db.commit()
    total = db.scalar(select(func.count()).select_from(Opportunity)) or 0
    return {"added": added, "updated": updated, "total": total}


def list_opportunities(
    db: Session,
    kind: str | None = None,
    f1: bool | None = None,
    hbcu: bool | None = None,
    track: str | None = None,
) -> list[Opportunity]:
    """Filtered catalog. The catalog is small (~20 rows), so eligibility
    JSON filtering happens in Python for SQLite/Postgres portability.

    ``f1=True`` keeps entries whose eligibility is not ``restricted``
    (``open`` or ``verify`` — the feed labels which); ``f1=False`` keeps
    only ``restricted`` ones. ``hbcu=True`` keeps HBCU-tagged entries.
    ``track`` matches the entry's tracks or a catch-all ``all`` track.
    """
    rows = list(
        db.scalars(
            select(Opportunity)
            .where(Opportunity.is_active.is_(True))
            .order_by(Opportunity.deadline.asc().nulls_last(), Opportunity.name)
        )
    )
    if kind:
        rows = [row for row in rows if row.kind == kind]
    if f1 is not None:
        rows = [row for row in rows if ((row.eligibility or {}).get("f1") != "restricted") == f1]
    if hbcu is not None:
        rows = [row for row in rows if bool((row.eligibility or {}).get("hbcu")) == hbcu]
    if track:
        wanted = track.strip().lower()
        rows = [
            row
            for row in rows
            if wanted in (row.eligibility or {}).get("tracks", [])
            or "all" in (row.eligibility or {}).get("tracks", [])
        ]
    return rows


def refresh_news_if_stale(db: Session, max_age_hours: int = 12) -> bool:
    """Refresh visa news when the newest stored item fetch is stale.

    Uses NewsItem.updated_at as the fetch marker; first run (empty table)
    always refreshes. Returns True when a refresh ran.
    """
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import func, select

    latest = db.scalar(select(func.max(NewsItem.updated_at)))
    if latest is not None:
        if latest.tzinfo is None:
            latest = latest.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - latest < timedelta(hours=max_age_hours):
            return False
    refresh_news(db)
    return True
