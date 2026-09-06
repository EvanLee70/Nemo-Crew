from __future__ import annotations

from pathlib import Path

from crewai import Agent, Crew, Process, Task

from ._common import _model


def polish_readme(repo_path: str) -> str:
    """완성된 앱의 README를 더 매력적인 문구로 다듬어 같은 파일에 덮어쓴다."""
    readme_path = Path(repo_path) / "README.md"
    original = readme_path.read_text(encoding="utf-8-sig") if readme_path.exists() else ""
    agent = Agent(
        role="마케터",
        goal="완성된 앱의 README/랜딩 문구를 사용자에게 매력적으로 다듬는다",
        backstory="짧고 명확한 소개 문구를 잘 쓰는 실용주의 마케터. 과장하지 않는다.",
        llm=_model(),
        verbose=True,
    )
    task = Task(
        description=(
            "다음 README를 더 매력적이고 명확한 문구로 다듬어라. "
            f"실행 방법 등 기존 정보(사실관계)는 절대 바꾸지 마라:\n{original}"
        ),
        expected_output="다듬어진 마크다운 README 전체 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    polished = str(crew.kickoff())
    readme_path.write_text(polished, encoding="utf-8-sig")
    return polished
