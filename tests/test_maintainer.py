from backend.agents import maintainer


def test_fix_bug_passes_original_repo_path_to_builder(monkeypatch, tmp_path):
    repo_path = tmp_path / "original-repo"
    repo_path.mkdir()
    calls: dict[str, str] = {}

    class FakeCrew:
        def __init__(self, *args, **kwargs):
            pass

        def kickoff(self):
            return "수정 스펙"

    def fake_build_app(spec, previous_log, **kwargs):
        calls["spec"] = spec
        calls["repo_path"] = kwargs["repo_path"]
        return kwargs["repo_path"]

    monkeypatch.setattr(maintainer, "Crew", FakeCrew)
    monkeypatch.setattr(maintainer, "build_app", fake_build_app)

    result = maintainer.fix_bug(str(repo_path), "버튼 오류")

    assert result == str(repo_path)
    assert calls == {"spec": "수정 스펙", "repo_path": str(repo_path)}
