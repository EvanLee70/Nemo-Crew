import pytest

from backend.tools import _shell_exec, make_shell_exec_tool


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
