import pytest
import requests

import telegram_bot

from telegram_bot import extract_idea


def test_extract_idea_returns_chat_id_and_text():
    update = {"message": {"chat": {"id": 123}, "text": "  할일 목록 웹앱  "}}
    result = extract_idea(update)
    assert result == (123, "할일 목록 웹앱")


def test_extract_idea_ignores_non_message_update():
    assert extract_idea({"edited_message": {}}) is None


def test_extract_idea_ignores_empty_text():
    update = {"message": {"chat": {"id": 1}, "text": "   "}}
    assert extract_idea(update) is None


class _Response:
    def __init__(self, body: dict, status_code: int = 200):
        self.body = body
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self.body


def test_poll_retries_the_same_update_without_losing_it(monkeypatch):
    updates = [{"update_id": 10, "message": {"chat": {"id": 1}, "text": "안녕"}}]
    get_calls = 0
    chat_calls = 0

    def fake_get(url, **kwargs):
        nonlocal get_calls
        get_calls += 1
        if get_calls <= 2:
            return _Response({"ok": True, "result": updates})
        raise RuntimeError("stop polling test")

    def fake_post(url, **kwargs):
        nonlocal chat_calls
        if url.endswith("/api/chat"):
            chat_calls += 1
            if chat_calls == 1:
                raise requests.ConnectionError("temporary API failure")
        return _Response({"ok": True, "result": {}})

    monkeypatch.setattr(telegram_bot.requests, "get", fake_get)
    monkeypatch.setattr(telegram_bot.requests, "post", fake_post)
    monkeypatch.setattr(telegram_bot, "RETRY_ATTEMPTS", 1)
    monkeypatch.setattr(telegram_bot, "RETRY_DELAY_SECONDS", 0)

    with pytest.raises(RuntimeError, match="stop polling test"):
        telegram_bot.poll_forever("token", api_base="http://localhost:8000")

    assert chat_calls == 2
