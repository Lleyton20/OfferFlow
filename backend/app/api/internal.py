"""Endpoints for scheduled jobs (see .github/workflows/scheduled-jobs.yml).

Protected by a shared secret rather than a user session. When CRON_SECRET isn't set
they're disabled entirely, so a fresh deployment never exposes them by accident.
"""

import hmac
import os
from dataclasses import asdict

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import demo_service, gmail_service, job_service, whatsapp_service

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


def require_cron_secret(x_cron_secret: str | None = Header(default=None)) -> None:
    expected = os.getenv("CRON_SECRET")
    if not expected:
        raise HTTPException(status_code=503, detail="Scheduled jobs are not configured")
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, expected):
        raise HTTPException(status_code=401, detail="Invalid cron secret")


@router.post("/jobs/refresh", dependencies=[Depends(require_cron_secret)])
def refresh_jobs(db: Session = Depends(get_db)):
    result = asdict(job_service.refresh_jobs(db))
    result["demo_accounts_purged"] = demo_service.purge_expired_demos(db)
    return result


@router.post("/digests/send", dependencies=[Depends(require_cron_secret)])
def send_digests(db: Session = Depends(get_db)):
    app_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
    return asdict(job_service.send_digests(db, app_url))


@router.post("/whatsapp/digests", dependencies=[Depends(require_cron_secret)])
def send_whatsapp_digests(db: Session = Depends(get_db)):
    """Daily WhatsApp digest for verified opt-ins (docs/whatsapp-live.md).

    A no-op summary when the Meta credentials are not configured, so the
    schedule can be enabled before the Meta app setup exists.
    """
    app_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
    return whatsapp_service.send_daily_digests(db, app_url)


@router.post("/whatsapp/flow-alerts", dependencies=[Depends(require_cron_secret)])
def send_whatsapp_flow_alerts(db: Session = Depends(get_db)):
    """WhatsApp nudge when a verified user's Flow approval queue fills."""
    app_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
    return whatsapp_service.send_flow_alerts(db, app_url)


@router.post("/gmail/sync", dependencies=[Depends(require_cron_secret)])
def sync_gmail(db: Session = Depends(get_db)):
    """Sync every connected Gmail account (docs/gmail-sync.md).

    A no-op summary when the connector is not configured, so the schedule
    can be enabled before the Google Cloud setup exists. Per-user failures
    are isolated and counted, never raised.
    """
    return asdict(gmail_service.sync_all_connections(db))
