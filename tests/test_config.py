from types import SimpleNamespace

from backend import db, orchestrator


def test_settings_load_dotenv_and_resolve_project_paths(tmp_path):
    from backend.agents._common import Settings

    env_file = tmp_path / ".env"
    env_file.write_text(
        "CREW_MODEL=test-model\n"
        "PRODUCTS_DIR=products\n"
        "NEMO_CREW_DB=data/test.db\n"
        "NEMO_CREW_API=http://example.test:9000/\n",
        encoding="utf-8",
    )

    settings = Settings.from_env(env_file, environ={})

    assert settings.crew_model == "test-model"
    assert settings.products_dir == (tmp_path / "products").resolve()
    assert settings.db_path == (tmp_path / "data" / "test.db").resolve()
    assert settings.healthcheck_url == "http://example.test:9000/api/health"


def test_environment_overrides_dotenv(tmp_path):
    from backend.agents._common import Settings

    env_file = tmp_path / ".env"
    env_file.write_text("CREW_MODEL=dotenv-model\n", encoding="utf-8")

    settings = Settings.from_env(env_file, environ={"CREW_MODEL": "environment-model"})

    assert settings.crew_model == "environment-model"


def test_status_query_uses_configured_healthcheck_url(monkeypatch):
    target_url = "http://project.test:9100/health"
    calls: list[str] = []
    monkeypatch.setattr(
        orchestrator,
        "settings",
        SimpleNamespace(healthcheck_url=target_url),
        raising=False,
    )
    monkeypatch.setattr(
        orchestrator,
        "healthcheck",
        lambda url: calls.append(url) or (True, "status=200"),
    )

    result = orchestrator._handle_status_query("확인할게요.")

    assert calls == [target_url]
    assert result["intent"] == "status_query"


def test_database_uses_the_common_settings_path():
    from backend.agents._common import settings

    assert db.DB_PATH == settings.db_path
