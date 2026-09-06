from __future__ import annotations

from crewai import Agent, Crew, Process, Task

from ._common import _model


def summarize_decision(text: str) -> str:
    """빌드/QA 결과를 값싼 모델로 한 줄 결정 요약으로 압축한다(에피소드 메모리 저장용)."""
    agent = Agent(
        role="기록관",
        goal="작업 결과를 한 줄 결정 요약으로 압축한다",
        backstory="장황한 로그에서 핵심 결정 한 줄만 남기는 간결한 기록관.",
        llm=_model(),
        verbose=False,
    )
    task = Task(
        description=f"다음 내용을 핵심만 담아 한 줄로 요약해라:\n{text}",
        expected_output="한 줄 요약 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    return str(crew.kickoff()).strip()
