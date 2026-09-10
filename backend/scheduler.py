from __future__ import annotations

import threading

from apscheduler.schedulers.background import BackgroundScheduler

from . import db
from .agents import healthcheck
from .agents._common import settings

HEALTHCHECK_INTERVAL_MINUTES = 30
_scheduler: BackgroundScheduler | None = None
_scheduler_lock = threading.Lock()


def _healthcheck_job() -> None:
    """완료된 프로젝트들의 헬스체크를 주기 실행해 에피소드로 남긴다."""
    for project in db.list_projects():
        if project["status"] != "done" or not project.get("repo_path"):
            continue
        target_url = project.get("target_url") or settings.healthcheck_url
        ok, detail = healthcheck(target_url)
        db.add_episode(project["id"], f"헬스체크: {'정상' if ok else '실패'} ({detail})")


def _bug_followup_job() -> None:
    """failed 상태로 남은 프로젝트를 팔로우업 대상으로 에피소드에 표시한다."""
    for project in db.list_projects():
        if project["status"] == "failed":
            db.add_episode(project["id"], "팔로우업 필요: 이전 시도가 failed 상태로 남아있음")


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    with _scheduler_lock:
        if _scheduler is not None and _scheduler.running:
            return _scheduler
        _scheduler = BackgroundScheduler()
        _scheduler.add_job(
            _healthcheck_job,
            "interval",
            minutes=HEALTHCHECK_INTERVAL_MINUTES,
            id="healthcheck",
        )
        _scheduler.add_job(
            _bug_followup_job,
            "interval",
            minutes=HEALTHCHECK_INTERVAL_MINUTES,
            id="bug_followup",
        )
        _scheduler.start()
        return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    with _scheduler_lock:
        if _scheduler is None:
            return
        if _scheduler.running:
            _scheduler.shutdown(wait=False)
        _scheduler = None
