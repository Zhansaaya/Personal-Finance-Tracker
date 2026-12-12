"""Background scheduler for recurring transactions.

Runs ``process_due`` every RECURRING_WORKER_INTERVAL_SECONDS (default 15 minutes) and
discards abandoned import previews once an hour. Safe to run alongside manual
processing or several worker replicas: rules are locked with SKIP LOCKED and every
occurrence is claimed through a unique constraint.
"""

from __future__ import annotations

import logging
import signal
import time

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.imports import purge_stale_previews
from app.services.recurring import process_due

logger = logging.getLogger("app.worker")
_running = True


def _stop(*_: object) -> None:
    global _running
    _running = False


def run_once() -> dict[str, int]:
    db = get_sessionmaker()()
    try:
        result = process_due(db)
        db.commit()
        return result
    except Exception:
        db.rollback()
        logger.exception("Recurring processing failed")
        return {"generated": 0, "rules_processed": 0}
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    interval = get_settings().recurring_worker_interval_seconds
    last_purge = 0.0
    logger.info("Recurring worker started (interval %ss)", interval)
    while _running:
        run_once()
        if time.monotonic() - last_purge > 3600:
            db = get_sessionmaker()()
            try:
                purge_stale_previews(db)
                db.commit()
                last_purge = time.monotonic()
            finally:
                db.close()
        slept = 0
        while _running and slept < interval:
            time.sleep(1)
            slept += 1
    logger.info("Recurring worker stopped")


if __name__ == "__main__":
    main()
