#!/usr/bin/env python3
"""Import USCIS H-1B Employer Data Hub figures into the sponsorship dataset.

Where to get the data (see docs/stay-score.md for the full walkthrough):
open the USCIS H-1B Employer Data Hub
(https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub),
choose "Crosstab View", filter to the fiscal year you want, then
"Download to Excel" and pick the CSV file type. Then, from ``backend/``:

    python scripts/import_uscis_h1b.py path/to/h1b_data.csv --dry-run
    python scripts/import_uscis_h1b.py path/to/h1b_data.csv

What it does:

- Tolerates the hub's CSV variants: renamed/reordered headers, comma / tab /
  semicolon delimiters, title/preamble rows above the header, UTF-8 or
  Windows-1252 encoding, quoted counts with thousands separators
  ("1,234"), and fiscal-year cells like "2024" or "FY2024".
- Reads initial + continuing approvals AND denials. If a file instead
  carries the finer petition-category columns (new employment, change of
  employer, continuation, ...) those are summed; a single total-approvals
  column is the last resort. Totals are never added on top of their parts.
- Groups rows by employer AND fiscal year (one hub row per city/ZIP), and
  keeps each employer's most recent fiscal year in the file — years are
  never summed together and mislabeled. ``--year 2024`` restricts the import
  to that fiscal year instead.
- Merges name variants ("GOOGLE LLC", "Alphabet Inc.", "Amazon.com, Inc.")
  through the same normalization + curated aliases the app matches with, so
  subsidiaries the dataset already maps to a parent merge into the parent.
- Preserves existing dataset entries the file does not cover (curated seed
  rows stay seed-labeled with no invented counts; earlier USCIS rows keep
  their own source + fiscal year). ``--replace`` drops them instead.
- Reports malformed rows (line number + reason) and skips them; ``--strict``
  aborts without writing if any row is malformed. ``--dry-run`` prints the
  full report and writes nothing.
- Is idempotent: output ordering and formatting are deterministic and carry
  no timestamps, so re-importing the same file produces a byte-identical
  dataset.

Only employers with at least one approval in their kept fiscal year are
imported. Nothing is estimated: every count comes straight from the CSV,
and each record stores its source and fiscal year.
"""

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = BACKEND_DIR / "app" / "data" / "h1b_employers.json"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.sponsorship import normalize_company  # noqa: E402

SOURCE = "USCIS H-1B Employer Data Hub"

_EMPLOYER_HEADERS = (
    "employer petitioner name",
    "petitioner employer name",
    "employer name",
    "petitioner name",
    "employer",
    "petitioner",
    "company name",
    "company",
    "organization name",
)
_YEAR_HEADERS = ("fiscal year", "fiscal yr", "fy", "year")

# Canonical hub columns: initial = new employment + change of employer,
# continuing = extensions/amendments with the same employer.
_COUNT_HEADERS: dict[str, tuple[str, ...]] = {
    "initial_approvals": ("initial approval", "initial approvals", "initial approved"),
    "continuing_approvals": (
        "continuing approval",
        "continuing approvals",
        "continuing approved",
    ),
    "initial_denials": ("initial denial", "initial denials", "initial denied"),
    "continuing_denials": ("continuing denial", "continuing denials", "continuing denied"),
    "total_approvals": (
        "total approvals",
        "total approval",
        "approvals",
        "approval count",
        "approved",
        "total approved",
    ),
    "total_denials": ("total denials", "total denial", "denials", "denial count", "denied"),
}
# Finer petition-category breakdown some hub exports carry instead of (or in
# addition to) initial/continuing. Only used when initial/continuing are
# absent, so categories are never double-counted with their totals.
_CATEGORY_PREFIXES = (
    "new employment",
    "change of employer",
    "new concurrent",
    "continuation",
    "change with same employer",
    "amended",
)
_MISSING_TOKENS = {"", "-", "n/a", "na", "null", "none", "."}
_MAX_HEADER_SCAN_ROWS = 15
_MAX_REPORTED_ERRORS = 20


@dataclass
class ImportReport:
    """What an import did, in numbers a human can sanity-check."""

    rows_read: int = 0
    rows_used: int = 0
    rows_filtered_by_year: int = 0
    rows_superseded_older_year: int = 0
    blank_counts: int = 0
    preamble_rows: int = 0
    employers_imported: int = 0
    employers_preserved: int = 0
    employers_dropped_zero_approvals: int = 0
    name_variants_merged: int = 0
    fiscal_years: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # "line N: reason"
    warnings: list[str] = field(default_factory=list)

    def summary_lines(self) -> list[str]:
        lines = [
            f"Rows read: {self.rows_read} (used {self.rows_used}, "
            f"malformed {len(self.errors)}, "
            f"filtered by --year {self.rows_filtered_by_year}, "
            f"older fiscal year superseded {self.rows_superseded_older_year})",
            f"Employers imported with real counts: {self.employers_imported}",
            f"Existing entries preserved (not in file): {self.employers_preserved}",
            f"Employers dropped (zero approvals): {self.employers_dropped_zero_approvals}",
            f"Name variants merged into another employer: {self.name_variants_merged}",
        ]
        if self.fiscal_years:
            lines.append(
                "Fiscal year(s) in file: " + ", ".join(f"FY{y}" for y in self.fiscal_years)
            )
        if self.preamble_rows:
            lines.append(f"Preamble rows skipped above header: {self.preamble_rows}")
        if self.blank_counts:
            lines.append(f"Blank count cells read as 0: {self.blank_counts}")
        lines += [f"Warning: {w}" for w in self.warnings]
        lines += [f"Row error: {e}" for e in self.errors[:_MAX_REPORTED_ERRORS]]
        if len(self.errors) > _MAX_REPORTED_ERRORS:
            lines.append(f"Row error: ... and {len(self.errors) - _MAX_REPORTED_ERRORS} more")
        return lines


class ImportFileError(ValueError):
    """The file cannot be imported at all (no recognizable header, etc.)."""


def _header_key(header: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", (header or "").lower()).split())


def _find_column(fieldnames: list[str], candidates: tuple[str, ...]) -> str | None:
    by_key = {_header_key(name): name for name in fieldnames if name}
    for candidate in candidates:
        if candidate in by_key:
            return by_key[candidate]
    return None


@dataclass(frozen=True)
class _Columns:
    employer: str
    year: str | None
    # dataset field -> CSV column(s) to sum for it
    counts: dict[str, tuple[str, ...]]


def _resolve_columns(fieldnames: list[str]) -> _Columns | None:
    employer = _find_column(fieldnames, _EMPLOYER_HEADERS)
    if employer is None:
        return None
    found = {
        field_name: _find_column(fieldnames, headers)
        for field_name, headers in _COUNT_HEADERS.items()
    }
    counts: dict[str, tuple[str, ...]] = {}
    if found["initial_approvals"] or found["continuing_approvals"]:
        for field_name in (
            "initial_approvals",
            "continuing_approvals",
            "initial_denials",
            "continuing_denials",
        ):
            column = found[field_name]
            if column:
                counts[field_name] = (column,)
    else:
        # Petition-category breakdown: sum every "<category> approval(s)" /
        # "<category> denial(s)" column; the initial/continuing split is
        # unknown from such a file, so those fields stay null.
        category_approvals, category_denials = [], []
        for name in fieldnames:
            key = _header_key(name)
            if not any(key.startswith(prefix) for prefix in _CATEGORY_PREFIXES):
                continue
            if key.endswith(("approval", "approvals", "approved")):
                category_approvals.append(name)
            elif key.endswith(("denial", "denials", "denied")):
                category_denials.append(name)
        if category_approvals:
            counts["total_approvals"] = tuple(category_approvals)
            if category_denials:
                counts["total_denials"] = tuple(category_denials)
        elif found["total_approvals"]:
            counts["total_approvals"] = (found["total_approvals"],)
            if found["total_denials"]:
                counts["total_denials"] = (found["total_denials"],)
    if not counts:
        return None
    return _Columns(
        employer=employer,
        year=_find_column(fieldnames, _YEAR_HEADERS),
        counts=counts,
    )


def _parse_count(value: str | None) -> int | None:
    """A count cell -> int, or None when the cell is blank/missing.
    Raises ValueError on anything that is present but not a count."""
    text = (value or "").strip()
    if text.lower() in _MISSING_TOKENS:
        return None
    cleaned = text.replace(",", "").replace(" ", "")
    if re.fullmatch(r"\d+", cleaned):
        return int(cleaned)
    if re.fullmatch(r"\d+\.0+", cleaned):  # Excel round-trip: "1234.0"
        return int(float(cleaned))
    raise ValueError(f"not a valid count: {value!r}")


def _parse_year(value: str | None) -> int | None:
    """'2024' / 'FY2024' / 'FY 2024' -> 2024; blank -> None; else ValueError."""
    text = (value or "").strip()
    if not text:
        return None
    match = re.search(r"(19|20)\d{2}", text)
    if not match:
        raise ValueError(f"not a valid fiscal year: {value!r}")
    return int(match.group(0))


def _read_rows(csv_path: Path) -> tuple[list[str], list[list[str]], int]:
    """Decode + split the file; returns (header, data rows, preamble count).

    Hub exports occasionally arrive as tab/semicolon files or with title
    rows above the header (Excel round-trips), so the delimiter is sniffed
    and the first rows are scanned for a recognizable header."""
    raw = csv_path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")  # Excel on Windows
    # Try each plausible delimiter and keep the parse whose early rows
    # contain a recognizable header. (csv.Sniffer alone is fooled by
    # preamble/title rows above a tab- or semicolon-delimited header.)
    rows: list[list[str]] = []
    for delimiter in (",", "\t", ";", "|"):
        candidate = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        if not rows:
            rows = candidate
        for index, row in enumerate(candidate[:_MAX_HEADER_SCAN_ROWS]):
            header = [cell.strip() for cell in row]
            if _resolve_columns(header) is not None:
                return header, candidate[index + 1 :], index
    seen = rows[0] if rows else []
    raise ImportFileError(
        f"Could not find employer/approval columns in {csv_path}. "
        f"First row seen: {seen}. Expected a USCIS H-1B Employer Data Hub "
        "CSV with an employer/petitioner column and approval columns "
        "(e.g. 'Employer (Petitioner) Name', 'Initial Approval', "
        "'Continuing Approval')."
    )


def _existing_alias_map(existing: dict | None) -> dict[str, dict]:
    """Normalized company/alias -> existing dataset entry, so imported name
    variants merge into the canonical employer the app already knows."""
    alias_map: dict[str, dict] = {}
    for entry in (existing or {}).get("employers", []):
        if not isinstance(entry, dict) or not entry.get("company"):
            continue
        for name in [entry["company"], *(entry.get("aliases") or [])]:
            key = normalize_company(str(name))
            if key:
                alias_map.setdefault(key, entry)
    return alias_map


def import_csv(
    csv_path: Path,
    year: int | None = None,
    existing: dict | None = None,
    preserve_existing: bool = True,
) -> tuple[dict, ImportReport]:
    """Parse a USCIS hub CSV into a dataset dict plus a report.

    ``existing`` is the current dataset (for alias merging and preserving
    uncovered entries); ``year`` restricts to one fiscal year. Pure: reads
    the CSV, writes nothing."""
    report = ImportReport()
    header, rows, report.preamble_rows = _read_rows(csv_path)
    columns = _resolve_columns(header)
    assert columns is not None  # _read_rows only returns a resolvable header
    col_index = {name: i for i, name in enumerate(header)}

    def cell(row: list[str], column: str | None) -> str | None:
        if column is None:
            return None
        i = col_index[column]
        return row[i] if i < len(row) else None

    alias_map = _existing_alias_map(existing)
    # (merge key, fiscal year) -> accumulator. The merge key is the canonical
    # existing company when the name resolves through curated aliases, else
    # the normalized petitioner name.
    groups: dict[tuple[str, int | None], dict] = {}
    years_seen: set[int] = set()

    for offset, row in enumerate(rows):
        line = report.preamble_rows + offset + 2  # 1-based, header included
        if not any((c or "").strip() for c in row):
            continue  # blank separator line, not a data row
        report.rows_read += 1
        company = (cell(row, columns.employer) or "").strip()
        if not company:
            report.errors.append(f"line {line}: missing employer name")
            continue
        try:
            row_year = _parse_year(cell(row, columns.year)) if columns.year else None
            counts: dict[str, int] = {}
            for field_name, csv_columns in columns.counts.items():
                total = 0
                for csv_column in csv_columns:
                    value = _parse_count(cell(row, csv_column))
                    if value is None:
                        report.blank_counts += 1
                    else:
                        total += value
                counts[field_name] = total
        except ValueError as exc:
            report.errors.append(f"line {line} ({company}): {exc}")
            continue
        if row_year is not None:
            years_seen.add(row_year)
        if year is not None and row_year is not None and row_year != year:
            report.rows_filtered_by_year += 1
            continue
        effective_year = row_year if row_year is not None else year

        normalized = normalize_company(company)
        if not normalized:
            report.errors.append(f"line {line}: employer name {company!r} has no usable text")
            continue
        canonical = alias_map.get(normalized)
        merge_key = normalize_company(canonical["company"]) if canonical else normalized
        group = groups.setdefault(
            (merge_key, effective_year),
            {"canonical": canonical, "names": Counter(), "counts": Counter(), "rows": 0},
        )
        group["names"][company] += 1
        group["counts"].update(counts)
        group["rows"] += 1
        report.rows_used += 1

    report.fiscal_years = sorted(years_seen)
    if columns.year is None and year is None:
        report.warnings.append(
            "no fiscal-year column and no --year given: records carry no year; "
            "pass --year so the Stay Score can show which year the counts are from"
        )
    if year is not None and columns.year is None:
        report.warnings.append(f"no fiscal-year column: labeling all rows FY{year} per --year")

    # Keep each employer's most recent fiscal year; older years are reported,
    # never summed into it.
    latest: dict[str, tuple[int | None, dict]] = {}
    for (merge_key, group_year), group in groups.items():
        current = latest.get(merge_key)
        if current is None:
            latest[merge_key] = (group_year, group)
        elif (group_year or 0) > (current[0] or 0):
            report.rows_superseded_older_year += current[1]["rows"]
            latest[merge_key] = (group_year, group)
        else:
            report.rows_superseded_older_year += group["rows"]

    employers: list[dict] = []
    imported_keys: set[str] = set()
    for merge_key, (group_year, group) in latest.items():
        counts = group["counts"]
        if "total_approvals" in counts:
            approvals = counts["total_approvals"]
            denials = counts.get("total_denials")
            breakdown = dict.fromkeys(
                (
                    "initial_approvals",
                    "continuing_approvals",
                    "initial_denials",
                    "continuing_denials",
                )
            )
        else:
            approvals = counts.get("initial_approvals", 0) + counts.get("continuing_approvals", 0)
            has_denials = "initial_denials" in counts or "continuing_denials" in counts
            denials = (
                counts.get("initial_denials", 0) + counts.get("continuing_denials", 0)
                if has_denials
                else None
            )
            breakdown = {
                "initial_approvals": counts.get("initial_approvals"),
                "continuing_approvals": counts.get("continuing_approvals"),
                "initial_denials": counts.get("initial_denials"),
                "continuing_denials": counts.get("continuing_denials"),
            }
        if approvals <= 0:
            report.employers_dropped_zero_approvals += 1
            continue
        canonical = group["canonical"]
        if canonical:
            display = canonical["company"]
            aliases = {str(a) for a in (canonical.get("aliases") or []) if str(a).strip()}
        else:
            # Most frequent petitioner spelling; alphabetical tie-break keeps
            # the output deterministic regardless of row order.
            display = sorted(group["names"].items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            aliases = set()
        variants = {name for name in group["names"] if normalize_company(name) != merge_key}
        report.name_variants_merged += len({normalize_company(v) for v in variants})
        aliases |= variants
        aliases = {a for a in aliases if normalize_company(a) != normalize_company(display)}
        employers.append(
            {
                "company": display,
                "aliases": sorted(aliases, key=str.lower),
                "approvals": approvals,
                "denials": denials,
                **breakdown,
                "year": group_year,
                "source": SOURCE,
            }
        )
        imported_keys.add(merge_key)
        # An imported employer also covers its aliases for preservation.
        imported_keys.update(normalize_company(a) for a in aliases)
    report.employers_imported = len(employers)

    if preserve_existing and existing:
        for entry in existing.get("employers", []):
            if not isinstance(entry, dict) or not entry.get("company"):
                continue
            keys = {normalize_company(str(entry["company"]))} | {
                normalize_company(str(a)) for a in (entry.get("aliases") or [])
            }
            if keys & imported_keys:
                continue
            employers.append(_preserved_entry(entry, existing))
            report.employers_preserved += 1

    # Deterministic order (approvals desc, seed-only last, then name) is what
    # makes a re-import byte-identical.
    employers.sort(
        key=lambda e: (e["approvals"] is None, -(e["approvals"] or 0), e["company"].lower())
    )
    dataset = {
        "source": SOURCE if report.employers_imported else (existing or {}).get("source", SOURCE),
        "note": (
            "H-1B employer dataset: real approval/denial counts imported from the "
            "USCIS H-1B Employer Data Hub (source + fiscal year on each record) "
            "merged over the curated seed; entries the import did not cover keep "
            "their previous source and, for seed entries, null counts. A company "
            "match is history, not a promise for a specific posting — always "
            "verify on the posting. See docs/stay-score.md."
        ),
        "employers": employers,
    }
    return dataset, report


def _preserved_entry(entry: dict, existing: dict) -> dict:
    """An uncovered existing entry, carried over in canonical field order."""
    preserved = {
        "company": entry["company"],
        "aliases": sorted(
            {str(a) for a in (entry.get("aliases") or []) if str(a).strip()},
            key=str.lower,
        ),
        "approvals": entry.get("approvals"),
    }
    for field_name in (
        "denials",
        "initial_approvals",
        "continuing_approvals",
        "initial_denials",
        "continuing_denials",
    ):
        if entry.get(field_name) is not None:
            preserved[field_name] = entry[field_name]
    preserved["year"] = entry.get("year")
    preserved["source"] = entry.get("source") or existing.get("source") or "curated seed"
    return preserved


def load_existing(output_path: Path) -> dict | None:
    try:
        data = json.loads(output_path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_dataset(dataset: dict, output_path: Path) -> None:
    """Atomic write: a crashed import never leaves a half-written dataset."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(dataset, indent=2) + "\n")
    tmp_path.replace(output_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import USCIS H-1B Employer Data Hub CSV into the sponsorship dataset. "
        "See docs/stay-score.md for where to download the file."
    )
    parser.add_argument("csv_path", type=Path, help="USCIS H-1B employer data CSV")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="Only import this fiscal year (default: each employer's most "
        "recent year in the file; also labels files with no year column)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the import report and write nothing"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Abort without writing if any row is malformed",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Drop existing entries the file does not cover instead of "
        "preserving them (seed entries included)",
    )
    args = parser.parse_args(argv)

    if not args.csv_path.is_file():
        print(f"error: no such file: {args.csv_path}", file=sys.stderr)
        return 2
    existing = load_existing(args.output)
    try:
        dataset, report = import_csv(
            args.csv_path,
            year=args.year,
            existing=existing,
            preserve_existing=not args.replace,
        )
    except ImportFileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    for line in report.summary_lines():
        print(line)
    if report.errors and args.strict:
        print("error: --strict set and rows were malformed; nothing written", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"Dry run: would write {len(dataset['employers'])} employers to {args.output}")
        return 0
    write_dataset(dataset, args.output)
    print(f"Wrote {len(dataset['employers'])} employers to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
