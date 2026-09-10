import pytest

from backend.jobs import JobState, JobStore


def test_start_job_returns_running_job(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job = store.start_job()
    assert job.state == JobState.RUNNING
    assert store.get(job.id) is job


def test_start_job_raises_when_busy(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    store.start_job()
    with pytest.raises(RuntimeError):
        store.start_job()


def test_finish_job_updates_state_and_clears_busy(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    job = store.start_job()
    store.finish_job(job.id, JobState.DONE, repo_path="/srv/apps/x", log="ok")
    finished = store.get(job.id)
    assert finished.state == JobState.DONE
    assert finished.repo_path == "/srv/apps/x"
    assert store.is_busy() is False


def test_get_unknown_job_returns_none(tmp_path):
    store = JobStore(tmp_path / "jobs.sqlite")
    assert store.get("nope") is None


def test_running_job_is_restored_after_store_restarts(tmp_path):
    db_path = tmp_path / "jobs.sqlite"
    first_store = JobStore(db_path)
    job = first_store.start_job(kind="new_idea", idea="할일 목록")

    restarted_store = JobStore(db_path)

    restored = restarted_store.get(job.id)
    assert restored is not None
    assert restored.state == JobState.RUNNING
    assert restored.kind == "new_idea"
    assert restored.idea == "할일 목록"
    assert restarted_store.is_busy() is True

    restarted_store.finish_job(job.id, JobState.DONE, repo_path="/srv/apps/todo")
    assert JobStore(db_path).is_busy() is False
