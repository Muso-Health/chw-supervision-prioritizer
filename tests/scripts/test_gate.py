import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gate", ROOT / "scripts/gate.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load()


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    (root / "tests/test_old.py").write_text("def test_old():\n    pass\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "chore: start")
    return root


def test_changed_and_new_test_files_are_touched(repo: Path) -> None:
    (repo / "tests/test_old.py").write_text("def test_old():\n    assert True\n")
    (repo / "tests/deep").mkdir()
    (repo / "tests/deep/test_new.py").write_text("def test_new():\n    pass\n")
    (repo / "tests/support.py").write_text("X = 1\n")

    assert gate.touched_test_files(repo) == ["tests/deep/test_new.py", "tests/test_old.py"]


def test_full_runs_static_checks_then_the_whole_suite_on_four_workers() -> None:
    commands = gate.plan("full", [], 4)

    assert commands[:3] == gate.STATIC
    assert commands[-1] == [PY, "-m", "pytest", "-n", "4", "--dist", "worksteal"]


def test_fast_runs_unit_tests_in_parallel_and_touched_integration_serially() -> None:
    commands = gate.plan("fast", ["tests/test_x.py"], 4)

    assert [PY, "-m", "ruff", "format", "--check", "."] in commands
    assert commands[3] == [
        PY,
        "-m",
        "pytest",
        "-m",
        "not integration",
        "-n",
        "4",
        "--dist",
        "worksteal",
    ]
    assert commands[4] == [PY, "-m", "pytest", "-m", "integration", "tests/test_x.py"]


def test_fast_without_touched_files_skips_the_integration_step() -> None:
    assert len(gate.plan("fast", [], 4)) == 4


def test_a_failing_command_stops_the_gate(tmp_path: Path) -> None:
    code = gate.run_all([[PY, "-c", "raise SystemExit(3)"], [PY, "-c", "1/0"]], tmp_path)

    assert code == 3


def test_no_tests_collected_does_not_fail_the_gate(tmp_path: Path) -> None:
    assert gate.run_all([[PY, "-c", "raise SystemExit(5)"]], tmp_path) == 0


def test_a_repo_without_commits_touches_its_untracked_test_files(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    (root / "tests").mkdir(parents=True)
    (root / "tests/test_a.py").write_text("def test_a():\n    pass\n")
    _git(root, "init", "-q", "-b", "main")

    assert gate.touched_test_files(root) == ["tests/test_a.py"]
