from __future__ import annotations

import os
import time

import requests

API_BASE = os.getenv("NEMO_CREW_API", "http://127.0.0.1:8000")


def extract_idea(update: dict) -> tuple[int, str] | None:
    message = update.get("message")
    if not message or "text" not in message:
        return None
    chat_id = message["chat"]["id"]
    text = message["text"].strip()
    if not text:
        return None
    return chat_id, text


def _telegram_url(token: str, method: str) -> str:
    return f"https://api.telegram.org/bot{token}/{method}"


def send_message(token: str, chat_id: int, text: str) -> None:
    requests.post(
        _telegram_url(token, "sendMessage"),
        json={"chat_id": chat_id, "text": text},
        timeout=10,
    )


def poll_forever(token: str) -> None:
    offset = None
    while True:
        params: dict = {"timeout": 30}
        if offset is not None:
            params["offset"] = offset
        resp = requests.get(_telegram_url(token, "getUpdates"), params=params, timeout=35)
        for update in resp.json().get("result", []):
            offset = update["update_id"] + 1
            parsed = extract_idea(update)
            if not parsed:
                continue
            chat_id, idea = parsed
            r = requests.post(f"{API_BASE}/api/idea", json={"text": idea}, timeout=10)
            data = r.json()
            if "job_id" not in data:
                send_message(token, chat_id, data.get("message", "처리 중 문제가 생겼습니다."))
                continue
            job_id = data["job_id"]
            send_message(token, chat_id, "받았어요, 만들고 있어요...")
            status = {"state": "running"}
            while status["state"] not in ("done", "failed"):
                time.sleep(5)
                status = requests.get(f"{API_BASE}/api/status/{job_id}", timeout=10).json()
            if status["state"] == "done":
                send_message(token, chat_id, f"완성! {status['repo_path']}")
            else:
                send_message(token, chat_id, f"실패했어요.\n{(status.get('log') or '')[-500:]}")


if __name__ == "__main__":
    poll_forever(os.environ["TELEGRAM_BOT_TOKEN"])
