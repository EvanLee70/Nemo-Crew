from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from typing import Any

from crewai.hooks import before_llm_call
from crewai.tools import tool


THRESHOLD_BYTES = 10 * 1024
FULL_SENDS = 2
PLACEHOLDER_EXCERPT_BYTES = 1024
RECALL_MAX_BYTES = 16 * 1024
MAX_STORE_BYTES = 8 * 1024 * 1024

# 프로세스 전체가 공유하는 캡 있는 캐시. Nemo-Crew는 잡을 한 번에 하나만 순차
# 처리하는 상시 프로세스라 디스크 아카이브 없이도 충분하다 — 누적이 8MB를
# 넘으면 가장 오래된 관측부터 밀려난다(밀려난 뒤 recall하면 그냥 에러 문자열).
#
# 잡은 하나씩 순차 처리되지만(JobStore), 라우팅 매니저 크루는 그와 무관하게
# 요청 스레드에서 바로 kickoff되므로 백그라운드 잡 스레드와 동시에 이 store를
# 건드릴 수 있다 — 락 없이는 _store_bytes 집계가 실제 내용과 어긋날 수 있다.
_store: "OrderedDict[str, bytes]" = OrderedDict()
_store_bytes = 0
_store_lock = threading.Lock()


def _observation_id(tool_name: str, tool_call_id: str, content_hash: str) -> str:
    digest = hashlib.sha256(
        f"{tool_name}\0{tool_call_id}\0{content_hash}".encode("utf-8")
    ).hexdigest()
    return f"obs_{digest[:24]}"


def _remember(observation_id: str, encoded: bytes) -> None:
    global _store_bytes
    with _store_lock:
        if observation_id in _store:
            return
        _store[observation_id] = encoded
        _store_bytes += len(encoded)
        while _store_bytes > MAX_STORE_BYTES and len(_store) > 1:
            _, evicted = _store.popitem(last=False)
            _store_bytes -= len(evicted)


def _line_excerpt(text: str, budget_bytes: int, *, from_end: bool) -> str:
    lines = text.splitlines(keepends=True)
    selected: list[str] = []
    used = 0
    indices = range(len(lines) - 1, -1, -1) if from_end else range(len(lines))
    for index in indices:
        line = lines[index]
        line_bytes = len(line.encode("utf-8"))
        if used + line_bytes > budget_bytes:
            break
        if from_end:
            selected.insert(0, line)
        else:
            selected.append(line)
        used += line_bytes
    return "".join(selected)


def _placeholder_for(observation_id: str, tool_name: str, content: str) -> str:
    head_budget = PLACEHOLDER_EXCERPT_BYTES // 2
    tail_budget = PLACEHOLDER_EXCERPT_BYTES - head_budget
    head = _line_excerpt(content, head_budget, from_end=False)
    tail = _line_excerpt(content, tail_budget, from_end=True)
    total_bytes = len(content.encode("utf-8"))
    return (
        f"[대형 도구 결과 축약됨 — 첫 {FULL_SENDS}회 전송 뒤 자동 압축됨]\n"
        f"id={observation_id} tool={tool_name} original_bytes={total_bytes}\n"
        "복구: recall_observation 도구를 offset=0으로 호출해 원문을 이어 읽어라(next_offset으로 계속).\n"
        f"[앞부분]\n{head}"
        "[...중략...]\n"
        f"[뒷부분]\n{tail}"
    )


def _pack_large_tool_results(context: Any) -> None:
    """반복되는 대형 도구 결과를 몇 번 그대로 보낸 뒤 자리표시자로 바꾼다.

    CrewAI엔 Pi의 세션 재개 개념이 없다(태스크 하나가 끝나면 메시지 목록도
    사라진다) — 그래서 Pi의 ObservationPack과 달리 별도 전송횟수 상태를 안
    둔다. 매번 메시지 목록에서 "이 메시지 뒤에 assistant 메시지가 몇 개인지"를
    다시 세면 그게 곧 지금까지 이 메시지가 보내진 횟수다.

    네이티브 함수호출 루프(role="tool")만 대상으로 한다 — ReAct 폴백은 관측을
    assistant 메시지 텍스트에 섞어 넣어(`Observation: ...`) 안전하게 도려낼
    수 없고, Nemo-Crew 기본 모델은 함수호출을 지원해 이 경로를 쓰지 않는다.
    """
    messages = context.messages
    trailing_assistant_count = 0
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        role = message.get("role")
        if role == "assistant":
            trailing_assistant_count += 1
            continue
        if role != "tool":
            continue
        content = message.get("content")
        if not isinstance(content, str):
            continue
        encoded = content.encode("utf-8")
        if len(encoded) <= THRESHOLD_BYTES:
            continue
        if trailing_assistant_count < FULL_SENDS:
            continue
        tool_name = message.get("name") or "unknown"
        tool_call_id = message.get("tool_call_id") or ""
        content_hash = hashlib.sha256(encoded).hexdigest()
        observation_id = _observation_id(tool_name, tool_call_id, content_hash)
        _remember(observation_id, encoded)
        message["content"] = _placeholder_for(observation_id, tool_name, content)


before_llm_call(_pack_large_tool_results)


def _recall(observation_id: str, offset: int) -> str:
    data = _store.get(observation_id)
    if data is None:
        return f"error=알 수 없는 관측 id입니다(만료됐거나 존재한 적 없음): {observation_id}"
    if offset < 0 or offset > len(data):
        return f"error=offset이 범위를 벗어났습니다(0~{len(data)}): {offset}"
    chunk = data[offset : offset + RECALL_MAX_BYTES]
    while chunk and (chunk[-1] & 0xC0) == 0x80:
        chunk = chunk[:-1]
    next_offset = offset + len(chunk)
    eof = next_offset >= len(data)
    header = f"[recall id={observation_id} offset={offset} next_offset={next_offset} eof={eof}]"
    return f"{header}\n{chunk.decode('utf-8', errors='replace')}"


@tool("recall_observation")
def recall_observation_tool(id: str, offset: int = 0) -> str:
    """앞서 축약된 대형 도구 결과를 id와 바이트 오프셋으로 원문 그대로 다시 읽는다."""
    return _recall(id, offset)
