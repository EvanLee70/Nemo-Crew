from __future__ import annotations

import re
import threading
from typing import Callable

from crewai import Agent, Crew, Process, Task

from . import db
from .agents import _model, fix_bug, healthcheck, respond_to_feedback
from .agents._common import settings
from .jobs import JobState

INTENTS = ("new_idea", "status_query", "bug_report", "feedback")
_INTENT_RE = re.compile(r"INTENT:\s*(new_idea|status_query|bug_report|feedback)", re.IGNORECASE)


def _specialist_agents() -> list[Agent]:
    """기존 3명(기획/생산/QA) + 신규 4명(마케팅/운용/유지보수/고객관리), 총 7개 부문 전문가.

    매니저(Process.hierarchical)가 role/backstory를 보고 자동으로 위임 대상을 고른다 —
    직접 if/keyword 라우팅을 짜지 않는다.
    """
    model = _model()
    return [
        Agent(
            role="기획자",
            goal="새 앱 아이디어 제안을 접수해 스펙으로 다듬을 준비를 한다",
            backstory="아이디어 접수 담당. 사용자가 새로운 앱을 만들어달라고 하면 이 사람이 받는다.",
            llm=model,
        ),
        Agent(
            role="엔지니어",
            goal="스펙대로 코드를 작성한다",
            backstory="코드 생산 담당. 채팅으로 직접 요청받지 않고 기획자를 거쳐 작업을 받는다.",
            llm=model,
        ),
        Agent(
            role="QA",
            goal="완성된 앱이 동작하는지 검증한다",
            backstory="검증 담당. 채팅으로 직접 요청받지 않고 엔지니어의 결과물을 받아 확인한다.",
            llm=model,
        ),
        Agent(
            role="마케터",
            goal="완성된 앱의 소개 문구를 다듬는다",
            backstory="완성된 결과물의 홍보 담당. 새 요청을 직접 접수하지 않는다.",
            llm=model,
        ),
        Agent(
            role="운용",
            goal="배포된 앱이 잘 살아있는지 상태를 확인해 알려준다",
            backstory="'잘 되고 있어?', '그거 아직 살아있어?' 같은 상태 질문 접수 담당.",
            llm=model,
        ),
        Agent(
            role="유지보수",
            goal="버그 신고를 접수해 재현하고 고친다",
            backstory="버그 신고, 오류 제보 접수 담당.",
            llm=model,
        ),
        Agent(
            role="고객지원",
            goal="사용자의 의견이나 피드백에 응대한다",
            backstory="칭찬, 불만, 건의 등 일반 피드백 접수 담당.",
            llm=model,
        ),
    ]


def _build_manager_crew(message: str) -> Crew:
    task = Task(
        description=(
            f"사용자 메시지: {message!r}\n"
            "이 메시지를 담당 전문가 한 명에게 위임해라. 위임받은 사람은 다음 형식으로 답한다:\n"
            "1번째 줄: 정확히 'INTENT: new_idea' 또는 'INTENT: status_query' 또는 "
            "'INTENT: bug_report' 또는 'INTENT: feedback' 중 하나만.\n"
            "2번째 줄부터: 사용자에게 보여줄 짧고 친절한 접수 확인 문장 1~2개."
        ),
        expected_output="1번째 줄 INTENT 라벨, 이후 접수 확인 문장",
    )
    return Crew(agents=_specialist_agents(), tasks=[task], process=Process.hierarchical, manager_llm=_model())


def _default_kickoff(message: str) -> str:
    return str(_build_manager_crew(message).kickoff())


def _parse_manager_result(result: str) -> tuple[str, str]:
    """매니저(위임받은 전문가) 응답에서 (의도 라벨, 사용자에게 보여줄 문구)를 분리한다."""
    match = _INTENT_RE.search(result)
    intent = match.group(1).lower() if match else "feedback"
    reply = _INTENT_RE.sub("", result, count=1).strip() or "확인했어요."
    return intent, reply


def _handle_new_idea(idea: str, reply: str) -> dict:
    from . import main  # 순환 참조 회피 — main이 이미 갖고 있는 store/_run_job/파이프라인을 그대로 재사용

    try:
        job = main.store.start_job(
            kind="new_idea",
            idea=idea,
            target_url=settings.healthcheck_url,
        )
    except RuntimeError:
        return {"intent": "new_idea", "reply": "지금 다른 작업을 처리하고 있어요. 끝나면 다시 말씀해주세요."}
    threading.Thread(target=main._run_job, args=(job.id, idea), daemon=True).start()
    return {"intent": "new_idea", "job_id": job.id, "reply": reply}


def _handle_status_query(reply: str) -> dict:
    ok, detail = healthcheck(settings.healthcheck_url)
    status_line = "서비스가 정상 동작 중이에요." if ok else f"서비스 상태 확인에 실패했어요 ({detail})."
    return {"intent": "status_query", "reply": f"{reply}\n{status_line}"}


def _handle_bug_report(message: str, reply: str) -> dict:
    from . import main

    projects = db.list_projects()
    target = projects[0] if projects else None
    if not target or not target.get("repo_path"):
        return {"intent": "bug_report", "reply": f"{reply}\n아직 접수된 프로젝트가 없어서 바로 고칠 대상이 없어요."}
    repo_path = target["repo_path"]

    try:
        job = main.store.start_job(
            kind="bug_report",
            idea=message,
            repo_path=repo_path,
            target_url=settings.healthcheck_url,
        )
    except RuntimeError:
        return {"intent": "bug_report", "reply": "지금 다른 작업을 처리하고 있어요. 끝나면 다시 말씀해주세요."}

    threading.Thread(
        target=_run_bug_job,
        args=(job.id, repo_path, message),
        daemon=True,
    ).start()
    return {
        "intent": "bug_report",
        "job_id": job.id,
        "reply": f"{reply}\n최근 프로젝트({repo_path})에서 재현·수정을 시작했어요.",
    }


def _record_job(job_id: str) -> None:
    from . import main
    from .episode_log import record_job_result

    job = main.store.get(job_id)
    if job is not None:
        try:
            record_job_result(job)
        except Exception:  # noqa: BLE001 — 기록 실패가 잡 상태를 되돌리면 안 된다
            pass


def _run_bug_job(job_id: str, repo_path: str, bug_report: str) -> None:
    from . import main

    try:
        fixed_repo_path = fix_bug(repo_path, bug_report)
    except Exception as exc:  # noqa: BLE001 — 백그라운드 수정 실패를 영속 상태로 남긴다
        main.store.finish_job(job_id, JobState.FAILED, log=f"오류: {exc}")
    else:
        main.store.finish_job(
            job_id,
            JobState.DONE,
            repo_path=fixed_repo_path or repo_path,
            log="버그 수정 완료",
        )
    _record_job(job_id)


def _handle_feedback(message: str, reply: str) -> dict:
    try:
        comment = respond_to_feedback(message)
    except Exception:  # noqa: BLE001 — 응대 코멘트 생성 실패 시 매니저의 접수 확인 문구로 대체
        comment = reply
    return {"intent": "feedback", "reply": comment}


def route_message(message: str, *, kickoff: Callable[[str], str] | None = None) -> dict:
    """사용자 메시지를 매니저(Process.hierarchical)가 판단해 7개 전문가 중 하나로 위임하고,
    그 결과 라벨에 따라 실제 처리(새 아이디어/상태확인/버그수정/피드백응대)를 라우팅한다."""
    kickoff = kickoff or _default_kickoff
    intent, reply = _parse_manager_result(kickoff(message))

    if intent == "new_idea":
        return _handle_new_idea(message, reply)
    if intent == "status_query":
        return _handle_status_query(reply)
    if intent == "bug_report":
        return _handle_bug_report(message, reply)
    return _handle_feedback(message, reply)
