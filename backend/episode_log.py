from __future__ import annotations

from . import db
from .agents import summarize_decision
from .agents._common import settings
from .jobs import Job, JobState
from .pipeline import PipelineResult


def record_job_result(job: Job) -> None:
    """완료된 잡의 상태와 결정 요약을 DB(에피소드 메모리)에 남긴다.

    요약 LLM 호출이 실패해도(레이트리밋 등) 프로젝트 기록 자체는 남긴다.
    """
    status = "done" if job.state == JobState.DONE else "failed"
    project_id = db.create_project(
        job.idea,
        job.repo_path,
        status,
        target_url=job.target_url or settings.healthcheck_url,
    )
    raw = job.repo_path or job.log or ""
    try:
        summary = summarize_decision(
            f"작업 종류: {job.kind}\n아이디어 또는 버그 신고: {job.idea}\n결과: {status}\n{raw}"
        )
    except Exception as exc:  # noqa: BLE001 — 요약 실패가 결과 기록을 막으면 안 된다
        summary = f"(요약 실패: {exc})"
    db.add_episode(project_id, summary)


def record_pipeline_result(idea: str, result: PipelineResult) -> None:
    """기존 파이프라인 결과를 공통 잡 기록 형식으로 남긴다."""
    job = Job(
        id="pipeline-result",
        kind="new_idea",
        idea=idea,
        state=result.state,
        repo_path=result.repo_path,
        log=result.log,
    )
    record_job_result(job)
