from __future__ import annotations

import subprocess
from pathlib import Path

from crewai import Agent, Crew, Process, Task

from ..observation_pack import recall_observation_tool
from ..tools import make_shell_exec_tool, make_write_and_run_tool
from ._common import PRODUCTS_DIR, _model


def build_app(
    spec: str,
    previous_log: str,
    idea_slug: str | None = None,
    *,
    repo_path: str | Path | None = None,
    project_id: str | None = None,
) -> str:
    if repo_path is None:
        if not idea_slug:
            raise ValueError("idea_slug 또는 repo_path가 필요합니다.")
        unique_slug = f"{idea_slug}-{project_id}" if project_id else idea_slug
        repo_path = PRODUCTS_DIR / unique_slug
    else:
        repo_path = Path(repo_path)
    repo_path.mkdir(parents=True, exist_ok=True)
    agent = Agent(
        role="엔지니어",
        goal="스펙대로 실제 동작하는 작은 앱을 만든다",
        backstory="빠르게 동작하는 것부터 만들고 다듬는 실용주의 엔지니어. 과설계를 하지 않는다.",
        llm=_model(),
        tools=[
            make_write_and_run_tool(str(repo_path)),
            make_shell_exec_tool(str(repo_path)),
            recall_observation_tool,
        ],
        verbose=True,
    )
    retry_note = f"\n\n이전 시도 QA 결과(고쳐야 함):\n{previous_log}" if previous_log else ""
    task = Task(
        description=(
            f"다음 스펙대로 {repo_path} 디렉터리 안에 실제로 동작하는 작은 앱을 만들어라:\n{spec}{retry_note}\n"
            "README.md에 실행 방법을 정확한 명령으로 적어라. write_and_run으로 파일을 쓰고, "
            "쓴 직후 바로 확인하고 싶으면 then_run에 검증 명령을 같이 넣어 왕복을 줄여라. "
            "파일 저장과 무관한 명령은 shell_exec을 써라. "
            "git 명령은 직접 실행하지 마라 — 저장은 이 함수가 따로 처리한다."
        ),
        expected_output="완료 보고 텍스트",
        agent=agent,
    )
    crew = Crew(agents=[agent], tasks=[task], process=Process.sequential)
    crew.kickoff()
    _git_commit_all(repo_path)
    return str(repo_path)


def _git_commit_all(repo_path: Path) -> None:
    """git 저장소 생성·커밋은 LLM 판단에 맡기지 않고 여기서 결정론적으로 처리한다."""
    if not (repo_path / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=repo_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo_path, check=True)
    result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_path)
    if result.returncode == 0:
        return
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Nemo-Crew",
            "-c",
            "user.email=nemo-crew@localhost",
            "commit",
            "-q",
            "-m",
            "feat: 크루가 생성/수정",
        ],
        cwd=repo_path,
        check=True,
    )
