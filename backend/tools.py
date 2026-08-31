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


def make_shell_exec_tool(cwd: str):
    """cwd를 서버가 고정한 셸 실행 도구를 만든다. LLM은 command만 고를 수 있고 cwd는 못 바꾼다."""

    @tool("shell_exec")
    def _bound(command: str) -> str:
        """주어진 디렉터리(고정됨)에서 셸 명령을 실행하고 exit 코드와 표준출력/에러를 반환한다. 60초 넘으면 중단한다."""
        return _shell_exec(command, cwd)

    return _bound
