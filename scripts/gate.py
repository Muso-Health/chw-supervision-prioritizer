"""The commit gates, so there is no judgment about what to run.

    python scripts/gate.py fast   # while working, before each commit
    python scripts/gate.py full   # before the work is reported as done (and in CI)

fast: ruff, mypy, every unit test (parallel), and the integration tests of the test files
changed in the working tree (uncommitted or untracked), serially.
full: ruff, mypy and the entire suite over parallel workers.
"""

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

PY = sys.executable
STATIC = [
    [PY, "-m", "ruff", "check", "."],
    [PY, "-m", "ruff", "format", "--check", "."],
    [PY, "-m", "mypy", "src", "tests", "scripts"],
]


def _git(repo: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return [line for line in done.stdout.splitlines() if line]


def touched_test_files(repo: Path) -> list[str]:
    """Test modules changed in the working tree (uncommitted or untracked) and still
    present, sorted."""
    has_head = (
        subprocess.run(
            ["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=repo, capture_output=True
        ).returncode
        == 0
    )
    changed = _git(repo, "diff", "--name-only", "HEAD") if has_head else []
    paths = {*changed, *_git(repo, "ls-files", "--others", "--exclude-standard")}
    return sorted(
        p
        for p in paths
        if p.startswith("tests/")
        and Path(p).name.startswith("test_")
        and p.endswith(".py")
        and (repo / p).exists()
    )


def plan(mode: str, touched: Sequence[str], workers: int) -> list[list[str]]:
    parallel = ["-n", str(workers), "--dist", "worksteal"]
    if mode == "full":
        return [*STATIC, [PY, "-m", "pytest", *parallel]]
    commands = [*STATIC, [PY, "-m", "pytest", "-m", "not integration", *parallel]]
    if touched:
        commands.append([PY, "-m", "pytest", "-m", "integration", *touched])
    return commands


NO_TESTS_COLLECTED = 5


def _tolerates_no_tests(command: Sequence[str]) -> bool:
    """Only the touched-files integration step may collect nothing: those files may hold no
    integration test. Any other step exiting 5 is a failure."""
    return list(command[1:3]) == ["-m", "pytest"] and "integration" in command


def run_all(commands: Sequence[Sequence[str]], cwd: Path) -> int:
    """Runs each command directly (never through a shell, so no pipe can hide an exit code)
    and returns the first failing code, always non-zero for a failure."""
    for command in commands:
        print("$", " ".join(command[1:] if command[0] == PY else command), flush=True)
        code = subprocess.run(command, cwd=cwd).returncode
        if code == 0 or (code == NO_TESTS_COLLECTED and _tolerates_no_tests(command)):
            continue
        return code if code > 0 else 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("mode", choices=["fast", "full"])
    parser.add_argument("--workers", type=int, default=4, help="pytest workers (default 4)")
    args = parser.parse_args(argv)
    root = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel")[0])
    touched = touched_test_files(root) if args.mode == "fast" else []
    code = run_all(plan(args.mode, touched, args.workers), cwd=root)
    print("GATE PASSED" if code == 0 else f"GATE FAILED ({code})")
    return code


if __name__ == "__main__":
    sys.exit(main())
