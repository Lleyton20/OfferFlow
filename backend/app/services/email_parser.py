"""Deterministic parser for pasted recruiting emails.

No model calls, no network: the same email always parses the same way, and every
decision is traceable to a matched signal phrase, which is returned alongside the
result so the UI (and tests) can show *why* an email was classified the way it was.

Honesty rules:

- A field that cannot be extracted is ``None`` — the parser never invents a
  company, role, or date. In particular, mail sent through an ATS
  (greenhouse.io, lever.co, ...) does not yield a company from the sender domain,
  because the domain names the ATS, not the employer.
- Classification needs at least one signal phrase. An email with none is
  ``other`` with low confidence and no status, and the sync layer refuses to
  apply it.
- A date only counts as a deadline when it sits next to a deadline cue
  ("by", "before", "deadline", "due", "expires", ...). An interview scheduled
  "on January 15" is not a deadline.

Deadline year inference: when a deadline gives a month and day but no year
("complete by January 15"), the year is inferred against ``reference_date``
(today by default): the next occurrence of that month/day — this year if it is
today or still ahead, next year if it has already passed. Recruiting deadlines
are always in the near future, so "by January 15" read in December means the
coming January.

Event types and the pipeline status each one implies:

- ``confirmation``     -> Applied
- ``oa_invite``        -> Online Assessment
- ``interview_invite`` -> Recruiter Screen / Technical Interview / Final Round,
  depending on the stage named in the email (a generic "interview" with no
  stage named maps to Technical Interview; see ``_interview_status``)
- ``offer``            -> Offer
- ``rejection``        -> Rejected
- ``other``            -> no status
"""

import re
from dataclasses import dataclass, field
from datetime import date

# (phrase, weight). Strong, unambiguous phrases outweigh generic politeness, so
# "Thank you for applying ... unfortunately we will not be moving forward"
# classifies as a rejection, not a confirmation.
_SIGNALS: dict[str, list[tuple[str, int]]] = {
    "rejection": [
        ("will not be moving forward", 4),
        ("not be moving forward", 4),
        ("not moving forward", 4),
        ("decided to move forward with other candidates", 4),
        ("move forward with other candidates", 4),
        ("moving forward with other candidates", 4),
        ("will not be proceeding", 4),
        ("not be proceeding with your application", 4),
        ("no longer under consideration", 4),
        ("not selected for", 3),
        ("regret to inform", 3),
        ("position has been filled", 3),
        ("decided not to move forward", 4),
        ("unable to offer you", 3),
        ("not a match at this time", 3),
        ("other candidates whose qualifications", 3),
        ("after careful consideration", 2),
        ("unfortunately", 1),
    ],
    "offer": [
        ("pleased to offer", 4),
        ("offer of employment", 4),
        ("extend an offer", 4),
        ("extending an offer", 4),
        ("offer letter", 3),
        ("like to offer you", 4),
        ("happy to offer", 4),
        ("congratulations", 1),
    ],
    "oa_invite": [
        ("online assessment", 4),
        ("coding assessment", 4),
        ("technical assessment", 3),
        ("take-home", 3),
        ("take home assignment", 3),
        ("hackerrank", 3),
        ("codesignal", 3),
        ("complete the assessment", 3),
        ("assessment invitation", 3),
        ("invited to complete an assessment", 4),
    ],
    "interview_invite": [
        ("invite you to interview", 4),
        ("invitation to interview", 4),
        ("interview invitation", 4),
        ("schedule an interview", 3),
        ("schedule your interview", 3),
        ("schedule a call", 2),
        ("phone screen", 3),
        ("recruiter screen", 3),
        ("technical interview", 3),
        ("final round", 3),
        ("final interview", 3),
        ("onsite interview", 3),
        ("on-site interview", 3),
        ("next step in the interview process", 3),
        ("move forward in the interview process", 3),
        ("moving forward in the process", 2),
        ("would like to speak with you", 2),
    ],
    "confirmation": [
        ("application received", 4),
        ("received your application", 4),
        ("we have received your application", 4),
        ("thank you for applying", 3),
        ("thanks for applying", 3),
        ("application has been submitted", 4),
        ("successfully submitted", 3),
        ("application confirmation", 3),
        ("confirm receipt of your application", 4),
        ("your application is under review", 2),
    ],
}

# Tie-break order when two categories score the same: the more consequential,
# later-stage reading wins, because a confirmation phrase ("thank you for
# applying") appears as boilerplate inside almost every later-stage email.
_PRIORITY = ["rejection", "offer", "oa_invite", "interview_invite", "confirmation"]

_STATUS_BY_EVENT = {
    "confirmation": "Applied",
    "oa_invite": "Online Assessment",
    "offer": "Offer",
    "rejection": "Rejected",
    "other": None,
}

# Domains that identify the sending platform, not the employer. A company is
# only taken from such a domain when the subdomain is the employer's slug
# (stripe.greenhouse.io), never from the platform name itself.
_ATS_DOMAINS = {
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "workday.com",
    "myworkday.com",
    "myworkdayjobs.com",
    "icims.com",
    "smartrecruiters.com",
    "jobvite.com",
    "breezy.hr",
    "workable.com",
    "bamboohr.com",
    "taleo.net",
    "successfactors.com",
    "eightfold.ai",
    "gem.com",
}
_GENERIC_DOMAINS = {
    "example.com",
    "example.net",
    "example.org",
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "aol.com",
    "protonmail.com",
}
# Subdomain labels that say nothing about the employer.
_GENERIC_SUBDOMAINS = {
    "mail",
    "email",
    "noreply",
    "no-reply",
    "notifications",
    "notification",
    "careers",
    "jobs",
    "recruiting",
    "talent",
    "hire",
    "hiring",
    "apply",
    "boards",
    "www",
    "us",
    "eu",
    "app",
    "send",
    "mg",
    "em",
}
# Words stripped from the end of an extracted company name.
_COMPANY_SUFFIX_NOISE = {
    "recruiting",
    "recruitment",
    "careers",
    "talent",
    "acquisition",
    "hiring",
    "team",
    "hr",
    "people",
}
_COMPANY_STOPWORDS = {"the", "our", "this", "your", "we", "a", "an", "us", "it"}

_MONTHS = {
    name: index
    for index, name in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}
_MONTH_PATTERN = "|".join(
    sorted([*list(_MONTHS), *[name[:3] for name in _MONTHS]], key=len, reverse=True)
)


@dataclass
class ParsedEmail:
    event_type: str
    company: str | None
    role: str | None
    status: str | None
    deadline: str | None  # ISO date, YYYY-MM-DD
    confidence: float
    matched_signals: list[str] = field(default_factory=list)


def _classify(text: str) -> tuple[str, int, list[str]]:
    lowered = text.lower()
    best_type, best_score, best_signals = "other", 0, []
    for event_type in _PRIORITY:
        score = 0
        signals: list[str] = []
        for phrase, weight in _SIGNALS[event_type]:
            if phrase in lowered:
                score += weight
                signals.append(phrase)
        if score > best_score:
            best_type, best_score, best_signals = event_type, score, signals
    if best_score < 2:
        # A single weak phrase ("unfortunately", "congratulations") is
        # politeness, not evidence. Report the signals but do not classify,
        # so a stray word can never move a card to a terminal stage.
        return "other", best_score, best_signals
    return best_type, best_score, best_signals


def _interview_status(text: str) -> str:
    lowered = text.lower()
    if any(p in lowered for p in ("final round", "final interview", "onsite", "on-site")):
        return "Final Round"
    if any(
        p in lowered
        for p in ("recruiter screen", "phone screen", "introductory call", "intro call")
    ):
        return "Recruiter Screen"
    # "Technical interview", and a generic interview invite with no stage named:
    # after an application/OA the next substantive stage is the technical round,
    # and the transition rules keep this from ever moving a card backwards.
    return "Technical Interview"


def _clean_company(raw: str | None) -> str | None:
    if not raw:
        return None
    name = raw.strip(" \t\r\n.,;:|—–-()[]<>\"'")
    words = name.split()
    while words and words[-1].strip(".,").lower() in _COMPANY_SUFFIX_NOISE:
        words.pop()
    while words and words[0].lower() in _COMPANY_STOPWORDS:
        words.pop(0)
    while len(words) > 1 and words[-1].strip(".,").lower() in {
        "thank",
        "thanks",
        "your",
        "you",
        "we",
        "please",
        "congratulations",
        "the",
    }:
        words.pop()
    if not words:
        return None
    name = " ".join(words).strip(".,;:|—–-")
    if len(name) < 2 or name.lower() in _COMPANY_STOPWORDS:
        return None
    return name


# A capitalized name: one to four capitalized words (allowing &, ', - inside,
# and a period only when a letter follows, so "Mercury. Your" stops at Mercury).
# Words are joined by spaces/tabs only, never a newline, so a capture cannot
# swallow the first word of the next sentence or line ("Stripe\nThank you").
_NAME_WORD = r"[A-Z](?:[A-Za-z0-9&'-]|\.(?=[A-Za-z]))*"
_NAME = rf"{_NAME_WORD}(?:[ \t]+(?:{_NAME_WORD}|&)){{0,3}}"
_COMPANY_PATTERNS = [
    re.compile(rf"\bapplication to ({_NAME})"),
    re.compile(rf"\bapplying to ({_NAME})"),
    re.compile(rf"\bapplied to ({_NAME})"),
    re.compile(rf"\bapplication at ({_NAME})"),
    re.compile(rf"\b(?:position|role|opportunity) at ({_NAME})"),
    re.compile(rf"\bjoin(?:ing)? ({_NAME})(?:\s+as\b|[.!,\n]|$)"),
    re.compile(rf"\bteam at ({_NAME})"),
    re.compile(rf"\bThe ({_NAME}) (?:Recruiting |Talent Acquisition |Hiring )?Team\b"),
    re.compile(rf"^({_NAME}) (?:Recruiting|Talent Acquisition|Careers|Hiring)\b", re.M),
    re.compile(rf"(?:Recruiting|Talent Acquisition|Careers|Hiring)(?: Team)?\s*[|—–-]\s*({_NAME})"),
]


def _company_from_text(text: str) -> str | None:
    for pattern in _COMPANY_PATTERNS:
        match = pattern.search(text)
        if match:
            company = _clean_company(match.group(1))
            if company:
                return company
    return None


def _company_from_sender(sender: str | None) -> tuple[str | None, str | None]:
    """Returns (company, how) — how is "sender-name" or "sender-domain"."""
    if not sender:
        return None, None
    display = sender.split("<")[0].strip(" \"'")
    if display and "@" not in display:
        company = _clean_company(display)
        # A person's name is not a company; only trust display names that carry
        # a recruiting marker ("Stripe Recruiting", "Careers at Stripe").
        lowered = display.lower()
        if company and any(
            marker in lowered for marker in ("recruit", "careers", "talent", "hiring", "jobs")
        ):
            at_match = re.search(rf"\bat ({_NAME})$", display)
            if at_match:
                return _clean_company(at_match.group(1)), "sender-name"
            return company, "sender-name"
    email_match = re.search(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", sender)
    if not email_match:
        return None, None
    labels = email_match.group(1).lower().split(".")
    domain = ".".join(labels[-2:])
    subdomains = [label for label in labels[:-2] if label not in _GENERIC_SUBDOMAINS]
    if domain in _GENERIC_DOMAINS:
        return None, None
    if domain in _ATS_DOMAINS:
        # Only an employer slug subdomain (stripe.greenhouse.io) names a company.
        if not subdomains:
            return None, None
        slug = subdomains[-1]
    else:
        slug = labels[-2]
    company = _clean_company(slug.replace("-", " ").replace("_", " ").title())
    return (company, "sender-domain") if company else (None, None)


_ROLE_STOP = r"(?=\s+(?:position|role|opportunity)\b|\s+at\s+[A-Z]|[.!?;:\n|—–]|\s+-\s+|$)"
_ROLE_PATTERNS = [
    re.compile(rf"\bfor the (.+?){_ROLE_STOP}", re.I),
    re.compile(rf"\bapplication for (?:the )?(.+?){_ROLE_STOP}", re.I),
    re.compile(rf"\bapplied for (?:the )?(.+?){_ROLE_STOP}", re.I),
    re.compile(rf"\b(?:position|role) of (.+?){_ROLE_STOP}", re.I),
    # "your Stripe application" is company, not role — require a role word.
    re.compile(
        r"\byour ((?:[\w&/-]+ )*(?:intern|engineer|developer|analyst|manager|"
        r"designer|scientist|associate)[\w&/ -]*?) application\b",
        re.I,
    ),
    re.compile(r"\bthe (.+?) (?:position|role) at [A-Z]", re.I),
    re.compile(r"\b(.+?) (?:position|role) at [A-Z]", re.I),
]
_ROLE_NOISE = {"position", "role", "opportunity", "job", "opening", "application"}


def _clean_role(raw: str | None) -> str | None:
    if not raw:
        return None
    role = re.sub(r"\s+", " ", raw).strip(" \t\r\n.,;:|—–-()[]<>\"'")
    role = re.sub(r"^(?:the|a|an)\s+", "", role, flags=re.I)
    if not role or role.lower() in _ROLE_NOISE:
        return None
    if len(role.split()) > 8 or len(role) < 3:
        return None
    if not any(char.isalpha() for char in role):
        return None
    # Reject captures that swallowed a sentence ("for the next steps ...").
    if role.lower().startswith(("next step", "opportunity to", "chance to")):
        return None
    return role


def _role_from_text(subject: str, body: str) -> str | None:
    for text in (subject, body):
        for pattern in _ROLE_PATTERNS:
            for match in pattern.finditer(text):
                role = _clean_role(match.group(1))
                if role:
                    return role
    # Subject of the form "Software Engineer Intern at Stripe" / "... — Stripe".
    match = re.match(r"^(.+?)\s+(?:at|—|–|-)\s+[A-Z]", subject.strip())
    if match:
        role = _clean_role(match.group(1))
        if role and any(
            word in role.lower()
            for word in ("intern", "engineer", "developer", "analyst", "manager", "designer")
        ):
            return role
    return None


_DEADLINE_CUE = (
    r"(?:complete|submit|respond|reply|finish|return)?\s*"
    r"(?:by|before|no later than|deadline(?:\s+is)?\s*:?|due(?:\s+on|\s+by)?|"
    r"expires?(?:\s+on)?|expiring(?:\s+on)?)"
)
_DATE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), "iso"),
    (
        re.compile(
            rf"\b({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?",
            re.I,
        ),
        "month-day",
    ),
    (
        re.compile(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_PATTERN})\.?(?:,?\s+(\d{{4}}))?",
            re.I,
        ),
        "day-month",
    ),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), "us"),
]


def _month_number(name: str) -> int | None:
    lowered = name.lower().rstrip(".")
    if lowered in _MONTHS:
        return _MONTHS[lowered]
    for full, number in _MONTHS.items():
        if full.startswith(lowered):
            return number
    return None


def _infer_year(month: int, day: int, reference: date) -> int:
    """Next occurrence of month/day on or after the reference date."""
    try:
        candidate = date(reference.year, month, day)
    except ValueError:
        return reference.year
    return reference.year if candidate >= reference else reference.year + 1


def _deadline_from_text(text: str, reference: date) -> str | None:
    cue_pattern = re.compile(_DEADLINE_CUE, re.I)
    for cue in cue_pattern.finditer(text):
        # Only look a short window past the cue, so an unrelated date later in
        # the email is not mistaken for the deadline.
        window = text[cue.end() : cue.end() + 48]
        for pattern, kind in _DATE_PATTERNS:
            match = pattern.search(window)
            if not match:
                continue
            try:
                if kind == "iso":
                    parsed = date(int(match[1]), int(match[2]), int(match[3]))
                elif kind == "us":
                    parsed = date(int(match[3]), int(match[1]), int(match[2]))
                elif kind == "month-day":
                    month = _month_number(match[1])
                    if month is None:
                        continue
                    year = (
                        int(match[3]) if match[3] else _infer_year(month, int(match[2]), reference)
                    )
                    parsed = date(year, month, int(match[2]))
                else:  # day-month
                    month = _month_number(match[2])
                    if month is None:
                        continue
                    year = (
                        int(match[3]) if match[3] else _infer_year(month, int(match[1]), reference)
                    )
                    parsed = date(year, month, int(match[1]))
            except ValueError:
                continue
            return parsed.isoformat()
    return None


def parse_email(
    subject: str = "",
    body: str = "",
    sender: str | None = None,
    reference_date: date | None = None,
) -> ParsedEmail:
    """Parse one recruiting email. Unknown fields come back as ``None``."""
    subject = subject or ""
    body = body or ""
    text = f"{subject}\n{body}"
    reference = reference_date or date.today()

    event_type, score, signals = _classify(text)
    status = (
        _interview_status(text)
        if event_type == "interview_invite"
        else _STATUS_BY_EVENT[event_type]
    )

    company = _company_from_text(text)
    if company:
        signals.append("company:email-text")
    else:
        company, how = _company_from_sender(sender)
        if company and how:
            signals.append(f"company:{how}")

    role = _role_from_text(subject, body)
    if role:
        signals.append("role:email-text")

    deadline = _deadline_from_text(text, reference)
    if deadline:
        signals.append("deadline:cue-date")

    if event_type == "other":
        confidence = 0.1
    else:
        # One weak signal is a guess; several strong ones are near-certain.
        # Extracted company/role corroborate that this is a recruiting email
        # about a specific application.
        confidence = 0.45 + 0.12 * score
        if company:
            confidence += 0.08
        if role:
            confidence += 0.05
        confidence = min(confidence, 0.97)

    return ParsedEmail(
        event_type=event_type,
        company=company,
        role=role,
        status=status,
        deadline=deadline,
        confidence=round(confidence, 2),
        matched_signals=signals,
    )
