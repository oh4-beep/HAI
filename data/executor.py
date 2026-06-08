"""Subprocess test runner for validation during data generation and verify loop."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from loguru import logger


class TestFramework(str, Enum):
    PYTEST = "pytest"
    JEST = "jest"
    CARGO = "cargo"
    GO = "go"
    NODE_TEST = "node_test"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TestRunResult:
    """Result of running tests in a repository."""

    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    framework: TestFramework
    command: list[str]
    timed_out: bool = False


DEFAULT_TIMEOUT_SECONDS = 30


def detect_test_framework(repo_path: Path) -> TestFramework:
    """Auto-detect the test framework used by a repository."""
    repo_path = repo_path.resolve()

    if (repo_path / "Cargo.toml").exists():
        return TestFramework.CARGO
    if (repo_path / "go.mod").exists():
        return TestFramework.GO

    package_json = repo_path / "package.json"
    if package_json.exists():
        try:
            content = package_json.read_text(encoding="utf-8")
            if '"jest"' in content or "jest" in content:
                return TestFramework.JEST
        except OSError:
            pass
        return TestFramework.NODE_TEST

    # Python indicators
    if (repo_path / "pytest.ini").exists() or (repo_path / "pyproject.toml").exists():
        return TestFramework.PYTEST
    if list(repo_path.rglob("test_*.py")) or list(repo_path.rglob("*_test.py")):
        return TestFramework.PYTEST

    return TestFramework.UNKNOWN


def build_test_command(framework: TestFramework, repo_path: Path) -> list[str]:
    """Build the test command for a given framework."""
    del repo_path
    match framework:
        case TestFramework.PYTEST:
            return ["python", "-m", "pytest", "--tb=short", "-q", "--no-header"]
        case TestFramework.JEST:
            return ["npx", "--yes", "jest", "--passWithNoTests", "--forceExit"]
        case TestFramework.NODE_TEST:
            return ["node", "--test"]
        case TestFramework.CARGO:
            return ["cargo", "test", "--quiet"]
        case TestFramework.GO:
            return ["go", "test", "./..."]
        case TestFramework.UNKNOWN:
            return ["python", "-m", "pytest", "--tb=short", "-q", "--no-header"]


def run_tests(
    repo_path: Path | str,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    framework: TestFramework | None = None,
) -> TestRunResult:
    """Run tests in a repository and return structured results."""
    repo = Path(repo_path).resolve()
    fw = framework or detect_test_framework(repo)
    command = build_test_command(fw, repo)

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    logger.debug("Running tests: {} in {}", " ".join(command), repo)

    try:
        proc = subprocess.run(
            command,
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return TestRunResult(
            passed=proc.returncode == 0,
            exit_code=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            framework=fw,
            command=command,
            timed_out=False,
        )
    except subprocess.TimeoutExpired as exc:
        logger.warning("Test run timed out after {}s in {}", timeout, repo)
        return TestRunResult(
            passed=False,
            exit_code=-1,
            stdout=exc.stdout or "",
            stderr=exc.stderr or "Test run timed out",
            framework=fw,
            command=command,
            timed_out=True,
        )
    except FileNotFoundError as exc:
        logger.error("Test runner not found: {}", exc)
        return TestRunResult(
            passed=False,
            exit_code=-1,
            stdout="",
            stderr=str(exc),
            framework=fw,
            command=command,
            timed_out=False,
        )
    except OSError as exc:
        logger.error("Failed to run tests in {}: {}", repo, exc)
        return TestRunResult(
            passed=False,
            exit_code=-1,
            stdout="",
            stderr=str(exc),
            framework=fw,
            command=command,
            timed_out=False,
        )


def tests_fail_with_mutation(
    repo_path: Path,
    original_passed: bool,
    mutated_passed: bool,
) -> bool:
    """Check if a mutation validly broke tests (original passes, mutated fails)."""
    return original_passed and not mutated_passed
