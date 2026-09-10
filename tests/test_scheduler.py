import asyncio

from backend import db, main, scheduler


def test_healthcheck_uses_each_project_target_url(monkeypatch):
    target_url = "http://todo.test:9100/health"
    calls: list[str] = []
    monkeypatch.setattr(
        db,
        "list_projects",
        lambda: [{"id": 1, "status": "done", "repo_path": "/srv/todo", "target_url": target_url}],
    )
    monkeypatch.setattr(
        scheduler,
        "healthcheck",
        lambda url: calls.append(url) or (True, "status=200"),
    )
    monkeypatch.setattr(db, "add_episode", lambda project_id, summary: None)

    scheduler._healthcheck_job()

    assert calls == [target_url]


def test_scheduler_start_is_singleton_and_stop_shuts_it_down(monkeypatch):
    class FakeScheduler:
        def __init__(self):
            self.running = False
            self.jobs = []
            self.shutdown_called = False

        def add_job(self, *args, **kwargs):
            self.jobs.append((args, kwargs))

        def start(self):
            self.running = True

        def shutdown(self, wait=True):
            self.shutdown_called = True
            self.running = False

    monkeypatch.setattr(scheduler, "BackgroundScheduler", FakeScheduler)
    monkeypatch.setattr(scheduler, "_scheduler", None)

    first = scheduler.start_scheduler()
    second = scheduler.start_scheduler()

    assert first is second
    assert len(first.jobs) == 2
    scheduler.stop_scheduler()
    assert first.shutdown_called is True


def test_app_lifespan_stops_scheduler(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(main, "start_scheduler", lambda: calls.append("start"))
    monkeypatch.setattr(main, "stop_scheduler", lambda: calls.append("stop"))

    async def run_lifespan():
        async with main._lifespan(main.app):
            calls.append("serve")

    asyncio.run(run_lifespan())

    assert calls == ["start", "serve", "stop"]
