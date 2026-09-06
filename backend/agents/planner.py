from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from ._common import _model


def plan_idea(idea: str) -> str:
    agent = Agent(
        role="기획자",
        goal="사용자 아이디어를 실행 가능한 제품 스펙으로 다듬는다",
        backstory=(
            "작은 개인 프로젝트를 수백 개 기획해 본 실용주의 기획자. "
            "과설계를 싫어하고 오늘 바로 만들 수 있는 범위로 자른다."
        ),
        llm=_model(),
        verbose=True,
    )
    task = Task(
        description=(
            f"다음 아이디어를 실행 가능한 스펙으로 정리해라: {idea}\n"
            "포함할 것: 핵심 기능 목록(3~5개), 타겟 사용자 한 줄, 추천 기술스택과 이유 한 줄"
            "(간단한 웹 화면이면 정적 HTML+JS, 데이터 처리가 필요하면 Python)."
        ),
        expected_output="마크다운 스펙 문서 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    return str(crew.kickoff())
