# 아이디어→기획→생산 핵심 고리 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 아이디어 텍스트(웹폼 또는 텔레그램)를 받아 기획자→엔지니어→QA 크루가 실제로 동작하는 작은 앱을 새 git 저장소로 만들어내는 서비스를 VM에 배포한다.

**Architecture:** FastAPI 서버(`backend/main.py`)가 `POST /api/idea`로 job을 받아 백그라운드 스레드에서 `pipeline.run_pipeline()`을 돌린다. `run_pipeline`은 순수 파이썬 재시도 루프(최대 3회)로 기획→생산→검증 세 함수를 호출한다 — crewAI의 `Flow` 클래스 대신 평범한 파이썬 제어 흐름을 쓴다(테스트하기 쉽고, 이 규모엔 Flow가 과하다). 세 함수(`plan_idea`/`build_app`/`verify_app`)는 각각 crewAI `Agent`+`Task`+`Crew`로 실제 LLM 작업을 한다.

**Tech Stack:** Python 3.11+, FastAPI, uvicorn, crewai, crewai-tools, pytest, httpx(테스트용), requests(텔레그램 봇용)

## Global Constraints

- 저장소: `C:\Users\seulj\mygithub\Nemo-Crew` (이미 git init 되어 있고 스펙 문서가 첫 커밋으로 들어가 있음)
- 인코딩: UTF-8 (BOM 없음, 파이썬 소스 기본)
- 파이썬은 venv 안에서만 작업한다 (`py -3 -m venv .venv` 로컬 / `python3 -m venv .venv` VM)
- VM 배포는 mydh를 쓴다 (systemd 모드) — Nemo-Glance를 배포했던 것과 같은 절차
- LLM은 OpenAI (`OPENAI_API_KEY` 환경변수), 기본 모델은 `gpt-4o-mini` (비용 통제, `CREW_MODEL` 환경변수로 바꿀 수 있게)
- QA 실패 시 엔지니어에게 되돌리는 재시도는 **정확히 최대 3회** — 그 이상 자동 재시도 없음
- 동시 처리는 1건뿐 — 처리 중일 때 새 요청은 큐에 넣지 않고 즉시 "처리 중" 응답

---

### Task 1: 프로젝트 뼈대 + JobStore

**Files:**
- Create: `requirements.txt`
- Create: `requirements-dev.txt`
- Create: `.env.example`
- Create: `.gitignore`
- Create: `backend/__init__.py`
- Create: `backend/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Produces: `JobState`(Enum: `PENDING`/`RUNNING`/`DONE`/`FAILED`), `Job`(dataclass: `id: str, state: JobState, repo_path: str | None, log: str | None`), `JobStore` 클래스 — `start_job() -> Job`(바쁘면 `RuntimeError` 발생), `is_busy() -> bool`, `finish_job(job_id: str, state: JobState, repo_path: str | None = None, log: str | None = None) -> None`, `get(job_id: str) -> Job | None`

- [ ] **Step 1: venv 만들고 뼈대 파일 작성**

```bash
cd "C:\Users\seulj\mygithub\Nemo-Crew"
py -3 -m venv .venv
```

`requirements.txt`:
```
fastapi
uvicorn[standard]
pydantic
crewai
crewai-tools
python-dotenv
requests
```

`requirements-dev.txt`:
```
pytest
httpx
```

`.env.example`:
```
OPENAI_API_KEY=
CREW_MODEL=gpt-4o-mini
PRODUCTS_DIR=./products
TELEGRAM_BOT_TOKEN=
NEMO_CREW_API=http://127.0.0.1:8000
```

`.gitignore`:
```
.venv/
__pycache__/
*.pyc
.env
products/
```

`backend/__init__.py`: (빈 파일)

- [ ] **Step 2: 실패하는 테스트 작성**

`tests/test_jobs.py`:
```python
import pytest

from backend.jobs import JobState, JobStore


def test_start_job_returns_running_job():
    store = JobStore()
    job = store.start_job()
    assert job.state == JobState.RUNNING
    assert store.get(job.id) is job


def test_start_job_raises_when_busy():
    store = JobStore()
    store.start_job()
    with pytest.raises(RuntimeError):
        store.start_job()


def test_finish_job_updates_state_and_clears_busy():
    store = JobStore()
    job = store.start_job()
    store.finish_job(job.id, JobState.DONE, repo_path="/srv/apps/x", log="ok")
    finished = store.get(job.id)
    assert finished.state == JobState.DONE
    assert finished.repo_path == "/srv/apps/x"
    assert store.is_busy() is False


def test_get_unknown_job_returns_none():
    store = JobStore()
    assert store.get("nope") is None
```

- [ ] **Step 3: 테스트 실패 확인**

Run: `.venv\Scripts\pip install -r requirements-dev.txt && .venv\Scripts\pytest tests/test_jobs.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.jobs'`

- [ ] **Step 4: 최소 구현**

`backend/jobs.py`:
```python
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
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `.venv\Scripts\pytest tests/test_jobs.py -v`
Expected: PASS (4 tests)

- [ ] **Step 6: 커밋**

```bash
git add requirements.txt requirements-dev.txt .env.example .gitignore backend/__init__.py backend/jobs.py tests/test_jobs.py
git commit -m "feat: JobStore — 작업 상태 추적"
```

---

### Task 2: 재시도 파이프라인 (순수 로직)

**Files:**
- Create: `backend/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `JobState`(Task 1)
- Produces: `PipelineResult`(dataclass: `state: JobState, repo_path: str | None = None, log: str | None = None`), `run_pipeline(idea: str, plan_fn: Callable[[str], str], build_fn: Callable[[str, str], str], verify_fn: Callable[[str], tuple[bool, str]]) -> PipelineResult`, `MAX_ATTEMPTS = 3`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_pipeline.py`:
```python
from backend.jobs import JobState
from backend.pipeline import MAX_ATTEMPTS, run_pipeline


def test_run_pipeline_succeeds_on_first_try():
    calls = {"build": 0}

    def plan_fn(idea):
        return f"spec for {idea}"

    def build_fn(spec, previous_log):
        calls["build"] += 1
        return "/tmp/repo"

    def verify_fn(repo_path):
        return True, "ok"

    result = run_pipeline("할일 목록 웹앱", plan_fn, build_fn, verify_fn)

    assert result.state == JobState.DONE
    assert result.repo_path == "/tmp/repo"
    assert calls["build"] == 1


def test_run_pipeline_retries_on_failure_then_succeeds():
    attempts = {"n": 0}

    def plan_fn(idea):
        return "spec"

    def build_fn(spec, previous_log):
        return "/tmp/repo"

    def verify_fn(repo_path):
        attempts["n"] += 1
        if attempts["n"] < 2:
            return False, "실패 로그"
        return True, "ok"

    result = run_pipeline("아이디어", plan_fn, build_fn, verify_fn)

    assert result.state == JobState.DONE
    assert attempts["n"] == 2


def test_run_pipeline_fails_after_max_attempts():
    def plan_fn(idea):
        return "spec"

    def build_fn(spec, previous_log):
        return "/tmp/repo"

    def verify_fn(repo_path):
        return False, "계속 실패"

    result = run_pipeline("아이디어", plan_fn, build_fn, verify_fn)

    assert result.state == JobState.FAILED
    assert result.log == "계속 실패"


def test_run_pipeline_passes_previous_log_to_build_fn():
    seen_logs = []

    def plan_fn(idea):
        return "spec"

    def build_fn(spec, previous_log):
        seen_logs.append(previous_log)
        return "/tmp/repo"

    def verify_fn(repo_path):
        return len(seen_logs) >= MAX_ATTEMPTS, "마지막 로그"

    run_pipeline("아이디어", plan_fn, build_fn, verify_fn)

    assert seen_logs[0] == ""
    assert seen_logs[1] == "마지막 로그"
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `.venv\Scripts\pytest tests/test_pipeline.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.pipeline'`

- [ ] **Step 3: 최소 구현**

`backend/pipeline.py`:
```python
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
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.venv\Scripts\pytest tests/test_pipeline.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: 커밋**

```bash
git add backend/pipeline.py tests/test_pipeline.py
git commit -m "feat: 재시도 파이프라인 — 최대 3회, 순수 로직"
```

---

### Task 3: FastAPI 엔드포인트

**Files:**
- Create: `backend/main.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: `JobStore`/`JobState`(Task 1), `run_pipeline`(Task 2)
- Produces: FastAPI 앱 `backend.main.app`, 모듈 함수 `_run_job(job_id: str, idea: str) -> None`(테스트에서 monkeypatch 대상), `_slugify(text: str) -> str`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_api.py`:
```python
import time

from fastapi.testclient import TestClient

from backend import main
from backend.jobs import JobState


def _fake_run_job_success(job_id: str, idea: str) -> None:
    main.store.finish_job(job_id, JobState.DONE, repo_path="/srv/apps/x", log="ok")


def test_health():
    client = TestClient(main.app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_submit_empty_idea_returns_400():
    client = TestClient(main.app)
    resp = client.post("/api/idea", json={"text": "   "})
    assert resp.status_code == 400


def test_submit_idea_starts_job_and_status_reports_done(monkeypatch):
    monkeypatch.setattr(main, "_run_job", _fake_run_job_success)
    client = TestClient(main.app)

    resp = client.post("/api/idea", json={"text": "할일 목록 웹앱"})
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    # 백그라운드 스레드가 끝날 때까지 짧게 폴링한다 (즉시 조회하면 아직 running일 수 있음)
    body = {}
    for _ in range(20):
        body = client.get(f"/api/status/{job_id}").json()
        if body["state"] != "running":
            break
        time.sleep(0.05)

    assert body["state"] == "done"
    assert body["repo_path"] == "/srv/apps/x"


def test_run_job_marks_failed_when_pipeline_raises(monkeypatch):
    def boom(idea, plan_fn, build_fn, verify_fn):
        raise RuntimeError("rate limited")

    monkeypatch.setattr(main, "run_pipeline", boom)
    job = main.store.start_job()

    main._run_job(job.id, "아이디어")

    finished = main.store.get(job.id)
    assert finished.state == JobState.FAILED
    assert "rate limited" in finished.log
    assert main.store.is_busy() is False


def test_submit_idea_while_busy_returns_busy_state(monkeypatch):
    monkeypatch.setattr(main.store, "_busy", True)
    client = TestClient(main.app)
    resp = client.post("/api/idea", json={"text": "다른 아이디어"})
    assert resp.status_code == 200
    assert resp.json()["state"] == "busy"


def test_status_for_unknown_job_returns_404():
    client = TestClient(main.app)
    resp = client.get("/api/status/nope")
    assert resp.status_code == 404
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt && .venv\Scripts\pytest tests/test_api.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.main'`

- [ ] **Step 3: 최소 구현**

`backend/main.py`:
```python
from __future__ import annotations

import re
import threading

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .jobs import JobState, JobStore
from .pipeline import run_pipeline

store = JobStore()
app = FastAPI(title="Nemo-Crew")


class IdeaRequest(BaseModel):
    text: str


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9가-힣]+", "-", text).strip("-").lower()
    return slug[:40] or "idea"


def _run_job(job_id: str, idea: str) -> None:
    from .agents import build_app, plan_idea, verify_app

    slug = _slugify(idea)

    def build_fn(spec: str, previous_log: str) -> str:
        return build_app(spec, previous_log, slug)

    try:
        result = run_pipeline(idea, plan_idea, build_fn, verify_app)
    except Exception as exc:  # noqa: BLE001 — LLM/네트워크 오류를 잡아 job을 failed로 남긴다
        store.finish_job(job_id, JobState.FAILED, log=f"오류: {exc}")
        return
    store.finish_job(job_id, result.state, result.repo_path, result.log)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "service": "nemo-crew"}


@app.post("/api/idea")
def submit_idea(payload: IdeaRequest) -> dict:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="아이디어가 비어 있습니다.")
    try:
        job = store.start_job()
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
```

주의: `_run_job`은 `backend.agents`를 함수 안에서 지연 import한다 — `agents.py`(Task 4)가 아직 없어도 Task 3의 테스트가 통과해야 하기 때문이다(테스트는 전부 `_run_job`을 monkeypatch로 갈아치워서 실제 import를 타지 않는다).

- [ ] **Step 4: 테스트 통과 확인**

Run: `.venv\Scripts\pytest tests/test_api.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: 커밋**

```bash
git add backend/main.py tests/test_api.py
git commit -m "feat: FastAPI 엔드포인트 — /api/idea, /api/status"
```

---

### Task 4: crewAI 에이전트 (기획자·엔지니어·QA)

**Files:**
- Create: `backend/tools.py`
- Create: `backend/agents.py`
- Test: `tests/test_tools.py`

**Interfaces:**
- Consumes: 없음 (독립 모듈)
- Produces: `shell_exec`(crewAI tool), `plan_idea(idea: str) -> str`, `build_app(spec: str, previous_log: str, idea_slug: str) -> str`, `verify_app(repo_path: str) -> tuple[bool, str]`, `PRODUCTS_DIR: Path`

이 태스크는 실제 LLM 호출이 들어가는 통합 코드라 자동 테스트로 커버하지 않는다(스펙의 "테스트 최소 3개"는 Task 7 수동 스모크테스트로 처리). 대신 `shell_exec` 도구 자체(순수 로직, LLM 무관)는 단위테스트한다.

- [ ] **Step 1: 실패하는 테스트 작성 — shell_exec 도구**

`tests/test_tools.py`:
```python
from backend.tools import _shell_exec


def test_shell_exec_returns_stdout_and_exit_code(tmp_path):
    result = _shell_exec("echo hello", str(tmp_path))
    assert "exit=0" in result
    assert "hello" in result


def test_shell_exec_reports_nonzero_exit():
    result = _shell_exec("exit 3", ".")
    assert "exit=3" in result
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `.venv\Scripts\pytest tests/test_tools.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.tools'`

- [ ] **Step 3: 구현**

`backend/tools.py`:

순수 함수(`_shell_exec`)와 crewAI 도구 래퍼(`shell_exec`)를 분리한다 — `@tool` 데코레이터가 반환하는 객체를 테스트에서 직접 호출하는 공식 방법이 crewAI 문서에 명시돼 있지 않아서, 테스트는 순수 함수를 직접 부르고 에이전트에는 래핑된 버전을 준다.

```python
from __future__ import annotations

import subprocess

from crewai.tools import tool


def _shell_exec(command: str, cwd: str) -> str:
    """주어진 디렉터리에서 셸 명령을 실행하고 exit 코드와 표준출력/에러를 반환한다. 60초 넘으면 중단한다."""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=60,
        )
        return f"exit={proc.returncode}\n{proc.stdout}\n{proc.stderr}"
    except subprocess.TimeoutExpired:
        return "exit=timeout (60초 초과)"


shell_exec = tool("셸 명령 실행")(_shell_exec)
```

`backend/agents.py`:
```python
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from crewai import Agent, Crew, Process, Task
from crewai_tools import FileWriterTool

from .tools import shell_exec

PRODUCTS_DIR = Path(os.getenv("PRODUCTS_DIR", str(Path(__file__).resolve().parent.parent / "products")))


def _model() -> str:
    return os.getenv("CREW_MODEL", "gpt-4o-mini")


def plan_idea(idea: str) -> str:
    agent = Agent(
        role="기획자",
        goal="사용자 아이디어를 실행 가능한 제품 스펙으로 다듬는다",
        backstory=(
            "작은 개인 프로젝트를 수백 개 기획해 본 실용주의 기획자. "
            "과설계를 싫어하고 오늘 바로 만들 수 있는 범위로 자른다."
        ),
        llm=_model(),
        verbose=True,
    )
    task = Task(
        description=(
            f"다음 아이디어를 실행 가능한 스펙으로 정리해라: {idea}\n"
            "포함할 것: 핵심 기능 목록(3~5개), 타겟 사용자 한 줄, 추천 기술스택과 이유 한 줄"
            "(간단한 웹 화면이면 정적 HTML+JS, 데이터 처리가 필요하면 Python)."
        ),
        expected_output="마크다운 스펙 문서 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    return str(crew.kickoff())


def build_app(spec: str, previous_log: str, idea_slug: str) -> str:
    repo_path = PRODUCTS_DIR / idea_slug
    repo_path.mkdir(parents=True, exist_ok=True)
    agent = Agent(
        role="엔지니어",
        goal="스펙대로 실제 동작하는 작은 앱을 만든다",
        backstory="빠르게 동작하는 것부터 만들고 다듬는 실용주의 엔지니어. 과설계를 하지 않는다.",
        llm=_model(),
        tools=[FileWriterTool(), shell_exec],
        verbose=True,
    )
    retry_note = f"\n\n이전 시도 QA 결과(고쳐야 함):\n{previous_log}" if previous_log else ""
    task = Task(
        description=(
            f"다음 스펙대로 {repo_path} 디렉터리 안에 실제로 동작하는 작은 앱을 만들어라:\n{spec}{retry_note}\n"
            "README.md에 실행 방법을 정확한 명령으로 적어라. 파일쓰기 도구와 셸 실행 도구를 써라. "
            "git 명령은 직접 실행하지 마라 — 저장은 이 함수가 따로 처리한다."
        ),
        expected_output="완료 보고 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    crew.kickoff()
    _git_commit_all(repo_path)
    return str(repo_path)


def _git_commit_all(repo_path: Path) -> None:
    """git 저장소 생성·커밋은 LLM 판단에 맡기지 않고 여기서 결정론적으로 처리한다."""
    if not (repo_path / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=repo_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo_path, check=True)
    result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_path)
    if result.returncode == 0:
        return
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Nemo-Crew",
            "-c",
            "user.email=nemo-crew@localhost",
            "commit",
            "-q",
            "-m",
            "feat: 크루가 생성/수정",
        ],
        cwd=repo_path,
        check=True,
    )


def verify_app(repo_path: str) -> tuple[bool, str]:
    agent = Agent(
        role="QA",
        goal="만들어진 앱이 실제로 동작하는지 실행해서 확인한다",
        backstory="말보다 실행 결과를 믿는 깐깐한 QA. 직접 돌려보지 않고는 통과시키지 않는다.",
        llm=_model(),
        tools=[shell_exec],
        verbose=True,
    )
    task = Task(
        description=(
            f"디렉터리 {repo_path} 에 있는 앱을 실제로 실행해서 확인해라. "
            "README의 실행 방법을 따라 셸 명령 실행 도구로 직접 돌려봐라. "
            "정상 동작하면 마지막 줄에 정확히 'RESULT: PASS' 라고 쓰고, "
            "안 되면 무엇이 문제인지 구체적으로 적은 뒤 마지막 줄에 정확히 'RESULT: FAIL' 이라고 써라."
        ),
        expected_output="실행 로그와 마지막 줄의 RESULT: PASS 또는 RESULT: FAIL",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    result = str(crew.kickoff()).strip()
    ok = bool(result) and result.splitlines()[-1].strip() == "RESULT: PASS"
    return ok, result
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.venv\Scripts\pytest tests/test_tools.py -v`
Expected: PASS (2 tests)

- [ ] **Step 5: 커밋**

```bash
git add backend/tools.py backend/agents.py tests/test_tools.py
git commit -m "feat: crewAI 에이전트 — 기획자/엔지니어/QA"
```

---

### Task 5: 웹폼

**Files:**
- Create: `web/index.html`
- Modify: `backend/main.py`(정적 파일 마운트 추가)

**Interfaces:**
- Consumes: `POST /api/idea`, `GET /api/status/{id}`(Task 3)
- Produces: `GET /web/`(정적 페이지)

- [ ] **Step 1: 정적 페이지 작성**

`web/index.html`:
```html
<!doctype html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>네모의 작업실 — 아이디어 넣기</title>
<style>
  body { font-family: -apple-system, sans-serif; background:#fafafa; color:#111318; max-width:640px; margin:40px auto; padding:0 20px; }
  h1 { font-size: 28px; }
  textarea { width:100%; font-size:20px; padding:14px; border-radius:12px; border:1px solid #ccc; min-height:120px; box-sizing:border-box; }
  button { margin-top:12px; font-size:20px; font-weight:800; padding:14px 24px; border-radius:12px; border:none; background:#111318; color:#fafafa; cursor:pointer; }
  #status { margin-top:20px; font-size:18px; white-space:pre-wrap; }
</style>
</head>
<body>
  <h1>아이디어를 넣어주세요</h1>
  <textarea id="idea" placeholder="예: 할 일 목록 웹앱"></textarea>
  <button id="submit">만들어줘</button>
  <div id="status"></div>
  <script>
    const statusEl = document.getElementById('status')
    document.getElementById('submit').addEventListener('click', async () => {
      const text = document.getElementById('idea').value
      statusEl.textContent = '보내는 중...'
      const res = await fetch('/api/idea', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      })
      const data = await res.json()
      if (!data.job_id) {
        statusEl.textContent = data.message || data.detail || '오류가 생겼습니다.'
        return
      }
      statusEl.textContent = '만드는 중... (몇 분 걸릴 수 있어요)'
      const poll = async () => {
        const r = await fetch(`/api/status/${data.job_id}`)
        const s = await r.json()
        if (s.state === 'done') {
          statusEl.textContent = `완성! ${s.repo_path}`
        } else if (s.state === 'failed') {
          statusEl.textContent = `실패했어요.\n${s.log || ''}`
        } else {
          setTimeout(poll, 4000)
        }
      }
      poll()
    })
  </script>
</body>
</html>
```

- [ ] **Step 2: 정적 파일 마운트**

`backend/main.py` 맨 위 import 블록에 추가:
```python
from fastapi.staticfiles import StaticFiles
from pathlib import Path
```

`app = FastAPI(title="Nemo-Crew")` 바로 다음 줄에 추가:
```python
app.mount("/web", StaticFiles(directory=str(Path(__file__).resolve().parent.parent / "web"), html=True), name="web")
```

- [ ] **Step 3: 기존 테스트가 여전히 통과하는지 확인**

Run: `.venv\Scripts\pytest tests/test_api.py -v`
Expected: PASS (6 tests) — 마운트 추가가 기존 라우트를 깨지 않았는지 확인

- [ ] **Step 4: 로컬에서 눈으로 확인**

```bash
.venv\Scripts\uvicorn backend.main:app --reload
```
브라우저로 `http://127.0.0.1:8000/web/` 열어서 텍스트박스+버튼이 크고 또렷하게 보이는지, 빈 값으로 제출하면 에러 메시지가 뜨는지 확인.

- [ ] **Step 5: 커밋**

```bash
git add web/index.html backend/main.py
git commit -m "feat: 웹폼 — 아이디어 입력 화면"
```

---

### Task 6: 텔레그램 봇

**Files:**
- Create: `telegram_bot.py`
- Test: `tests/test_telegram_bot.py`

**Interfaces:**
- Consumes: `POST /api/idea`, `GET /api/status/{id}`(Task 3, HTTP로 호출 — import 의존 없음)
- Produces: `extract_idea(update: dict) -> tuple[int, str] | None`, `poll_forever(token: str) -> None`(수동 실행용, 테스트 대상 아님)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_telegram_bot.py`:
```python
from telegram_bot import extract_idea


def test_extract_idea_returns_chat_id_and_text():
    update = {"message": {"chat": {"id": 123}, "text": "  할일 목록 웹앱  "}}
    result = extract_idea(update)
    assert result == (123, "할일 목록 웹앱")


def test_extract_idea_ignores_non_message_update():
    assert extract_idea({"edited_message": {}}) is None


def test_extract_idea_ignores_empty_text():
    update = {"message": {"chat": {"id": 1}, "text": "   "}}
    assert extract_idea(update) is None
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `.venv\Scripts\pytest tests/test_telegram_bot.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'telegram_bot'`

- [ ] **Step 3: 구현**

`telegram_bot.py`:
```python
from __future__ import annotations

import os
import time

import requests

API_BASE = os.getenv("NEMO_CREW_API", "http://127.0.0.1:8000")


def extract_idea(update: dict) -> tuple[int, str] | None:
    message = update.get("message")
    if not message or "text" not in message:
        return None
    chat_id = message["chat"]["id"]
    text = message["text"].strip()
    if not text:
        return None
    return chat_id, text


def _telegram_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{token}/{method}"


def send_message(token: str, chat_id: int, text: str) -> None:
    requests.post(
        _telegram_url(token, "sendMessage"),
        json={"chat_id": chat_id, "text": text},
        timeout=10,
    )


def poll_forever(token: str) -> None:
    offset = None
    while True:
        params: dict = {"timeout": 30}
        if offset is not None:
            params["offset"] = offset
        resp = requests.get(_telegram_url(token, "getUpdates"), params=params, timeout=35)
        for update in resp.json().get("result", []):
            offset = update["update_id"] + 1
            parsed = extract_idea(update)
            if not parsed:
                continue
            chat_id, idea = parsed
            r = requests.post(f"{API_BASE}/api/idea", json={"text": idea}, timeout=10)
            data = r.json()
            if "job_id" not in data:
                send_message(token, chat_id, data.get("message", "처리 중 문제가 생겼습니다."))
                continue
            job_id = data["job_id"]
            send_message(token, chat_id, "받았어요, 만들고 있어요...")
            status = {"state": "running"}
            while status["state"] not in ("done", "failed"):
                time.sleep(5)
                status = requests.get(f"{API_BASE}/api/status/{job_id}", timeout=10).json()
            if status["state"] == "done":
                send_message(token, chat_id, f"완성! {status['repo_path']}")
            else:
                send_message(token, chat_id, f"실패했어요.\n{(status.get('log') or '')[-500:]}")


if __name__ == "__main__":
    poll_forever(os.environ["TELEGRAM_BOT_TOKEN"])
```

- [ ] **Step 4: 테스트 통과 확인**

Run: `.venv\Scripts\pytest tests/test_telegram_bot.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: 커밋**

```bash
git add telegram_bot.py tests/test_telegram_bot.py
git commit -m "feat: 텔레그램 봇 — 아이디어 중계"
```

---

### Task 7: VM 배포 + 엔드투엔드 스모크테스트

**Files:**
- Create: `README.md`
- (배포 대상 파일 없음 — mydh/systemd/GitHub 조작)

**Interfaces:**
- Consumes: Task 1~6의 전체 앱
- Produces: 운영 중인 서비스 (`http://204.168.192.137/app/nemo-crew`), GitHub 저장소 `EvanLee70/Nemo-Crew`

- [ ] **Step 1: README 작성**

`README.md`:
```markdown
# Nemo-Crew

아이디어 한 줄을 받아 기획자→엔지니어→QA 크루가 실제로 동작하는 작은 앱을 만들어내는 서비스.

## 로컬 실행

\`\`\`bash
py -3 -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env   # OPENAI_API_KEY 채우기
.venv\Scripts\uvicorn backend.main:app --reload
\`\`\`

`http://127.0.0.1:8000/web/` 에서 웹폼 확인.

## 테스트

\`\`\`bash
.venv\Scripts\pytest -v
\`\`\`

## 텔레그램 봇

\`\`\`bash
.venv\Scripts\python telegram_bot.py
\`\`\`
`TELEGRAM_BOT_TOKEN` 환경변수 필요 (BotFather로 발급).
```

- [ ] **Step 2: 전체 테스트 스위트 통과 확인**

Run: `.venv\Scripts\pytest -v`
Expected: PASS (19 tests — jobs 4 + pipeline 4 + api 6 + tools 2 + telegram_bot 3, 합산 확인은 실제 실행 결과로)

- [ ] **Step 3: GitHub 저장소 생성 + 푸시**

```bash
git add README.md
git commit -m "docs: README"
gh repo create EvanLee70/Nemo-Crew --public --source=. --remote=origin --push
```

- [ ] **Step 4: VM에 빈 포트 확인**

```bash
wsl.exe -e bash -lc "mydh ports"
```
3001~3050 범위에서 안 쓰는 포트 하나 골라 아래 단계에 쓴다 (예시로 `<PORT>` 표기).

- [ ] **Step 5: scan + register (모의 실행으로 먼저 확인)**

```bash
wsl.exe -e bash -lc "mydh scan"
wsl.exe -e bash -lc "mydh register Nemo-Crew --mode systemd --port <PORT> --route /app/nemo-crew --install-deps --start-command '.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port \$PORT' --show-preview"
```
미리보기에서 systemd 유닛·nginx location이 말이 되는지 확인 후:
```bash
wsl.exe -e bash -lc "mydh register Nemo-Crew --mode systemd --port <PORT> --route /app/nemo-crew --install-deps --start-command '.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port \$PORT' --confirm"
```

- [ ] **Step 6: 환경변수 등록 (VM에만, 커밋되지 않음)**

스펙의 산출물 경로("/srv/apps/생산물/<이름>")를 그대로 쓴다. 한글 폴더명이 셸 명령에서 말썽을 일으킬 수 있어 영문 경로로 대체한다(같은 역할, 다른 이름):

```bash
wsl.exe -e bash -lc "mydh env set Nemo-Crew OPENAI_API_KEY=<발급받은 키> CREW_MODEL=gpt-4o-mini PRODUCTS_DIR=/srv/apps/nemo-products"
```

- [ ] **Step 7: 배포 + 소유권 확인**

Nemo-Glance 배포 때 겪은 문제(등록 직후 `/srv/apps/<프로젝트>`가 root 소유로 생겨 rsync가 permission denied로 실패)가 재현될 수 있다. 배포 전에 확인:
```bash
wsl.exe -e bash -lc "ssh mylife-deploy 'ls -ld /srv/apps/Nemo-Crew /srv/releases/Nemo-Crew'"
```
`deploy deploy` 소유가 아니면:
```bash
wsl.exe -e bash -lc "ssh mylife 'chown -R deploy:deploy /srv/apps/Nemo-Crew /srv/releases/Nemo-Crew'"
```
그 다음 배포:
```bash
wsl.exe -e bash -lc "mydh deploy Nemo-Crew --confirm"
```

- [ ] **Step 8: nginx 반영**

```bash
wsl.exe -e bash -lc "ssh mylife-deploy 'sudo /usr/sbin/nginx -t && sudo systemctl reload nginx'"
```

- [ ] **Step 9: 헬스체크 확인**

```bash
wsl.exe -e bash -lc "curl -s http://204.168.192.137/app/nemo-crew/api/health"
```
Expected: `{"status":"ok","service":"nemo-crew"}`

- [ ] **Step 10: 스펙의 테스트 3개를 실제 서비스로 수동 확인**

1. 정상: `curl -X POST http://204.168.192.137/app/nemo-crew/api/idea -H "Content-Type: application/json" -d '{"text":"할일 목록 웹앱"}'` → `job_id` 받고 `/api/status/{job_id}`를 몇 분 폴링해서 `done`+`repo_path` 확인
2. 빈 입력: 같은 엔드포인트에 `{"text":""}` → 400 확인
3. QA 반복 실패 유도: 모순된 아이디어(예: "이미지도 없고 텍스트도 없고 아무것도 안 보이는 화면인데 화려한 애니메이션이 있는 웹앱")를 넣어 3회 시도 후 `failed`로 깔끔히 끝나는지, 무한루프 없이 끝나는 데 걸린 시간이 합리적인지 확인

- [ ] **Step 11: 텔레그램 봇 VM에 등록**

BotFather로 토큰 발급(사용자 작업) 후:
```bash
wsl.exe -e bash -lc "mydh env set Nemo-Crew TELEGRAM_BOT_TOKEN=<발급받은 토큰>"
```
봇을 별도 systemd 서비스로 등록할지, Nemo-Crew 서비스 안에서 백그라운드 스레드로 같이 돌릴지는 이 단계에서 결정한다 — 별도 프로세스가 재시작 관리가 깔끔하므로 별도 `mydh register`로 (mode systemd, `start_command`: `.venv/bin/python telegram_bot.py`, 포트 불필요) 등록하는 쪽을 기본으로 한다.

- [ ] **Step 12: 최종 커밋 (README 등 배포 중 변경 있었다면)**

```bash
git add -A
git commit -m "chore: 배포 정리" --allow-empty
git push
```
