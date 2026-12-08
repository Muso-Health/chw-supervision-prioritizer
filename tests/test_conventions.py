import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_contract_shaping_dependencies_are_pinned_exactly() -> None:
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    for name in ("fastapi", "pydantic", "starlette"):
        assert any(d.startswith(f"{name}==") for d in deps), name
    others = [d for d in deps if d.split("==")[0] not in ("fastapi", "pydantic", "starlette")]
    assert all(">=" in d for d in others)


def test_dockerfile_runs_uvicorn_as_a_non_root_user() -> None:
    text = (ROOT / "Dockerfile").read_text()
    assert "FROM python:3.12-slim" in text
    assert "--uid 10001 app" in text
    assert "USER app" in text
    assert "PYTHONPATH=/app/src" in text
    assert "PORT=8080" in text
    assert "uvicorn main:app" in text


def test_ci_is_read_only_and_runs_the_full_gate() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text()
    assert "contents: read" in text
    assert "secrets." not in text
    assert 'pip install -e ".[dev]"' in text
    assert "python scripts/gate.py full" in text


def test_claude_settings_deny_push_cloud_and_secrets() -> None:
    settings = json.loads((ROOT / ".claude/settings.json").read_text())
    deny = settings["permissions"]["deny"]
    for rule in ("Bash(git push:*)", "Bash(gcloud:*)", "Bash(rm -rf:*)", "Read(**/*.pem)"):
        assert rule in deny
    assert any(rule.startswith("Read(./.env") for rule in deny)


def test_claude_md_carries_the_repo_guard_and_git_rules() -> None:
    text = (ROOT / "CLAUDE.md").read_text()
    assert "chw-supervision-prioritizer" in text
    assert "REPO GUARD" in text
    for word in ("Co-Authored-By", "git push", "branch", "deploy"):
        assert word in text
