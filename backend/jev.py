"""System One(Jev) 판정 호출 - 좁은 타입 판정 하나를 70~500ms 에 받는다.

채팅 모델이 아니다. 자유 텍스트를 만들지 않고 choice/score/noul 세 종류의 답만
돌려준다. 여러 질문을 한 요청에 담으면 병렬로 답한다(속개 팬아웃).

전송로 2개를 환경변수로 갈아끼운다 - 요청 바디는 동일하고 URL·키·모델ID만 다르다.
  typesafe   : https://api.typesafe.ai/v1/systemone       TYPESAFE_API_KEY   (조기접근 대기자 명단)
  openrouter : https://openrouter.ai/api/alpha/decisions  OPENROUTER_API_KEY (alpha, 예고 없이 바뀔 수 있음)
JEV_TRANSPORT 로 고정할 수 있고, 없으면 키가 있는 쪽을 자동으로 고른다.

표준 라이브러리만 쓴다 - myFin2SNS/backend/common/jev.py 와 같은 파일이다 (저장소가 독립이라 1회 복사).
모델이 돌려준 문자열은 검증을 통과하기 전에는 분기 키·경로·식별자로 쓰지 않는다.

참고 구현: ~/.claude/references/jev-ultrafast/jev_ultrafast/model.py (검증·백오프),
          myGitHub/jev-search/src/lib/typesafe.ts (오류 메시지 분류)
"""
from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request

# 전송로: (엔드포인트, 키 환경변수, 기본 모델ID)
TRANSPORTS = {
    "typesafe": ("https://api.typesafe.ai/v1/systemone", "TYPESAFE_API_KEY", "jev-latest"),
    "openrouter": ("https://openrouter.ai/api/alpha/decisions", "OPENROUTER_API_KEY", "~typesafe/jev-latest"),
}
INPUT_USD_PER_MTOK = 0.042   # 출력 토큰은 무료 (2026-09 조기접근 고시가)
_RETRY_STATUS = {429, 503, 529}
# 확률 합 허용 오차. 제공자가 소수 자리에서 반올림해 보내므로 0 이면 정상 응답도 막히고,
# 너무 느슨하면 한 항목이 통째로 빠진 응답을 놓친다. 실측 편차는 0.005 미만이라 그 4배로 둔다.
_SUM_TOLERANCE = 0.02


class JevError(RuntimeError):
    """호출 실패 또는 계약을 어긴 응답. 판정은 실행되지 않은 것으로 본다."""


def pick_transport(name: str = "") -> str:
    """쓸 전송로 이름을 고른다. 명시값 > JEV_TRANSPORT > 키가 있는 쪽 순."""
    name = (name or os.getenv("JEV_TRANSPORT", "")).strip()
    if name:
        if name not in TRANSPORTS:
            raise JevError(f"알 수 없는 전송로: {name} (가능: {', '.join(TRANSPORTS)})")
        return name
    for key in TRANSPORTS:
        if os.getenv(TRANSPORTS[key][1], "").strip():
            return key
    raise JevError("Jev 키가 없다. TYPESAFE_API_KEY 또는 OPENROUTER_API_KEY 를 설정할 것.")


def ask(state, questions: dict, *, transport: str = "", model: str = "",
        timeout: int = 25, retries: int = 3) -> dict:
    """state 를 questions 로 판정한다. 응답 전체({model, answers, usage})를 돌려준다.

    state: 문자열 / dict / 문자열 배열 (Jev 는 텍스트 전용)
    questions: {"질문키": {"type": "choice|score|noul", "instructions": ..., "criteria": ...}}
    """
    if not questions:
        raise JevError("questions 가 비어 있다.")
    name = pick_transport(transport)
    url, env_key, default_model = TRANSPORTS[name]
    key = os.getenv(env_key, "").strip()
    if not key:
        raise JevError(f"{env_key} 가 비어 있다 (전송로 {name}).")
    body = {"model": model or default_model, "state": state, "questions": questions}
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")

    for attempt in range(retries):
        request = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                parsed = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            if e.code in _RETRY_STATUS and attempt < retries - 1:
                time.sleep(0.5 * 2 ** attempt)
                continue
            # 본문에는 판정 대상이 되비쳐 있을 수 있어 상태코드만 남긴다.
            raise JevError(f"Jev 응답 HTTP {e.code} ({name}); 판정 미실행") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt < retries - 1:
                time.sleep(0.5 * 2 ** attempt)
                continue
            raise JevError(f"Jev 연결 실패 ({name}): {type(e).__name__}") from None
    else:  # pragma: no cover - 위 루프는 break 나 raise 로만 끝난다
        raise JevError("Jev 호출 소진")

    answers = parsed.get("answers")
    if not isinstance(answers, dict):
        raise JevError("응답에 answers 가 없다.")
    for qkey, question in questions.items():
        _validate(qkey, question, answers.get(qkey))
    return parsed


def cost_usd(usage: dict) -> float:
    """이번 호출 비용. OpenRouter 는 usage.cost 를 실값으로 주고, 없으면 고시가로 계산한다."""
    usage = usage or {}
    if isinstance(usage.get("cost"), (int, float)):
        return float(usage["cost"])
    return float(usage.get("input_tokens", 0)) * INPUT_USD_PER_MTOK / 1_000_000


def _finite01(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def _check_probabilities(qkey: str, answer: dict, ids: list) -> dict:
    probabilities = answer.get("probabilities")
    if not isinstance(probabilities, dict) or set(probabilities) != set(ids):
        raise JevError(f"[{qkey}] probabilities 키가 criteria 와 다르다.")
    if not all(_finite01(v) for v in probabilities.values()):
        raise JevError(f"[{qkey}] probabilities 에 0~1 밖의 값이 있다.")
    if abs(sum(probabilities.values()) - 1) > _SUM_TOLERANCE:
        raise JevError(f"[{qkey}] probabilities 합이 1 이 아니다.")
    return probabilities


def _validate(qkey: str, question: dict, answer) -> None:
    """계약을 어긴 응답이면 예외. 호출자가 answer 를 바로 분기에 써도 되도록 보장한다."""
    if not isinstance(answer, dict):
        raise JevError(f"[{qkey}] 답이 없다.")
    qtype = question.get("type")
    criteria = question.get("criteria")
    if qtype == "noul":
        if not _finite01(answer.get("noul")):
            raise JevError(f"[{qkey}] noul 이 0~1 이 아니다.")
        return
    if qtype == "choice":
        ids = list(criteria or {})
        probabilities = _check_probabilities(qkey, answer, ids)
        if answer.get("choice") not in ids:
            raise JevError(f"[{qkey}] criteria 에 없는 choice: {answer.get('choice')!r}")
        # 1e-6 은 부동소수 반올림만 흡수하는 여유다 — 동률 선택지를 오답으로 만들지 않기 위함.
        if probabilities[answer["choice"]] < max(probabilities.values()) - 1e-6:
            raise JevError(f"[{qkey}] choice 가 최대 확률 항목이 아니다.")
        return
    if qtype == "score":
        levels = list(criteria or [])
        _check_probabilities(qkey, answer, [str(i) for i in range(len(levels))])
        score = answer.get("score")
        if not (type(score) in (int, float) and math.isfinite(score) and 0 <= score <= len(levels) - 1):
            raise JevError(f"[{qkey}] score 가 0~{len(levels) - 1} 범위 밖이다.")
        return
    raise JevError(f"[{qkey}] 알 수 없는 질문 유형: {qtype!r}")
