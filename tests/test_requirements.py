from pathlib import Path


def test_runtime_and_test_requirements_are_version_pinned():
    for filename in ("requirements.txt", "requirements-dev.txt"):
        lines = (Path(__file__).parent.parent / filename).read_text(encoding="utf-8").splitlines()
        assert lines
        assert all("==" in line for line in lines if line.strip() and not line.lstrip().startswith("#"))
