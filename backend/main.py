from __future__ import annotations

import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agents._common import settings
from .jobs import JobState, JobStore
from .pipeline import run_pipeline
from .scheduler import start_scheduler, stop_scheduler

store = JobStore(settings.db_path)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title="Nemo-Crew", lifespan=_lifespan)
app.mount("/web", StaticFiles(directory=str(Path(__file__).resolve().parent.parent / "web"), html=True), name="web")


class IdeaRequest(BaseModel):
    text: str


class ChatRequest(BaseModel):
    text: str


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9가-힣]+", "-", text).strip("-").lower()
    return slug[:40] or "idea"


def _run_job(job_id: str, idea: str) -> None:
    slug = _slugify(idea)

    def plan_fn(text: str) -> str:
        from .agents import plan_idea

        return plan_idea(text)

    def build_fn(spec: str, previous_log: str) -> str:
        from .agents import build_app

        return build_app(spec, previous_log, slug, project_id=job_id)

    def verify_fn(repo_path: str) -> tuple[bool, str]:
        from .agents import verify_app

        return verify_app(repo_path)

    try:
        result = run_pipeline(idea, plan_fn, build_fn, verify_fn)
    except Exception as exc:  # noqa: BLE001 — LLM/네트워크 오류를 잡아 job을 failed로 남긴다
        store.finish_job(job_id, JobState.FAILED, log=f"오류: {exc}")
        from .episode_log import record_job_result

        job = store.get(job_id)
        if job is not None:
            record_job_result(job)
        return
    store.finish_job(job_id, result.state, result.repo_path, result.log)

    from .episode_log import record_job_result

    job = store.get(job_id)
    if job is not None:
        record_job_result(job)
    if result.state == JobState.DONE and result.repo_path:
        from .agents import polish_readme
        from .agents.builder import _git_commit_all

        try:
            polish_readme(result.repo_path)
            _git_commit_all(Path(result.repo_path))
        except Exception:  # noqa: BLE001 — 마케팅 후처리 실패가 빌드 성공 자체를 무효화하면 안 된다
            pass


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "nemo-crew"}


@app.post("/api/idea")
def submit_idea(payload: IdeaRequest) -> dict:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="아이디어가 비어 있습니다.")
    try:
        job = store.start_job(kind="new_idea", idea=text)
    except RuntimeError:
        return {"state": "busy", "message": "이미 처리 중인 작업이 있습니다. 끝나면 다시 시도해 주세요."}
    threading.Thread(target=_run_job, args=(job.id, text), daemon=True).start()
    return {"job_id": job.id, "state": job.state.value}


@app.get("/api/status/{job_id}")
def get_status(job_id: str) -> dict:
    job = store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job을 찾을 수 없습니다.")
    return {"state": job.state.value, "repo_path": job.repo_path, "log": job.log}


@app.post("/api/chat")
def chat(payload: ChatRequest) -> dict:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="메시지가 비어 있습니다.")
    from . import orchestrator

    return orchestrator.route_message(text)
