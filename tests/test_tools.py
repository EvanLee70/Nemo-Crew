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
    result = bound.run(command="echo hi > out.txt")
    assert "exit=0" in result
    assert (tmp_path / "out.txt").exists()
