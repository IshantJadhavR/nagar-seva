"""Background loop started by main.py: sends queued email/SMS every few seconds and runs the escalation scan hourly."""
import asyncio
import logging
import time

from . import config
from .database import SessionLocal
from .services.escalation import run_escalation
from .services.notify import dispatch_pending

log = logging.getLogger("nagarseva.jobs")
_last_scan = 0.0


def tick() -> None:
    """One round of background work. Safe to call from tests or a cron job; it never raises."""
    global _last_scan
    db = SessionLocal()
    try:
        if config.ESCALATION_CHECK_MINUTES > 0 and time.time() - _last_scan >= config.ESCALATION_CHECK_MINUTES * 60:
            _last_scan = time.time()
            n = run_escalation(db)
            if n:
                log.info("escalated %s overdue complaint(s)", n)
        dispatch_pending(db)
    except Exception:
        log.exception("background job failed")
        db.rollback()
    finally:
        db.close()


async def loop() -> None:
    while True:
        await asyncio.to_thread(tick)
        await asyncio.sleep(config.NOTIFY_POLL_SECONDS)
