from __future__ import annotations

import os
import subprocess
from pathlib import Path

from crewai import Agent, Crew, Process, Task
from crewai_tools import FileWriterTool

from .tools import make_shell_exec_tool

PRODUCTS_DIR = Path(os.getenv("PRODUCTS_DIR", str(Path(__file__).resolve().parent.parent / "products")))


def _model() -> str:
    return os.getenv("CREW_MODEL", "gpt-4o-mini")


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


def build_app(spec: str, previous_log: str, idea_slug: str) -> str:
    repo_path = PRODUCTS_DIR / idea_slug
    repo_path.mkdir(parents=True, exist_ok=True)
    agent = Agent(
        role="엔지니어",
        goal="스펙대로 실제 동작하는 작은 앱을 만든다",
        backstory="빠르게 동작하는 것부터 만들고 다듬는 실용주의 엔지니어. 과설계를 하지 않는다.",
        llm=_model(),
        tools=[FileWriterTool(name="file_writer"), make_shell_exec_tool(str(repo_path))],
        verbose=True,
    )
    retry_note = f"\n\n이전 시도 QA 결과(고쳐야 함):\n{previous_log}" if previous_log else ""
    task = Task(
        description=(
            f"다음 스펙대로 {repo_path} 디렉터리 안에 실제로 동작하는 작은 앱을 만들어라:\n{spec}{retry_note}\n"
            "README.md에 실행 방법을 정확한 명령으로 적어라. 파일쓰기 도구와 셸 실행 도구를 써라. "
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


def verify_app(repo_path: str) -> tuple[bool, str]:
    agent = Agent(
        role="QA",
        goal="만들어진 앱이 실제로 동작하는지 실행해서 확인한다",
        backstory="말보다 실행 결과를 믿는 깐깐한 QA. 직접 돌려보지 않고는 통과시키지 않는다.",
        llm=_model(),
        tools=[make_shell_exec_tool(repo_path)],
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
