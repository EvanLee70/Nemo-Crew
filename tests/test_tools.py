import json

import pytest

from backend.tools import (
    _is_diagnostic_command,
    _maybe_reduce_diagnostic_output,
    _shell_exec,
    _split_command,
    make_shell_exec_tool,
    make_write_and_run_tool,
)


def test_shell_exec_returns_stdout_and_exit_code(tmp_path):
    result = _shell_exec("echo hello", str(tmp_path))
    assert "exit=0" in result
    assert "hello" in result


def test_shell_exec_reports_nonzero_exit():
    result = _shell_exec("exit 3", ".")
    assert "exit=3" in result


def test_bound_tool_does_not_expose_cwd_parameter(tmp_path):
    """LLM에게 노출되는 스키마에 cwd가 없어야 한다 — 에이전트가 경로를 고를 수 없다."""
    bound = make_shell_exec_tool(str(tmp_path))
    assert set(bound.args_schema.model_fields.keys()) == {"command"}


def test_bound_tool_always_runs_in_bound_directory(tmp_path):
    """command만 넘겨도 실제 실행은 바인딩된 디렉터리에서 일어난다."""
    bound = make_shell_exec_tool(str(tmp_path))
    result = bound.run(command="echo hi")
    assert "exit=0" in result
    assert "hi" in result


def test_shell_exec_rejects_non_whitelisted_command(tmp_path):
    result = _shell_exec("not-a-permitted-command", str(tmp_path))
    assert "error=command rejected" in result
    assert "허용 목록" in result


def test_shell_exec_rejects_path_traversal(tmp_path):
    result = _shell_exec(r"echo ..\outside.txt", str(tmp_path))
    assert "error=command rejected" in result
    assert "경로" in result


def test_shell_exec_rejects_symlink_escape(tmp_path):
    outside = tmp_path.parent / "outside.py"
    outside.write_text("print('outside')", encoding="utf-8")
    link = tmp_path / "linked_script"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("이 환경에서는 심볼릭 링크를 만들 수 없음")

    result = _shell_exec("python linked_script", str(tmp_path))
    assert "error=command rejected" in result
    assert "고정 작업 디렉터리 밖" in result


def test_shell_exec_rejects_dangerous_command(tmp_path):
    result = _shell_exec("rm -rf .", str(tmp_path))
    assert "error=command rejected" in result
    assert "위험한 명령" in result


def test_shell_exec_rejects_shell_redirection(tmp_path):
    result = _shell_exec("echo hi > out.txt", str(tmp_path))
    assert "error=command rejected" in result
    assert "리다이렉션" in result


def test_shell_exec_caps_output(tmp_path):
    script = tmp_path / "large_output.py"
    script.write_text("print('x' * 70000)", encoding="utf-8")
    result = _shell_exec("python large_output.py", str(tmp_path))
    assert "exit=output-limit" in result


def test_shell_exec_enforces_timeout(tmp_path, monkeypatch):
    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(1)", encoding="utf-8")
    monkeypatch.setattr("backend.tools.DEFAULT_TIMEOUT_SECONDS", 0.05)
    result = _shell_exec("python slow.py", str(tmp_path))
    assert "exit=timeout" in result


# --- write_and_run (Action Fusion) -------------------------------------------------


def test_write_and_run_tool_does_not_expose_cwd_parameter(tmp_path):
    """write_and_run도 cwd는 LLM 스키마에 노출되지 않아야 한다."""
    bound = make_write_and_run_tool(str(tmp_path))
    assert set(bound.args_schema.model_fields.keys()) == {"path", "content", "then_run"}


def test_write_and_run_writes_file_and_reports_path(tmp_path):
    bound = make_write_and_run_tool(str(tmp_path))
    result = bound.run(path="app.py", content="print('hi')\n")
    assert "write=ok" in result
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('hi')\n"


def test_write_and_run_then_run_chains_shell_exec(tmp_path):
    bound = make_write_and_run_tool(str(tmp_path))
    result = bound.run(path="app.py", content="print('hi')\n", then_run="python app.py")
    assert "write=ok" in result
    assert "exit=0" in result
    assert "hi" in result


def test_write_and_run_rejects_path_traversal(tmp_path):
    bound = make_write_and_run_tool(str(tmp_path))
    result = bound.run(path="../write_and_run_escape_marker.py", content="x")
    assert "error=command rejected" in result
    assert not (tmp_path.parent / "write_and_run_escape_marker.py").exists()


def test_write_and_run_rejects_oversized_content(tmp_path):
    bound = make_write_and_run_tool(str(tmp_path))
    result = bound.run(path="huge.txt", content="x" * (1024 * 1024 + 1))
    assert "error=command rejected" in result
    assert not (tmp_path / "huge.txt").exists()


# --- diagnostic detection -----------------------------------------------------------


def test_is_diagnostic_command_detects_pytest():
    argv = _split_command("pytest -k test_x")
    assert _is_diagnostic_command(argv, "pytest") is True


def test_is_diagnostic_command_detects_python_module_unittest():
    argv = _split_command("python -m unittest")
    assert _is_diagnostic_command(argv, "python") is True


def test_is_diagnostic_command_rejects_plain_python():
    argv = _split_command("python app.py")
    assert _is_diagnostic_command(argv, "python") is False


# --- evidence-preserving reduction ---------------------------------------------------


def test_maybe_reduce_returns_body_unchanged_when_small(tmp_path, monkeypatch):
    def _fail_if_called(*_args, **_kwargs):
        raise AssertionError("reducer should not be called for small output")

    monkeypatch.setattr("backend.tools._call_reducer", _fail_if_called)
    body = "short output"
    assert _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=0) == body


def test_maybe_reduce_skips_when_output_looks_like_secret(tmp_path, monkeypatch):
    def _fail_if_called(*_args, **_kwargs):
        raise AssertionError("reducer should not be called when a secret pattern is present")

    monkeypatch.setattr("backend.tools._call_reducer", _fail_if_called)
    body = "api_key=sk-abcdefg12345\n" + ("padding line\n" * 500)
    assert _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=0) == body


def test_maybe_reduce_fails_open_on_unverifiable_quote(tmp_path, monkeypatch):
    body = "PASSED tests/test_x.py\n" + ("padding line\n" * 500)

    def _bad_receipt(_command, _body):
        return json.dumps(
            {
                "schema": "nemo_crew_evidence_receipt/1",
                "status": "success",
                "evidence": [{"kind": "summary", "quote": "this text is not in the log"}],
            }
        )

    monkeypatch.setattr("backend.tools._call_reducer", _bad_receipt)
    assert _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=0) == body


def test_maybe_reduce_accepts_valid_receipt_and_archives_log(tmp_path, monkeypatch):
    quote = "1 passed in 0.01s"
    body = f"collected 1 item\n{quote}\n" + ("padding line\n" * 500)

    def _good_receipt(_command, _body):
        return json.dumps(
            {
                "schema": "nemo_crew_evidence_receipt/1",
                "status": "success",
                "evidence": [{"kind": "summary", "quote": quote}],
            }
        )

    monkeypatch.setattr("backend.tools._call_reducer", _good_receipt)
    reduced = _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=0)
    assert "nemo_crew_evidence_receipt_v1" in reduced
    assert quote in reduced
    assert len(reduced.encode("utf-8")) < len(body.encode("utf-8"))
    archived = list((tmp_path / ".nemo-crew" / "logs").glob("*.log"))
    assert len(archived) == 1
    assert archived[0].read_text(encoding="utf-8") == body
    gitignore_lines = (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert gitignore_lines.count(".nemo-crew/") == 1


def test_maybe_reduce_falls_open_on_reducer_timeout_without_blocking(tmp_path, monkeypatch):
    import time

    def _slow_reducer(_command, _body):
        time.sleep(2)
        return "{}"

    monkeypatch.setattr("backend.tools._call_reducer", _slow_reducer)
    monkeypatch.setattr("backend.tools._REDUCER_TIMEOUT_SECONDS", 0.05)
    body = "padding line\n" * 500

    started = time.monotonic()
    result = _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=0)
    elapsed = time.monotonic() - started

    assert result == body
    # 타임아웃(0.05s) 직후 바로 반환해야 한다 — executor.shutdown(wait=False)가
    # 없으면 느린 스레드가 끝날 때까지(2s) 여기서 다시 블록된다.
    assert elapsed < 1.0


def test_maybe_reduce_does_not_duplicate_gitignore_entry_across_runs(tmp_path, monkeypatch):
    def _receipt(_command, body):
        return json.dumps(
            {
                "schema": "nemo_crew_evidence_receipt/1",
                "status": "success",
                "evidence": [{"kind": "summary", "quote": "padding line"}],
            }
        )

    monkeypatch.setattr("backend.tools._call_reducer", _receipt)
    body_a = "padding line\n" * 500 + "run a\n"
    body_b = "padding line\n" * 500 + "run b\n"
    _maybe_reduce_diagnostic_output("pytest", body_a, tmp_path, exit_code=0)
    _maybe_reduce_diagnostic_output("pytest", body_b, tmp_path, exit_code=0)
    gitignore_lines = (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert gitignore_lines.count(".nemo-crew/") == 1


def test_maybe_reduce_rejects_failure_status_without_failure_evidence(tmp_path, monkeypatch):
    body = "FAILED tests/test_x.py - AssertionError\n" + ("padding line\n" * 500)

    def _clean_receipt_for_failure(_command, _body):
        return json.dumps(
            {
                "schema": "nemo_crew_evidence_receipt/1",
                "status": "failure",
                "evidence": [{"kind": "summary", "quote": "padding line"}],
            }
        )

    monkeypatch.setattr("backend.tools._call_reducer", _clean_receipt_for_failure)
    assert _maybe_reduce_diagnostic_output("pytest", body, tmp_path, exit_code=1) == body
