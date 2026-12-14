"""Sponsorship intelligence for job postings.

Classifies a posting for an F-1 student who would work on CPT and needs
sponsorship later. Precedence is deliberate and conservative:

1. ``excluded`` — the posting itself rules the student out (no sponsorship,
   citizenship/U.S.-Person/ITAR/clearance requirements, F-1/CPT/OPT excluded).
   An explicit exclusion always wins over friendly language elsewhere in the
   same posting: boilerplate saying "we sponsor" does not override a
   role-specific "no sponsorship for this position".
2. ``friendly`` — the posting mentions sponsorship/CPT/OPT positively.
3. ``h1b_history`` — the posting is silent, but the employer is in the H-1B
   employer dataset (curated seed or a USCIS import; see ``app/data/``).
   History is a signal, not a promise for this role.
4. ``unstated`` — no signal either way. ``f1_cpt_open`` stays True: silence
   is not an exclusion, and the posting is worth applying to.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

Status = Literal["excluded", "friendly", "h1b_history", "unstated"]

LABELS: dict[Status, str] = {
    "excluded": "Posting excludes sponsorship",
    "friendly": "Sponsorship mentioned",
    "h1b_history": "Sponsors H-1B (history)",
    "unstated": "Sponsorship unstated",
}

_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "h1b_employers.json"


@dataclass(frozen=True)
class SponsorshipResult:
    status: Status
    label: str
    evidence: str | None
    f1_cpt_open: bool


def _result(status: Status, evidence: str | None) -> SponsorshipResult:
    return SponsorshipResult(
        status=status,
        label=LABELS[status],
        evidence=evidence,
        f1_cpt_open=status != "excluded",
    )


# --- Posting text patterns ---------------------------------------------------
# Patterns are matched case-insensitively against title + description. The
# matched text becomes the evidence snippet, so patterns capture the phrase a
# human would point at, not just a keyword.

_EXCLUSION_PATTERNS = [
    # F-1 / CPT / OPT explicitly excluded, either word order.
    r"\b(?:f-?1|cpt|opt|stem[ -]?opt)\b[^.\n]{0,60}?\b(?:not eligible|ineligible|excluded|"
    r"not accepted|not considered|does not qualify|do not qualify|cannot|will not|not permitted)\b",
    r"\b(?:not eligible|ineligible|excluded)\b[^.\n]{0,40}?\b(?:f-?1|cpt|opt)\b",
    r"\bno (?:cpt|opt)\b",
    # No sponsorship, now or in the future.
    r"\b(?:will not|does not|do not|doesn't|won't|cannot|can not|unable to|not able to)\b"
    r"[^.\n]{0,50}?\b(?:sponsor|sponsorship)\b",
    r"\bno (?:visa |immigration )?sponsorship\b[^.\n]{0,40}",
    r"\bsponsorship\b[^.\n]{0,30}?\b(?:is not|not|never)\b[^.\n]{0,20}?"
    r"\b(?:available|offered|provided|supported)\b",
    r"\b(?:not eligible|ineligible)\b[^.\n]{0,30}?\b(?:visa |immigration )?sponsorship\b",
    r"\bsponsorship\s*[:\-]\s*(?:no|none|not available)\b",
    r"\b(?:requiring|require|need|needs) (?:visa |immigration )?sponsorship\b[^.\n]{0,50}?"
    r"\b(?:not be considered|not considered|cannot|will not)\b",
    r"\bsponsorship\b[^.\n]{0,40}?\bwill not be (?:provided|offered|available)\b",
    r"\b(?:h-?1b|visa)\b[^.\n]{0,30}?\b(?:transfers? )?(?:not supported|not available)\b",
    # Must be authorized without sponsorship / permanently authorized.
    r"\b(?:authorized|authorised|authorization|authorisation)\b[^.\n]{0,80}?"
    r"\bwithout (?:the need for )?(?:visa |immigration )?sponsorship\b",
    r"\bwithout (?:the need for )?(?:visa |immigration )?sponsorship\b[^.\n]{0,40}",
    r"\bpermanent(?:ly)? (?:work )?(?:authorized|authorised|authorization|authorisation)\b",
    r"\bmust (?:have|be)\b[^.\n]{0,30}?\bpermanent\b[^.\n]{0,20}?\b(?:authorization|authorisation)\b",
    # Citizenship / permanent-resident only.
    r"\b(?:u\.?s\.?|united states) citizens?\b[^.\n]{0,40}?\bonly\b",
    r"\bonly\b[^.\n]{0,30}?\b(?:u\.?s\.?|united states) citizens?\b",
    r"\bmust be\b[^.\n]{0,30}?\b(?:a )?(?:u\.?s\.?|united states) citizen\b",
    r"\bcitizens? (?:or|and) (?:lawful )?permanent residents?\b[^.\n]{0,20}?\bonly\b",
    r"\bonly\b[^.\n]{0,30}?\bpermanent residents?\b",
    r"\bpermanent residents? only\b",
    r"\bgreen card holders? only\b",
    r"\bcitizenship (?:is )?required\b",
    # U.S. Person / ITAR / export control.
    r"\bu\.?s\.? persons?\b",
    r"\bITAR\b",
    r"\bexport[ -]control(?:led|s)?\b",
    # Security clearance required (a bare mention in benefits text is not enough).
    r"\b(?:active|current|must have|requires?|required|ability to obtain|eligible for|"
    r"eligible to obtain)\b[^.\n]{0,40}?\bsecurity clearance\b",
    r"\bsecurity clearance\b[^.\n]{0,20}?\b(?:required|is required)\b",
    r"\b(?:ts/sci|top secret|secret) clearance\b",
]

_FRIENDLY_PATTERNS = [
    r"\bsponsorship\s*[:\-]\s*yes\b",
    r"\b(?:visa |immigration )?sponsorship\b[^.\n]{0,30}?"
    r"\b(?:is available|available|provided|offered|supported)\b",
    r"\b(?:we|company) (?:will |can |do )?sponsor\b[^.\n]{0,40}",
    r"\b(?:provide|provides|offer|offers|offering|providing)\b[^.\n]{0,30}?"
    r"\b(?:visa |immigration |h-?1b )?sponsorship\b",
    r"\bh-?1b sponsorship\b",
    r"\bsponsor(?:s|ing)? (?:h-?1b|work visas?|visas?)\b",
    r"\b(?:cpt|opt|f-?1)\b[^.\n]{0,40}?\b(?:welcome|eligible|encouraged|accepted|supported)\b",
    r"\b(?:eligible|welcome)\b[^.\n]{0,30}?\b(?:cpt|opt|f-?1)\b",
    r"\binternational students?\b[^.\n]{0,30}?\b(?:encouraged|welcome)\b",
    # Bare mentions, only reached when no exclusion matched above.
    r"\bvisa sponsorship\b",
    r"\bh-?1b\b",
]

# One alternation per group: a single scan of the description instead of one
# per pattern (~30x faster on long postings, which matters for stats counts
# over every active posting). Group order still gives exclusion precedence;
# within a group the leftmost match becomes the evidence.
_EXCLUSION_RE = re.compile("|".join(f"(?:{p})" for p in _EXCLUSION_PATTERNS), re.IGNORECASE)
_FRIENDLY_RE = re.compile("|".join(f"(?:{p})" for p in _FRIENDLY_PATTERNS), re.IGNORECASE)
_TRIGGERS = (
    "sponsor",
    "citizen",
    "permanent",
    "person",
    "itar",
    "export",
    "clearance",
    "cpt",
    "opt",
    "f-1",
    "f1",
    "h-1b",
    "h1b",
    "international student",
    "authorized",
    "authorised",
    "green card",
)


def _evidence(match: re.Match) -> str:
    snippet = " ".join(match.group(0).split()).strip(" ,;:")
    return snippet[:160].rstrip()


# --- Company dataset ---------------------------------------------------------

# Corporate suffixes / legal-form tokens stripped from either end of a name
# when matching, so USCIS petitioner names ("GOOGLE LLC", "AMAZON COM INC",
# "JPMORGAN CHASE & CO", "WELLS FARGO BANK NA" via alias) and posting names
# ("Google", "Amazon") resolve to the same key. Meaningful words such as
# "systems", "technologies" or "labs" are deliberately NOT stripped: they
# distinguish employers, and the dataset's alias lists cover known variants.
_SUFFIX_TOKENS = {
    "inc",
    "incorporated",
    "llc",
    "pllc",
    "corp",
    "corporation",
    "co",
    "company",
    "companies",
    "ltd",
    "limited",
    "plc",
    "lp",
    "llp",
    "pc",
    "pa",
    "pbc",
    "na",
    "gmbh",
    "bv",
    "nv",
    "sa",
    "srl",
    "pty",
    "kk",
    "group",
    "holdings",
    "holding",
    "usa",
    "us",
    "the",
    "and",
}


def normalize_company(name: str) -> str:
    """Canonical key for matching employer names across sources.

    Lowercases, folds accents, expands "&" to "and", drops apostrophes
    ("McDonald's" -> "mcdonalds"), joins dotted initials ("I.B.M." -> "ibm",
    "J.P. Morgan" -> "jp morgan"), treats other punctuation as spaces, drops
    a trailing domain suffix ("Amazon.com" -> "amazon"), and strips
    corporate suffixes from either end ("The Goldman Sachs Group, Inc." ->
    "goldman sachs", "Google LLC" -> "google").
    """
    folded = unicodedata.normalize("NFKD", (name or "").lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    folded = folded.replace("&", " and ").replace("'", "").replace("\u2019", "")
    # "amazon.com" / "salesforce.com" -> the brand, not "amazoncom".
    folded = re.sub(r"\.(?:com|io|ai|net|org|co)\b", " ", folded)
    # Dotted initials join up; a remaining period is just punctuation.
    folded = re.sub(r"(?<=[a-z0-9])\.(?=[a-z0-9])", "", folded)
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", folded)
    tokens = cleaned.split()
    # Only "the" comes off the front: "U.S. Bancorp" / "US Foods" keep "us".
    while tokens and tokens[0] == "the":
        tokens.pop(0)
    while tokens and tokens[-1] in _SUFFIX_TOKENS:
        tokens.pop()
    return " ".join(tokens)


@dataclass(frozen=True)
class EmployerRecord:
    """One dataset entry. ``approvals`` is None for curated-seed records
    (known sponsor, no verified count — never dressed up as a number) and a
    real count for imported records, with ``year`` (fiscal year) and
    ``source`` recorded per record. Denial / breakdown counts are present
    only when the source file carried them."""

    company: str
    approvals: int | None
    year: int | None
    source: str
    denials: int | None = None
    initial_approvals: int | None = None
    continuing_approvals: int | None = None
    initial_denials: int | None = None
    continuing_denials: int | None = None

    @property
    def data_kind(self) -> str:
        """``uscis`` / ``reported_counts`` when real counts back the record,
        ``curated_seed`` when it is a seed-only known-sponsor entry."""
        if self.approvals is None:
            return "curated_seed"
        return "uscis" if "uscis" in self.source.lower() else "reported_counts"


def employer_evidence(record: EmployerRecord) -> str:
    """The one honest evidence line, shared by badges, Stay Score and Flow.

    Real counts read "Google: 1,234 H-1B approvals in FY2024 · USCIS H-1B
    Employer Data Hub (56 denials)"; seed-only records say so plainly."""
    if record.approvals is None:
        return f"{record.company} is a known H-1B sponsor ({record.source})"
    year = f" in FY{record.year}" if record.year else ""
    denials = f" ({record.denials:,} denials)" if record.denials is not None else ""
    return (
        f"{record.company}: {record.approvals:,} H-1B approvals{year} "
        f"\u00b7 {record.source}{denials}"
    )


def _valid_count(value: object) -> int | None:
    """Dataset counts must be non-negative ints; anything else (a hand-edit
    gone wrong, a string, a negative) reads as unknown, never as data."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _valid_year(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 1990 <= value <= 2100 else None


@lru_cache(maxsize=1)
def _employer_index() -> dict[str, EmployerRecord]:
    """Normalized name/alias -> record, loaded once from the dataset JSON.

    If two entries claim the same key (e.g. a seed row and an imported row
    for one employer), the entry with real approval counts wins."""
    try:
        data = json.loads(_DATA_PATH.read_text())
    except (OSError, ValueError):
        return {}
    index: dict[str, EmployerRecord] = {}
    for entry in data.get("employers", []) if isinstance(data, dict) else []:
        if not isinstance(entry, dict) or not str(entry.get("company") or "").strip():
            continue
        record = EmployerRecord(
            company=str(entry["company"]).strip(),
            approvals=_valid_count(entry.get("approvals")),
            year=_valid_year(entry.get("year")),
            source=entry.get("source") or data.get("source") or "curated seed — verify on posting",
            denials=_valid_count(entry.get("denials")),
            initial_approvals=_valid_count(entry.get("initial_approvals")),
            continuing_approvals=_valid_count(entry.get("continuing_approvals")),
            initial_denials=_valid_count(entry.get("initial_denials")),
            continuing_denials=_valid_count(entry.get("continuing_denials")),
        )
        aliases = entry.get("aliases") or []
        for name in [record.company, *(a for a in aliases if isinstance(a, str))]:
            key = normalize_company(name)
            if not key:
                continue
            existing = index.get(key)
            if existing is None or (existing.approvals is None and record.approvals is not None):
                index[key] = record
    return index


def lookup_employer(company: str) -> EmployerRecord | None:
    """Matches a posting's company against the dataset, aliases included.

    Exact normalized match first, then a token-prefix match so "Google Cloud"
    or "Amazon Web Services" resolve to their parent entry.
    """
    normalized = normalize_company(company or "")
    if not normalized:
        return None
    index = _employer_index()
    if normalized in index:
        return index[normalized]
    best: tuple[int, EmployerRecord] | None = None
    for key, record in index.items():
        if normalized.startswith(key + " ") and (best is None or len(key) > best[0]):
            best = (len(key), record)
    return best[1] if best else None


# --- Classifier --------------------------------------------------------------


def classify_posting(company: str, title: str, description: str | None) -> SponsorshipResult:
    """Classifies one posting. Explicit exclusion beats friendly language,
    which beats employer H-1B history, which beats silence."""
    text = "\n".join(part for part in (title, description) if part)
    # Cheap gate: every pattern needs one of these substrings, and most
    # postings mention none of them.
    lowered = text.lower()
    if not any(trigger in lowered for trigger in _TRIGGERS):
        return _history_or_unstated(company)
    if match := _EXCLUSION_RE.search(text):
        return _result("excluded", _evidence(match))
    if match := _FRIENDLY_RE.search(text):
        return _result("friendly", _evidence(match))
    return _history_or_unstated(company)


def _history_or_unstated(company: str) -> SponsorshipResult:
    record = lookup_employer(company)
    if record is not None:
        return _result("h1b_history", employer_evidence(record))
    return _result("unstated", None)
