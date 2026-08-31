from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from enum import Enum


class JobState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Job:
    id: str
    state: JobState = JobState.PENDING
    repo_path: str | None = None
    log: str | None = None


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._busy = False

    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def start_job(self) -> Job:
        with self._lock:
            if self._busy:
                raise RuntimeError("busy")
            job = Job(id=f"job_{uuid.uuid4().hex[:10]}", state=JobState.RUNNING)
            self._jobs[job.id] = job
            self._busy = True
            return job

    def finish_job(
        self,
        job_id: str,
        state: JobState,
        repo_path: str | None = None,
        log: str | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.state = state
            job.repo_path = repo_path
            job.log = log
            self._busy = False

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)
