from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from .agents._common import settings

DB_PATH = settings.db_path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idea TEXT NOT NULL,
    repo_path TEXT,
    target_url TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    decision_summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);
"""


def _ensure_schema(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(projects)")}
    if "target_url" not in columns:
        conn.execute("ALTER TABLE projects ADD COLUMN target_url TEXT")


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    _ensure_schema(conn)
    return conn


def create_project(
    idea: str,
    repo_path: str | None,
    status: str,
    target_url: str | None = None,
) -> int:
    with closing(_connect()) as conn:
        cur = conn.execute(
            "INSERT INTO projects (idea, repo_path, target_url, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (idea, repo_path, target_url, status, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        return cur.lastrowid


def add_episode(project_id: int, decision_summary: str) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            "INSERT INTO episodes (project_id, decision_summary, created_at) VALUES (?, ?, ?)",
            (project_id, decision_summary, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()


def list_projects() -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def search_projects(keyword: str) -> list[dict]:
    """과거 프로젝트를 아이디어 텍스트 키워드로 찾는다.

    최소 구현 RAG — crewai-tools의 벡터 검색 도구(DirectorySearchTool 등)는 임베딩 API
    호출·로컬 벡터DB 관리가 추가로 필요해 "예전에 비슷한 거 만들었나" 정도의 질의에는
    과설계다. LIKE 매칭으로 충분하므로 벡터DB를 새로 두지 않는다.
    """
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM projects WHERE idea LIKE ? ORDER BY id DESC",
            (f"%{keyword}%",),
        ).fetchall()
        return [dict(r) for r in rows]
