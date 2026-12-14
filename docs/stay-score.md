# Stay Score & H-1B sponsorship data

Stay Score answers "will this company sponsor me?" with one honest number,
from `GET /stay-score?company=...` (public, no auth, rate-limited per IP)
and the search box on the landing page. This doc covers where the numbers
come from, how to refresh them with real USCIS data, and what the score
does and does not claim.

## The dataset

`backend/app/data/h1b_employers.json` is the employer dataset behind both
Stay Score and the sponsorship badges on Discover. Each record carries its
own `source` and fiscal `year`, so records of different vintages can sit
side by side without pretending to be the same data:

- **Curated seed** — 61 major employers known to sponsor H-1B visas.
  `approvals` is `null` (unknown, not zero) and the source says
  `curated seed — verify on posting`. Seed records score a flat base of
  70/100, labeled as curated in the API (`data_kind: "curated_seed"`) and
  in the UI. No approval numbers are invented for them.
- **USCIS import** — real approval/denial counts from the USCIS H-1B
  Employer Data Hub, with the fiscal year and the initial/continuing split
  stored per record (`data_kind: "uscis"`).

A company that is in neither gets **no score** (`stay_score: null`).
Absence from the dataset is not evidence a company never sponsors.

## Downloading real USCIS data

The source is the **USCIS H-1B Employer Data Hub**:
<https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub>

It publishes first decisions on H-1B petitions by employer and fiscal year
(initial and continuing employment, approvals and denials). To download a
complete file:

1. Open the hub and click **Crosstab View**.
2. Select your filters — pick the fiscal year you want (the most recent
   complete year is the sensible default; a partial current year understates
   counts).
3. Click **Download to Excel** and choose the **CSV** file type.
4. Save the file somewhere outside the repo. Do not commit the raw download;
   only the imported `h1b_employers.json` belongs in git.

## Running the import

From `backend/`:

```bash
# 1. Dry run first: full report, writes nothing.
python scripts/import_uscis_h1b.py ~/Downloads/h1b_data.csv --dry-run

# 2. Real import into app/data/h1b_employers.json.
python scripts/import_uscis_h1b.py ~/Downloads/h1b_data.csv
```

Options:

- `--year 2024` — import only that fiscal year (and label files that have
  no year column). Without it, each employer keeps its **most recent**
  fiscal year in the file; years are never summed together.
- `--dry-run` — print the report (rows read/used/malformed, employers
  imported/preserved/dropped, name variants merged, fiscal years seen) and
  write nothing.
- `--strict` — abort without writing if any row is malformed. Without it,
  malformed rows are reported with line numbers and skipped.
- `--replace` — drop existing entries the file does not cover. By default
  they are **preserved**: seed employers missing from the file stay
  seed-labeled, and earlier USCIS records keep their own source + year.
- `--output PATH` — write somewhere else (used by tests).

The import is **idempotent**: deterministic ordering, no timestamps.
Re-running it on the same file produces a byte-identical dataset, so a
refresh diff shows exactly what changed. Restart/redeploy the backend
after importing — the dataset is loaded once at startup.

### What the importer tolerates

The hub's exports have changed shape over the years, so the importer
handles: renamed/reordered headers (`Employer (Petitioner) Name`,
`Employer Name`, `Petitioner Name`, ...), comma/tab/semicolon delimiters,
title rows above the header, UTF-8 or Windows-1252 encoding, quoted counts
with thousands separators (`"1,234"`), fiscal-year cells like `FY2024`, and
three count layouts — initial + continuing approvals/denials (canonical),
the finer petition-category columns (new employment, change of employer,
continuation, ...), or a single total-approvals column. Totals are never
added on top of their parts.

Employer names are merged through the same normalization the app matches
postings with (case, punctuation, corporate suffixes like LLC/Inc./Corp.)
plus the dataset's curated aliases, so `GOOGLE LLC` and `Alphabet Inc.`
rows merge into the canonical `Google` record, and `Amazon.com, Inc.`
resolves to `Amazon`. Only employers with at least one approval in their
kept fiscal year are imported.

## How the score is calculated

- **Unknown company:** `null`. We do not guess.
- **Seed-only:** flat base **70**.
- **Real counts:** log-scaled base `40 + 15 * log10(approvals)`, capped at
  95 — 0–1 approvals floor at 40, 10 → 55, 100 → 70, 1,000 → 85. The API
  and UI show the counts behind it, e.g. "1,234 approvals in FY2024 ·
  USCIS H-1B Employer Data Hub", with denials and the initial/continuing
  split for context. **Denials are not part of the formula** — the base
  measures demonstrated sponsorship volume, and the methodology text in
  every response says so.
- **Postings adjustment:** the company's active postings on OfferFlow (up
  to 500 most recent) are classified by sponsorship wording; the score
  moves by `round(20 * (friendly - excluded) / classified)`, bounded to
  ±20, final score clamped to 0–100. Silent postings dilute the adjustment
  toward zero.

## Caveats (also shown in the product)

- History is not a guarantee — verify sponsorship on the posting. Not
  legal advice.
- Counts are USCIS **first decisions** on petitions, by petitioner legal
  name. Subsidiaries file under their own names; alias merging covers the
  known ones, not every corporate family tree.
- A fiscal year runs Oct 1–Sep 30. A partial current year understates
  volume; prefer the most recent complete year.
- H-1B history speaks to sponsorship after graduation. For an internship,
  what matters is whether the posting accepts F-1 students on CPT (or OPT
  after graduation) — silence on sponsorship is not an exclusion.
