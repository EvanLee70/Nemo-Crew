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
