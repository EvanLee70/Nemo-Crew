from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from ._common import _model


def respond_to_feedback(feedback: str) -> str:
    """사용자 피드백/문의에 대한 응대 코멘트를 생성한다."""
    agent = Agent(
        role="고객지원",
        goal="사용자 피드백에 공감하며 다음 행동을 명확히 안내한다",
        backstory="불평도 칭찬도 진심으로 받아들이는 친절한 고객지원 담당자.",
        llm=_model(),
        verbose=True,
    )
    task = Task(
        description=f"다음 사용자 피드백/문의에 짧고 친절하게 응대하는 코멘트를 작성해라:\n{feedback}",
        expected_output="응대 코멘트 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    return str(crew.kickoff())
