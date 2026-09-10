import time

from backend import db, main, orchestrator
from backend.jobs import JobStore


def _isolated_store(monkeypatch, tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    monkeypatch.setattr(main, "store", store)
    return store


def test_route_new_idea_starts_job(monkeypatch, tmp_path):
    _isolated_store(monkeypatch, tmp_path)
    monkeypatch.setattr(main, "_run_job", lambda job_id, idea: None)  # 실제 파이프라인 실행은 차단

    result = orchestrator.route_message(
        "할일 목록 웹앱 만들어줘",
        kickoff=lambda message: "INTENT: new_idea\n네! 새 아이디어 접수했어요, 만들기 시작할게요.",
    )

    assert result["intent"] == "new_idea"
    assert "job_id" in result
    assert main.store.get(result["job_id"]) is not None


def test_route_status_query_calls_healthcheck(monkeypatch):
    monkeypatch.setattr(orchestrator, "healthcheck", lambda url, timeout=5.0: (True, "status=200"))

    result = orchestrator.route_message(
        "지금 서비스 잘 돌아가고 있어?",
        kickoff=lambda message: "INTENT: status_query\n확인해볼게요.",
    )

    assert result["intent"] == "status_query"
    assert "정상" in result["reply"]


def test_route_bug_report_targets_latest_project(monkeypatch, tmp_path):
    _isolated_store(monkeypatch, tmp_path)
    calls: dict = {}
    monkeypatch.setattr(db, "list_projects", lambda: [{"repo_path": "/tmp/repo", "status": "done"}])

    def fake_fix_bug(repo_path: str, bug_report: str) -> str:
        calls["repo_path"] = repo_path
        calls["bug_report"] = bug_report
        return repo_path

    monkeypatch.setattr(orchestrator, "fix_bug", fake_fix_bug)

    result = orchestrator.route_message(
        "버튼 눌러도 아무 반응이 없어요",
        kickoff=lambda message: "INTENT: bug_report\n확인 후 고쳐드릴게요.",
    )

    assert result["intent"] == "bug_report"
    for _ in range(20):
        if "repo_path" in calls:
            break
        time.sleep(0.05)
    assert calls["repo_path"] == "/tmp/repo"


def test_bug_report_uses_the_same_persistent_job_model(monkeypatch, tmp_path):
    store = _isolated_store(monkeypatch, tmp_path)
    monkeypatch.setattr(db, "list_projects", lambda: [{"repo_path": "/tmp/repo", "status": "done"}])
    monkeypatch.setattr(orchestrator, "fix_bug", lambda repo_path, report: repo_path)

    result = orchestrator.route_message(
        "버튼 오류를 고쳐줘",
        kickoff=lambda message: "INTENT: bug_report\n고쳐볼게요.",
    )

    assert result["intent"] == "bug_report"
    assert "job_id" in result
    for _ in range(20):
        job = store.get(result["job_id"])
        if job and job.state.value != "running":
            break
        time.sleep(0.05)
    assert job.state.value == "done"
    assert JobStore(tmp_path / "jobs.sqlite").get(result["job_id"]).state.value == "done"


def test_route_feedback_falls_back_to_manager_reply_on_llm_failure(monkeypatch):
    def boom(feedback: str) -> str:
        raise RuntimeError("rate limited")

    monkeypatch.setattr(orchestrator, "respond_to_feedback", boom)

    result = orchestrator.route_message(
        "이 서비스 정말 마음에 들어요!",
        kickoff=lambda message: "INTENT: feedback\n감사합니다, 잘 전달할게요.",
    )

    assert result["intent"] == "feedback"
    assert result["reply"] == "감사합니다, 잘 전달할게요."


def test_parse_manager_result_defaults_to_feedback_when_no_label():
    intent, reply = orchestrator._parse_manager_result("그냥 아무 텍스트")
    assert intent == "feedback"
    assert reply == "그냥 아무 텍스트"
