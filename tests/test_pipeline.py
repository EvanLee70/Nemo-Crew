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
