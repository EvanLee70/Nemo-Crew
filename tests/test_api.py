import time

import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.jobs import JobState, JobStore


@pytest.fixture(autouse=True)
def isolated_job_store(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "store", JobStore(tmp_path / "jobs.sqlite"))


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
    assert main.store.get(job_id).idea == "할일 목록 웹앱"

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


def test_run_job_recommits_after_readme_polish(monkeypatch, tmp_path):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    monkeypatch.setattr(main, "store", JobStore(tmp_path / "jobs.sqlite"))
    job = main.store.start_job(idea="아이디어")
    monkeypatch.setattr(
        main,
        "run_pipeline",
        lambda idea, plan_fn, build_fn, verify_fn: type(
            "Result", (), {"state": JobState.DONE, "repo_path": str(repo_path), "log": None}
        )(),
    )
    monkeypatch.setattr("backend.episode_log.record_job_result", lambda job: None)
    monkeypatch.setattr("backend.agents.polish_readme", lambda path: "다듬은 README")
    commits: list[str] = []
    monkeypatch.setattr(
        "backend.agents.builder._git_commit_all",
        lambda path: commits.append(str(path)),
    )

    main._run_job(job.id, "아이디어")

    assert commits == [str(repo_path)]


def test_run_job_wires_plan_build_and_verify_agent_calls(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "store", JobStore(tmp_path / "jobs.sqlite"))
    job = main.store.start_job(idea="통합 테스트")
    calls: list[tuple] = []

    monkeypatch.setattr(
        "backend.agents.plan_idea",
        lambda idea: calls.append(("plan", idea)) or "spec",
    )
    monkeypatch.setattr(
        "backend.agents.build_app",
        lambda spec, previous_log, idea_slug, **kwargs: calls.append(
            ("build", spec, previous_log, idea_slug, kwargs["project_id"])
        )
        or str(tmp_path / "repo"),
    )
    monkeypatch.setattr(
        "backend.agents.verify_app",
        lambda repo_path: calls.append(("verify", repo_path)) or (True, "ok"),
    )
    monkeypatch.setattr("backend.episode_log.record_job_result", lambda job: None)
    monkeypatch.setattr("backend.agents.polish_readme", lambda path: "README")
    monkeypatch.setattr("backend.agents.builder._git_commit_all", lambda path: None)

    def fake_run_pipeline(idea, plan_fn, build_fn, verify_fn):
        spec = plan_fn(idea)
        repo_path = build_fn(spec, "")
        ok, log = verify_fn(repo_path)
        return type("Result", (), {"state": JobState.DONE, "repo_path": repo_path, "log": log})()

    monkeypatch.setattr(main, "run_pipeline", fake_run_pipeline)
    main._run_job(job.id, "통합 테스트")

    assert calls[0] == ("plan", "통합 테스트")
    assert calls[1][0:3] == ("build", "spec", "")
    assert calls[1][4] == job.id
    assert calls[2] == ("verify", str(tmp_path / "repo"))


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
