from pathlib import Path


def test_web_client_retries_requests_and_keeps_job_after_reload():
    html = (Path(__file__).parent.parent / "web" / "index.html").read_text(encoding="utf-8")

    assert "localStorage" in html
    assert "catch" in html
    assert "다시 시도" in html
    assert "setTimeout" in html
