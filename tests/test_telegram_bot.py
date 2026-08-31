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
