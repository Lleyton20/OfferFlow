#!/usr/bin/env python3
"""Seed the intelligence feed once: Federal Register news + opportunities.

    python scripts/seed_intelligence.py [--per-page 20]

Pulls the newest USCIS/DHS Federal Register documents for the H-1B, F-1,
OPT, CPT, STEM, and visa search terms (deduped on document number, so
re-running only adds what is new) and upserts the curated opportunities
catalog from app/data/opportunities.json. Prints what actually landed —
titles and dates — so a blocked network is visible, never papered over.
"""

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import models  # noqa: E402,F401  (registers every table)
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.services import intelligence_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--per-page", type=int, default=20, help="documents per search term (default 20)"
    )
    args = parser.parse_args()

    # Migrations own the schema in production; create_all is the local-dev
    # convenience used by main.py, so a fresh checkout can seed directly.
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        stats = intelligence_service.refresh_news(db, per_page=args.per_page)
        print(
            f"Federal Register: fetched={stats.fetched} added={stats.added} "
            f"updated={stats.updated} skipped={stats.skipped} errors={stats.errors}"
        )
        seeded = intelligence_service.seed_opportunities(db)
        print(f"Opportunities: {seeded}")
        print("\nNewest news items:")
        for item in intelligence_service.list_news(db, limit=15):
            print(
                f"- {item.published_at.date()} [{item.category}] {item.title} ({item.external_id})"
            )
    return 1 if stats.errors and stats.added == 0 and stats.updated == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
