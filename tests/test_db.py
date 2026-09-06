from backend import db


def test_create_project_and_add_episode_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nemo_crew.db")

    project_id = db.create_project("할일 목록 웹앱", "/tmp/repo", "done")
    db.add_episode(project_id, "3회 시도 중 1회차에 성공")

    projects = db.list_projects()
    assert projects[0]["idea"] == "할일 목록 웹앱"
    assert projects[0]["repo_path"] == "/tmp/repo"


def test_search_projects_matches_keyword(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nemo_crew.db")
    db.create_project("할일 목록 웹앱", "/tmp/repo", "done")

    assert len(db.search_projects("할일")) == 1
    assert len(db.search_projects("존재하지-않는-키워드")) == 0


def test_search_projects_empty_db_returns_empty_list(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "nemo_crew.db")

    assert db.search_projects("아무거나") == []
