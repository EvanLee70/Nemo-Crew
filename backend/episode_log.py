from __future__ import annotations

from . import db
from .agents import summarize_decision
from .jobs import JobState
from .pipeline import PipelineResult


def record_pipeline_result(idea: str, result: PipelineResult) -> None:
    """빌드/QA가 끝날 때마다 프로젝트 상태와 결정 요약을 DB(에피소드 메모리)에 남긴다.

    요약 LLM 호출이 실패해도(레이트리밋 등) 프로젝트 기록 자체는 남긴다.
    """
    status = "done" if result.state == JobState.DONE else "failed"
    project_id = db.create_project(idea, result.repo_path, status)
    raw = result.repo_path or result.log or ""
    try:
        summary = summarize_decision(f"아이디어: {idea}\n결과: {status}\n{raw}")
    except Exception as exc:  # noqa: BLE001 — 요약 실패가 결과 기록을 막으면 안 된다
        summary = f"(요약 실패: {exc})"
    db.add_episode(project_id, summary)
