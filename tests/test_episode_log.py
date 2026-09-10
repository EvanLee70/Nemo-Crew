from backend import db
from backend.episode_log import record_job_result
from backend.jobs import Job, JobState


def test_record_job_result_uses_the_common_job_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nemo_crew.db")
    monkeypatch.setattr(
        "backend.episode_log.summarize_decision",
        lambda text: f"요약: {text}",
    )

    record_job_result(
        Job(
            id="job_bug",
            kind="bug_report",
            idea="버튼 오류",
            state=JobState.FAILED,
            repo_path="/srv/apps/todo",
            log="재현 실패",
        )
    )

    project = db.list_projects()[0]
    assert project["idea"] == "버튼 오류"
    assert project["status"] == "failed"
    assert db.search_projects("버튼")[0]["repo_path"] == "/srv/apps/todo"
