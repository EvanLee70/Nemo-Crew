from __future__ import annotations

import requests


def healthcheck(url: str, timeout: float = 5.0) -> tuple[bool, str]:
    """URL에 GET 요청을 보내 정상 응답인지 확인한다. 판단이 필요 없는 단순 핑이라 LLM을 쓰지 않는다."""
    try:
        resp = requests.get(url, timeout=timeout)
        return resp.status_code < 400, f"status={resp.status_code}"
    except requests.RequestException as exc:
        return False, f"오류: {exc}"
