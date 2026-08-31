import pytest

from backend.jobs import JobState, JobStore


def test_start_job_returns_running_job():
    store = JobStore()
    job = store.start_job()
    assert job.state == JobState.RUNNING
    assert store.get(job.id) is job


def test_start_job_raises_when_busy():
    store = JobStore()
    store.start_job()
    with pytest.raises(RuntimeError):
        store.start_job()


def test_finish_job_updates_state_and_clears_busy():
    store = JobStore()
    job = store.start_job()
    store.finish_job(job.id, JobState.DONE, repo_path="/srv/apps/x", log="ok")
    finished = store.get(job.id)
    assert finished.state == JobState.DONE
    assert finished.repo_path == "/srv/apps/x"
    assert store.is_busy() is False


def test_get_unknown_job_returns_none():
    store = JobStore()
    assert store.get("nope") is None
