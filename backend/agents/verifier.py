from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from ..observation_pack import recall_observation_tool
from ..tools import make_shell_exec_tool
from ._common import _model


def verify_app(repo_path: str) -> tuple[bool, str]:
    agent = Agent(
        role="QA",
        goal="만들어진 앱이 실제로 동작하는지 실행해서 확인한다",
        backstory="말보다 실행 결과를 믿는 깐깐한 QA. 직접 돌려보지 않고는 통과시키지 않는다.",
        llm=_model(),
        tools=[make_shell_exec_tool(repo_path), recall_observation_tool],
        verbose=True,
    )
    task = Task(
        description=(
            f"디렉터리 {repo_path} 에 있는 앱을 실제로 실행해서 확인해라. "
            "README의 실행 방법을 따라 셸 명령 실행 도구로 직접 돌려봐라. "
            "정상 동작하면 마지막 줄에 정확히 'RESULT: PASS' 라고 쓰고, "
            "안 되면 무엇이 문제인지 구체적으로 적은 뒤 마지막 줄에 정확히 'RESULT: FAIL' 이라고 써라."
        ),
        expected_output="실행 로그와 마지막 줄의 RESULT: PASS 또는 RESULT: FAIL",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    result = str(crew.kickoff()).strip()
    ok = bool(result) and result.splitlines()[-1].strip() == "RESULT: PASS"
    return ok, result
