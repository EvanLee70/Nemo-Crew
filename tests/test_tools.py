from backend.tools import _shell_exec


def test_shell_exec_returns_stdout_and_exit_code(tmp_path):
    result = _shell_exec("echo hello", str(tmp_path))
    assert "exit=0" in result
    assert "hello" in result


def test_shell_exec_reports_nonzero_exit():
    result = _shell_exec("exit 3", ".")
    assert "exit=3" in result
