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


shell_exec = tool("셸 명령 실행")(_shell_exec)
