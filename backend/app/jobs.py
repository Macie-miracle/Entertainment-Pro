"""The job queue lives in the database: one system to run and back up, and jobs survive restarts."""

import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import new_session
from .models import Job, UsageEvent, User, now


class Canceled(Exception):
    pass


class LimitError(Exception):
    """A usage limit the user has reached."""


def month_start() -> datetime:
    return now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def cloud_spend(db: Session, user_id: str) -> float:
    """This month's recorded cost."""
    return db.scalar(
        select(func.coalesce(func.sum(UsageEvent.cost_usd), 0.0)).where(
            UsageEvent.user_id == user_id, UsageEvent.created_at >= month_start()
        )
    )


def enqueue(db: Session, user: User, job: Job) -> Job:
    # Locks the user row so two requests at once can't both slip under the limits.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    active = select(func.count(), func.coalesce(func.sum(Job.estimated_cost_usd), 0.0)).where(
        Job.user_id == user.id, Job.status.in_(("queued", "running"))
    )
    count, reserved = db.execute(active).one()
    if count >= get_settings().max_active_jobs:
        raise LimitError("You have too many jobs in progress. Wait for some to finish.")
    if job.estimated_cost_usd > 0:
        left = user.cloud_budget_usd - cloud_spend(db, user.id) - reserved
        if job.estimated_cost_usd > left:
            raise LimitError(
                f"This would cost about ${job.estimated_cost_usd:.2f} and ${max(left, 0):.2f} is left of your "
                f"monthly cloud limit. Raise the limit in Settings or use a voice on this server."
            )
    db.add(job)
    db.commit()
    return job


def claim(db: Session) -> Job | None:
    """Take the oldest job that is ready, or one whose worker stopped responding."""
    stale = now() - timedelta(seconds=get_settings().job_stale_seconds)
    ready = or_(
        (Job.status == "queued") & (Job.run_after <= now()),
        (Job.status == "running") & (Job.heartbeat_at < stale),
    )
    job = db.scalar(select(Job).where(ready).order_by(Job.created_at).limit(1).with_for_update(skip_locked=True))
    if job is None:
        db.rollback()
        return None
    seen = (job.status, job.attempts)
    # The conditions repeat because SQLite ignores row locks.
    won = db.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == seen[0], Job.attempts == seen[1])
        .values(status="running", attempts=seen[1] + 1, heartbeat_at=now(), started_at=job.started_at or now())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if won.rowcount == 0:
        return None
    db.refresh(job)
    if job.attempts > get_settings().job_max_attempts:
        finish(db, job, "failed", error="The worker stopped several times while running this job.")
        return None
    return job


def finish(db: Session, job: Job, status: str, *, result: dict | None = None, error: str | None = None) -> bool:
    """False when another worker has taken the job over, in which case nothing changes."""
    done = db.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
        .values(
            status=status, result=result, error=error, finished_at=now(),
            progress=1.0 if status == "succeeded" else Job.progress,
            stage={"succeeded": "Done", "failed": "Failed", "canceled": "Canceled"}[status],
        )
        .execution_options(synchronize_session=False)
    )  # fmt: skip
    if done.rowcount == 0:
        db.rollback()
        return False
    db.commit()
    return True


def retry_later(db: Session, job: Job, message: str) -> None:
    db.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == "running", Job.attempts == job.attempts)
        .values(status="queued", stage=f"Trying again soon. {message}"[:120],
                run_after=now() + timedelta(seconds=10 * 3 ** (job.attempts - 1)))
        .execution_options(synchronize_session=False)
    )  # fmt: skip
    db.commit()


class JobContext:
    """What a running job uses to report progress, notice cancellation and record spending."""

    def __init__(self, db: Session, job: Job):
        self.db = db
        self.job = job
        self.workdir: Path = get_settings().work_root / job.id
        self.workdir.mkdir(parents=True, exist_ok=True)

    def progress(self, value: float, stage: str) -> None:
        still_ours = self.db.execute(
            update(Job)
            .where(Job.id == self.job.id, Job.attempts == self.job.attempts, Job.status == "running",
                   Job.cancel_requested.is_(False))
            .values(progress=min(value, 0.99), stage=stage, heartbeat_at=now())
            .execution_options(synchronize_session=False)
        )  # fmt: skip
        self.db.commit()
        if still_ours.rowcount == 0:
            raise Canceled

    def usage(self, provider: str, *, characters: int = 0, audio_seconds: float = 0, cost: float = 0) -> None:
        """Saved straight away: a provider charges for finished work even if the job fails later."""
        self.db.add(UsageEvent(
            user_id=self.job.user_id, job_id=self.job.id, kind=self.job.type, provider=provider,
            characters=characters, audio_seconds=audio_seconds, cost_usd=cost,
        ))  # fmt: skip
        self.db.commit()

    @contextmanager
    def heartbeat(self):
        """Keeps the job claimed during long single steps, such as one large upload to a provider."""
        stop = threading.Event()

        def beat():
            while not stop.wait(get_settings().job_stale_seconds / 4):
                with new_session() as db:
                    db.execute(
                        update(Job)
                        .where(Job.id == self.job.id, Job.attempts == self.job.attempts, Job.status == "running")
                        .values(heartbeat_at=now())
                    )
                    db.commit()

        t = threading.Thread(target=beat, daemon=True)
        t.start()
        try:
            yield
        finally:
            stop.set()
            t.join()
