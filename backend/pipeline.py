from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .jobs import JobState

MAX_ATTEMPTS = 3


@dataclass
class PipelineResult:
    state: JobState
    repo_path: str | None = None
    log: str | None = None


def run_pipeline(
    idea: str,
    plan_fn: Callable[[str], str],
    build_fn: Callable[[str, str], str],
    verify_fn: Callable[[str], tuple[bool, str]],
) -> PipelineResult:
    spec = plan_fn(idea)
    log = ""
    repo_path = ""
    for _attempt in range(1, MAX_ATTEMPTS + 1):
        repo_path = build_fn(spec, log)
        ok, log = verify_fn(repo_path)
        if ok:
            return PipelineResult(state=JobState.DONE, repo_path=repo_path)
    return PipelineResult(state=JobState.FAILED, log=log)
