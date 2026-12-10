"""Background runs that clients can reconnect to (in memory, per instance)."""
import logging
import os
import threading
import time
import uuid

log = logging.getLogger(__name__)

MAX_PENDING = int(os.environ.get("JOB_MAX_PENDING", "5"))
KEEP_SECONDS = 1800
# One active run per instance: llm.py's token counters are process-wide.
_slots = threading.BoundedSemaphore(max(1, int(os.environ.get("JOB_MAX_ACTIVE", "1"))))
_jobs = {}
_lock = threading.Lock()


class Job:
    def __init__(self, owner):
        self.id = uuid.uuid4().hex[:16]
        self.owner = owner or ""
        self.events = []
        self.done = False
        self.finished = None
        self.cond = threading.Condition()

    def push(self, event, data):
        with self.cond:
            self.events.append((event, data))
            self.cond.notify_all()

    def finish(self):
        with self.cond:
            self.done = True
            self.finished = time.time()
            self.cond.notify_all()

    def wait_from(self, index, timeout=10.0):
        """Return (events[index:], done); blocks up to `timeout` when nothing is new."""
        with self.cond:
            if index >= len(self.events) and not self.done:
                self.cond.wait(timeout)
            return list(self.events[index:]), self.done


def _purge(now):
    stale = [j for j, job in _jobs.items() if job.done and job.finished and now - job.finished > KEEP_SECONDS]
    for j in stale:
        del _jobs[j]


def create(owner):
    """A new Job, or None when too many runs are pending."""
    with _lock:
        _purge(time.time())
        if sum(1 for j in _jobs.values() if not j.done) >= MAX_PENDING:
            return None
        job = Job(owner)
        _jobs[job.id] = job
        return job


def get(job_id, owner):
    job = _jobs.get(job_id)
    return job if job is not None and job.owner == (owner or "") else None


def discard(job):
    with _lock:
        _jobs.pop(job.id, None)
    job.finish()


def start(job, produce):
    """Run `produce()` (an iterator of (event, data)) in a worker thread."""

    def worker():
        try:
            with _slots:
                for event, data in produce():
                    job.push(event, data)
        except Exception as exc:
            log.error("Job %s failed: %s", job.id, exc, exc_info=True)
            job.push("error", {"message": "An error occurred during research. Please try again in a moment."})
        finally:
            job.finish()

    threading.Thread(target=worker, daemon=True).start()