from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path


_DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "nemo_crew.db"
_JOB_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    idea TEXT NOT NULL,
    state TEXT NOT NULL,
    repo_path TEXT,
    target_url TEXT,
    log TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


class JobState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Job:
    id: str
    kind: str = "new_idea"
    idea: str = ""
    state: JobState = JobState.PENDING
    repo_path: str | None = None
    target_url: str | None = None
    log: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class JobStore:
    def __init__(self, db_path: str | Path | None = None) -> None:
        configured_path = db_path or os.getenv("NEMO_CREW_DB", str(_DEFAULT_DB_PATH))
        self._db_path = str(configured_path)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._busy = False
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute(_JOB_SCHEMA)
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.commit()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _from_row(self, row: sqlite3.Row) -> Job:
        job = self._jobs.get(row["id"])
        values = {
            "id": row["id"],
            "kind": row["kind"],
            "idea": row["idea"],
            "state": JobState(row["state"]),
            "repo_path": row["repo_path"],
            "target_url": row["target_url"],
            "log": row["log"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        if job is None:
            job = Job(**values)
            self._jobs[job.id] = job
        else:
            for field, value in values.items():
                setattr(job, field, value)
        return job

    def is_busy(self) -> bool:
        with self._lock:
            if self._busy:
                return True
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT 1 FROM jobs WHERE state IN (?, ?) LIMIT 1",
                    (JobState.PENDING.value, JobState.RUNNING.value),
                ).fetchone()
            return row is not None

    def start_job(
        self,
        kind: str = "new_idea",
        idea: str = "",
        repo_path: str | None = None,
        target_url: str | None = None,
    ) -> Job:
        with self._lock:
            if self._busy:
                raise RuntimeError("busy")
            with self._connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                active = conn.execute(
                    "SELECT 1 FROM jobs WHERE state IN (?, ?) LIMIT 1",
                    (JobState.PENDING.value, JobState.RUNNING.value),
                ).fetchone()
                if active:
                    conn.rollback()
                    raise RuntimeError("busy")
                now = self._now()
                job = Job(
                    id=f"job_{uuid.uuid4().hex[:10]}",
                    kind=kind,
                    idea=idea,
                    state=JobState.RUNNING,
                    repo_path=repo_path,
                    target_url=target_url,
                    created_at=now,
                    updated_at=now,
                )
                conn.execute(
                    """
                    INSERT INTO jobs
                        (id, kind, idea, state, repo_path, target_url, log, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job.id,
                        job.kind,
                        job.idea,
                        job.state.value,
                        job.repo_path,
                        job.target_url,
                        job.log,
                        job.created_at,
                        job.updated_at,
                    ),
                )
                conn.commit()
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
            job = self.get(job_id)
            if job is None:
                raise KeyError(job_id)
            now = self._now()
            next_repo_path = repo_path if repo_path is not None else job.repo_path
            next_log = log if log is not None else job.log
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE jobs
                    SET state = ?, repo_path = ?, log = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (state.value, next_repo_path, next_log, now, job_id),
                )
                conn.commit()
            job.state = state
            job.repo_path = next_repo_path
            job.log = next_log
            job.updated_at = now
            self._busy = False

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._from_row(row) if row else None
