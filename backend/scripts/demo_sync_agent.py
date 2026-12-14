"""One-command demo of automatic application sync + the in-app agent.

Runs against a throwaway SQLite database with synthetic data — no account,
no API key, no network. From backend/:

    python scripts/demo_sync_agent.py
"""

import os
import sys
import tempfile
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.user import User
from app.services import agent_service, sync_service
from app.services.email_parser import parse_email
from app.services.sync_service import SyncEventData


def main() -> None:
    tmp = tempfile.mkdtemp(prefix="offerflow-demo-")
    engine = create_engine(f"sqlite:///{tmp}/demo.db")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    user = User(email="demo@example.com", hashed_password="x", full_name="Demo Student")
    db.add(user)
    db.commit()

    print("== 1. CSV import (spreadsheet -> board, deduped) ==")
    csv_text = (
        "Company,Role,Status,Date Applied\n"
        "Stripe,Software Engineering Intern,Applied,2026-12-01\n"
        "Datadog,Software Engineering Intern,Applied,2026-12-03\n"
    )
    result = sync_service.import_csv(db, user.id, csv_text)
    print(" import:", result.summary)
    again = sync_service.import_csv(db, user.id, csv_text)
    print(" re-import same file:", again.summary, "(idempotent — no duplicates)")

    print("\n== 2. Paste a recruiting email -> status syncs itself ==")
    deadline = (date.today() + timedelta(days=5)).isoformat()
    subject = "Next steps: your Stripe application"
    body = (
        "Hi Demo,\n\nThank you for applying to Stripe for the Software Engineering "
        "Intern position. We would like to invite you to complete an online "
        f"assessment. Please complete it by {deadline}.\n\n— Stripe Recruiting"
    )
    parsed = parse_email(subject, body, sender="recruiting@stripe.com")
    print(
        f" parsed: type={parsed.event_type} company={parsed.company} "
        f"role={parsed.role} status={parsed.status} deadline={parsed.deadline} "
        f"confidence={parsed.confidence}"
    )
    applied = sync_service.apply_sync_event(
        db,
        user.id,
        SyncEventData(
            company=parsed.company,
            role=parsed.role,
            status=parsed.status,
            event_type=parsed.event_type,
            source="email-paste",
            deadline=parsed.deadline,
            idempotency_key="demo-stripe-oa",
        ),
    )
    print(f" sync outcome: {applied.outcome} — {applied.detail}")

    print("\n== 3. A stale event cannot drag the pipeline backwards ==")
    stale = sync_service.apply_sync_event(
        db,
        user.id,
        SyncEventData(
            company="Stripe",
            role="Software Engineering Intern",
            status="Applied",
            source="api",
            idempotency_key="demo-stale",
        ),
    )
    print(f" sync outcome: {stale.outcome} — {stale.detail}")

    print("\n== 4. Ask the in-app agent (deterministic, no API key) ==")
    for question in [
        "Summarize my pipeline",
        "What deadlines do I have in the next 14 days?",
        "What should I do next?",
        "What is the status of my Google application?",
    ]:
        reply = agent_service.get_reply(db, user.id, question)
        print(f"\n Q: {question}\n A [{reply['mode']}]: {reply['content']}")


if __name__ == "__main__":
    main()
