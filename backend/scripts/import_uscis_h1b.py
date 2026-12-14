#!/usr/bin/env python3
"""Import USCIS H-1B Employer Data Hub figures into the sponsorship dataset.

Download the employer data file (CSV) from the USCIS H-1B Employer Data Hub
(https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub),
then run:

    python scripts/import_uscis_h1b.py path/to/h1b_data.csv [--year 2025]

This writes ``app/data/h1b_employers.json`` in the same shape as the curated
seed, but with real approval counts and a USCIS source note per employer.
Header names are matched tolerantly (the hub has renamed columns over the
years): an employer/petitioner column plus approval columns — "Initial
Approval" and "Continuing Approval" are summed when both are present,
otherwise a single total/approvals column is used. Rows for the same
employer (one per city/ZIP in the hub export) are aggregated. Aliases from
the existing dataset are carried over for employers that match, so
"Google LLC" in a posting still resolves after an import.

Only employers with at least one approval are kept. Nothing is estimated:
counts come straight from the CSV.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = BACKEND_DIR / "app" / "data" / "h1b_employers.json"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.sponsorship import normalize_company  # noqa: E402

_EMPLOYER_HEADERS = (
    "employer petitioner name",
    "employer name",
    "petitioner name",
    "employer",
    "company",
)
_YEAR_HEADERS = ("fiscal year", "year")
_TOTAL_HEADERS = ("total approvals", "approvals", "approval count", "approved", "total approval")


def _header_key(header: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", header.lower()).split())


def _find_column(fieldnames: list[str], candidates: tuple[str, ...]) -> str | None:
    by_key = {_header_key(name): name for name in fieldnames if name}
    for candidate in candidates:
        if candidate in by_key:
            return by_key[candidate]
    return None


def _approval_columns(fieldnames: list[str]) -> list[str]:
    """Initial + continuing approvals when present, else one total column."""
    by_key = {_header_key(name): name for name in fieldnames if name}
    parts = [
        by_key[key]
        for key in (
            "initial approval",
            "initial approvals",
            "continuing approval",
            "continuing approvals",
        )
        if key in by_key
    ]
    if parts:
        return parts
    total = _find_column(fieldnames, _TOTAL_HEADERS)
    return [total] if total else []


def _parse_count(value: str | None) -> int:
    if not value:
        return 0
    digits = re.sub(r"[^0-9-]", "", value)
    try:
        return max(0, int(digits)) if digits not in ("", "-") else 0
    except ValueError:
        return 0


def import_csv(csv_path: Path, year: int | None = None) -> dict:
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        employer_col = _find_column(fieldnames, _EMPLOYER_HEADERS)
        approval_cols = _approval_columns(fieldnames)
        year_col = _find_column(fieldnames, _YEAR_HEADERS)
        if employer_col is None or not approval_cols:
            raise SystemExit(
                f"Could not find employer/approval columns in {csv_path}. "
                f"Headers seen: {fieldnames}"
            )
        totals: dict[str, dict] = {}
        years: set[int] = set()
        for row in reader:
            company = (row.get(employer_col) or "").strip()
            if not company:
                continue
            approvals = sum(_parse_count(row.get(col)) for col in approval_cols)
            if year_col and (row.get(year_col) or "").strip().isdigit():
                years.add(int(row[year_col].strip()))
            key = normalize_company(company)
            entry = totals.setdefault(key, {"company": company, "approvals": 0})
            entry["approvals"] += approvals
    resolved_year = year or (max(years) if years else None)
    source = "USCIS H-1B Employer Data Hub"
    employers = [
        {
            "company": entry["company"],
            "aliases": [],
            "approvals": entry["approvals"],
            "year": resolved_year,
            "source": source,
        }
        for entry in totals.values()
        if entry["approvals"] > 0
    ]
    employers.sort(key=lambda e: (-e["approvals"], e["company"]))
    return {"source": source, "employers": employers}


def carry_over_aliases(dataset: dict, existing_path: Path) -> None:
    """Keeps curated aliases (e.g. Alphabet -> Google) across an import."""
    try:
        existing = json.loads(existing_path.read_text())
    except (OSError, ValueError):
        return
    aliases_by_key: dict[str, list[str]] = {}
    for entry in existing.get("employers", []):
        aliases = entry.get("aliases") or []
        if aliases:
            aliases_by_key[normalize_company(entry.get("company", ""))] = aliases
            for alias in aliases:
                aliases_by_key.setdefault(normalize_company(alias), aliases)
    for entry in dataset["employers"]:
        aliases = aliases_by_key.get(normalize_company(entry["company"]))
        if aliases:
            entry["aliases"] = [
                a for a in aliases if normalize_company(a) != normalize_company(entry["company"])
            ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path, help="USCIS H-1B employer data CSV")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--year", type=int, default=None, help="Fiscal year (default: from CSV)")
    args = parser.parse_args()

    dataset = import_csv(args.csv_path, year=args.year)
    if args.output.exists():
        carry_over_aliases(dataset, args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dataset, indent=2) + "\n")
    print(f"Wrote {len(dataset['employers'])} employers to {args.output}")


if __name__ == "__main__":
    main()
