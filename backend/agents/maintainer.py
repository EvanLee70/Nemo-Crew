from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from ..observation_pack import recall_observation_tool
from ..tools import make_shell_exec_tool
from ._common import _model
from .builder import build_app


def fix_bug(repo_path: str, bug_report: str) -> str:
    """버그 리포트를 셸 실행 도구로 재현해 수정 스펙을 작성한 뒤, 기존 build_app으로 패치를 적용한다."""
    agent = Agent(
        role="유지보수",
        goal="버그를 재현하고 정확한 수정 스펙을 작성한다",
        backstory="증상만 보고 고치지 않는다. 항상 먼저 재현해서 원인을 확인하는 신중한 유지보수 담당자.",
        llm=_model(),
        tools=[make_shell_exec_tool(repo_path), recall_observation_tool],
        verbose=True,
    )
    task = Task(
        description=(
            f"디렉터리 {repo_path} 의 앱에서 다음 버그 리포트를 셸 실행 도구로 재현해 확인하고, "
            f"수정 스펙을 작성해라:\n{bug_report}"
        ),
        expected_output="재현 결과와 구체적인 수정 스펙 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    fix_spec = str(crew.kickoff())
    return build_app(fix_spec, "", repo_path=repo_path)
