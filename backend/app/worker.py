"""Runs queued jobs: python -m app.worker. Start several to work in parallel."""

import logging
import shutil
import signal
import threading

from .audio import AudioError
from .config import get_settings
from .db import new_session
from .engines.base import EngineError
from .jobs import Canceled, JobContext, claim, finish, retry_later
from .models import Job
from .services.runners import RUNNERS

log = logging.getLogger("worker")


def run_one() -> bool:
    """Run the next job. False when the queue is empty."""
    with new_session() as db:
        job = claim(db)
        if job is None:
            return False
        # Detached, so a rollback can't reload it with the state of a worker that has since taken it over.
        db.expunge(job)
        ctx = JobContext(db, job)
        log.info("job %s (%s) attempt %d", job.id, job.type, job.attempts)
        keep_workdir = False
        try:
            result = RUNNERS[job.type](ctx)
            finish(db, job, "succeeded", result=result)
        except Canceled:
            db.rollback()
            finish(db, job, "canceled")
        except EngineError as e:
            db.rollback()
            if e.retryable and job.attempts < get_settings().job_max_attempts:
                keep_workdir = True
                retry_later(db, job, str(e))
            else:
                finish(db, job, "failed", error=str(e))
        except AudioError as e:
            db.rollback()
            finish(db, job, "failed", error=str(e))
        except Exception:
            log.exception("job %s crashed", job.id)
            db.rollback()
            finish(db, job, "failed", error="Something went wrong on the server. The details are in its log.")
        still_there = db.get(Job, job.id, populate_existing=True)
        # Another worker may have taken this job over, and would be using the same folder.
        if not keep_workdir and (still_there is None or still_there.status not in ("queued", "running")):
            shutil.rmtree(ctx.workdir, ignore_errors=True)
        return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    log.info("ready")
    while not stop.is_set():
        try:
            busy = run_one()
        except Exception:
            log.exception("queue error")
            busy = False
        if not busy:
            stop.wait(0.5)


if __name__ == "__main__":
    main()
