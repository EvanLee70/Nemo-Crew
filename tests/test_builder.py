from backend import main
from backend.agents import builder
from backend.jobs import JobStore
from backend.pipeline import PipelineResult
from backend.jobs import JobState


def test_same_idea_slug_gets_different_project_paths(monkeypatch, tmp_path):
    class FakeCrew:
        def __init__(self, *args, **kwargs):
            pass

        def kickoff(self):
            return "완료"

    monkeypatch.setattr(builder, "PRODUCTS_DIR", tmp_path)
    monkeypatch.setattr(builder, "Crew", FakeCrew)
    monkeypatch.setattr(builder, "_git_commit_all", lambda path: None)

    first = builder.build_app("spec", "", "같은-아이디어", project_id="project-1")
    second = builder.build_app("spec", "", "같은-아이디어", project_id="project-2")

    assert first != second
    assert first.endswith("같은-아이디어-project-1")
    assert second.endswith("같은-아이디어-project-2")


def test_main_passes_job_id_as_project_identifier(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "store", JobStore(tmp_path / "jobs.sqlite"))
    job = main.store.start_job(idea="새 아이디어")
    calls: dict = {}
    monkeypatch.setattr(main, "record_job_result", lambda job: None, raising=False)

    def fake_build_app(spec, previous_log, idea_slug, **kwargs):
        calls["project_id"] = kwargs["project_id"]
        return str(tmp_path / "repo")

    monkeypatch.setattr("backend.agents.build_app", fake_build_app)
    monkeypatch.setattr(
        main,
        "run_pipeline",
        lambda idea, plan_fn, build_fn, verify_fn: (
            build_fn("spec", ""),
            PipelineResult(JobState.FAILED, log="실패"),
        )[1],
    )
    monkeypatch.setattr("backend.episode_log.record_job_result", lambda job: None)

    main._run_job(job.id, "새 아이디어")

    assert calls["project_id"] == job.id
