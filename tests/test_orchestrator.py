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


def _jev답(choice: str, confidence: float) -> dict:
    ids = list(orchestrator._INTENT_QUESTION["intent"]["criteria"])
    return {"model": "jev-1.13.0", "usage": {"input_tokens": 120},
            "answers": {"intent": {"choice": choice, "confidence": confidence,
                                   "probabilities": {i: (confidence if i == choice else
                                                         (1 - confidence) / 3) for i in ids}}}}


def test_jev가_확신하면_크루를_건너뛴다(monkeypatch):
    """정상 입력 — 의도 판정 1회로 끝나고 매니저 크루(LLM 7명)는 돌지 않는다."""
    monkeypatch.setattr(orchestrator, "healthcheck", lambda url, timeout=5.0: (True, "status=200"))
    monkeypatch.setattr(orchestrator.jev, "ask", lambda state, questions, **kw: _jev답("status_query", 0.97))
    monkeypatch.setattr(orchestrator, "_default_kickoff",
                        lambda message: (_ for _ in ()).throw(AssertionError("크루가 돌면 안 된다")))

    result = orchestrator.route_message("지금 서비스 잘 돌아가고 있어?")
    assert result["intent"] == "status_query" and "정상" in result["reply"]


def test_jev가_흔들리면_기존_크루로_넘어간다(monkeypatch):
    """잘못된 입력 — 확신이 문턱 미만이면 판정을 버리고 기존 경로를 쓴다."""
    monkeypatch.setattr(orchestrator, "healthcheck", lambda url, timeout=5.0: (True, "status=200"))
    monkeypatch.setattr(orchestrator.jev, "ask", lambda state, questions, **kw: _jev답("new_idea", 0.41))
    monkeypatch.setattr(orchestrator, "_default_kickoff",
                        lambda message: "INTENT: status_query" + chr(10) + "확인해볼게요.")

    assert orchestrator.route_message("음")["intent"] == "status_query"


def test_jev_키가_없으면_조용히_기존_경로(monkeypatch):
    """빈 입력(키 없음) — 어댑터가 JevError 를 내도 라우팅은 멈추지 않는다."""
    monkeypatch.setattr(orchestrator, "healthcheck", lambda url, timeout=5.0: (True, "status=200"))

    def _없음(state, questions, **kw):
        raise orchestrator.jev.JevError("키 없음")

    monkeypatch.setattr(orchestrator.jev, "ask", _없음)
    monkeypatch.setattr(orchestrator, "_default_kickoff",
                        lambda message: "INTENT: status_query" + chr(10) + "확인해볼게요.")

    assert orchestrator.route_message("아무 말")["intent"] == "status_query"


def test_접수문구가_criteria_키와_어긋나지_않는다():
    """드리프트 방지 — 어긋나면 _ACK[choice] 가 KeyError 를 내고, 그 예외는
    _jev_intent 의 except jev.JevError 를 지나쳐 라우팅을 깨뜨린다 (2026-09-19 자체 점검 지적)."""
    키 = set(orchestrator._INTENT_QUESTION["intent"]["criteria"])
    assert 키 == set(orchestrator._ACK)
    assert 키 == set(orchestrator.INTENTS)
