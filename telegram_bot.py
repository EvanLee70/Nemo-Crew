from __future__ import annotations

import os
import time

import requests

from backend.agents._common import settings

API_BASE = settings.api_base
RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 2
POLL_INTERVAL_SECONDS = 5


def extract_idea(update: dict) -> tuple[int, str] | None:
    message = update.get("message")
    if not message or "text" not in message:
        return None
    chat = message.get("chat")
    if not isinstance(chat, dict) or "id" not in chat:
        return None
    chat_id = chat["id"]
    text = message["text"].strip()
    if not text:
        return None
    return chat_id, text


def _telegram_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{token}/{method}"


def _request_with_retry(method: str, url: str, **kwargs):
    request = getattr(requests, method)
    last_error: Exception | None = None
    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = request(url, **kwargs)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last_error = exc
            if attempt + 1 < RETRY_ATTEMPTS:
                time.sleep(RETRY_DELAY_SECONDS)
    assert last_error is not None
    raise last_error


def _json_body(response) -> dict:
    body = response.json()
    if not isinstance(body, dict) or body.get("ok") is False:
        raise ValueError("응답 형식이 올바르지 않습니다.")
    return body


def send_message(token: str, chat_id: int, text: str) -> bool:
    try:
        _request_with_retry(
            "post",
            _telegram_url(token, "sendMessage"),
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
    except (requests.RequestException, ValueError):
        return False
    return True


def _wait_for_job(token: str, api_base: str, job_id: str) -> dict:
    while True:
        response = _request_with_retry(
            "get",
            f"{api_base}/api/status/{job_id}",
            timeout=10,
        )
        status = _json_body(response)
        if status.get("state") in ("done", "failed"):
            return status
        time.sleep(POLL_INTERVAL_SECONDS)


def _process_update(token: str, api_base: str, update: dict) -> bool:
    parsed = extract_idea(update)
    if not parsed:
        return True
    chat_id, text = parsed
    try:
        response = _request_with_retry(
            "post",
            f"{api_base}/api/chat",
            json={"text": text},
            timeout=10,
        )
        data = _json_body(response)
        reply = data.get("reply") or data.get("message") or data.get("detail") or "처리 중 문제가 생겼습니다."
        if not send_message(token, chat_id, reply):
            raise RuntimeError("텔레그램 응답 전송 실패")
        if data.get("intent") != "new_idea" or "job_id" not in data:
            return True

        status = _wait_for_job(token, api_base, data["job_id"])
        if status["state"] == "done":
            final_reply = f"완성! {status.get('repo_path') or ''}"
        else:
            final_reply = f"실패했어요.\n{(status.get('log') or '')[-500:]}"
        if not send_message(token, chat_id, final_reply):
            raise RuntimeError("텔레그램 최종 응답 전송 실패")
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        print(f"업데이트 {update.get('update_id')} 처리 실패: {exc}")
        return False
    return True


def poll_forever(token: str, api_base: str | None = None) -> None:
    api_base = (api_base or API_BASE).rstrip("/")
    offset = None
    while True:
        params: dict = {"timeout": 30}
        if offset is not None:
            params["offset"] = offset
        try:
            response = _request_with_retry(
                "get",
                _telegram_url(token, "getUpdates"),
                params=params,
                timeout=35,
            )
            updates = _json_body(response).get("result", [])
            if not isinstance(updates, list):
                raise ValueError("업데이트 목록이 올바르지 않습니다.")
        except requests.RequestException as exc:
            print(f"텔레그램 폴링 실패: {exc}")
            time.sleep(RETRY_DELAY_SECONDS)
            continue
        except ValueError as exc:
            print(f"텔레그램 응답 해석 실패: {exc}")
            time.sleep(RETRY_DELAY_SECONDS)
            continue

        for update in updates:
            if not isinstance(update, dict) or not isinstance(update.get("update_id"), int):
                continue
            if not _process_update(token, api_base, update):
                time.sleep(RETRY_DELAY_SECONDS)
                break
            # 처리에 성공했을 때만 다음 업데이트를 확인한다. 실패한 업데이트는
            # 같은 offset으로 다음 폴링에서 다시 받아 메시지 유실을 막는다.
            offset = update["update_id"] + 1


if __name__ == "__main__":
    poll_forever(settings.telegram_bot_token)
