"""Multi-file project builder — one prompt → a complete, runnable project.

The single-file path handles "make snake.py". But the real goal is "build me a
FastAPI todo API with sqlite and tests" — which is several files that must agree
with each other and pass the project's own test suite. This module plans the
file list, builds each file (reusing the best-of-N turbo composer), then verifies
the whole thing by running the generated tests.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from loguru import logger

from engine.router import TaskType
from engine.specialists import SpecialistPool, build_plan_prompt
from engine.turbo import compose_file
from engine.workspace import ProjectWorkspace

# Phrases that signal a project rather than a single script.
_MULTIFILE_SIGNALS = (
    "api", "fastapi", "flask", "django", "rest", "backend", "endpoint",
    "with tests", "and tests", "unit test", "test suite", "pytest",
    "sqlite", "database", "models", "package", "microservice", "crud api",
    "web service", "web app with", "project with", "multiple files",
)


@dataclass(frozen=True)
class FileSpec:
    filename: str
    description: str


@dataclass
class ProjectResult:
    ok: bool
    primary_file: str
    files: list[tuple[str, bool]] = field(default_factory=list)
    tests_passed: bool = False
    tests_ran: bool = False
    message: str = ""


def wants_multifile(description: str, *, default_max: int = 6) -> bool:
    """Heuristic: does this request describe a multi-file project?"""
    low = description.lower()
    hits = sum(1 for s in _MULTIFILE_SIGNALS if s in low)
    # "X and tests" or "X with tests" is a strong, common multi-file tell.
    if re.search(r"\b(and|with|plus|including)\b.*\btests?\b", low):
        hits += 1
    return hits >= 1


_FILE_LINE = re.compile(
    r"^[\s\-\*\d\.\)]*([A-Za-z0-9_./]+\.(?:py|txt|md|cfg|toml|ini|json))\s*[:\-–]\s*(.+)$"
)


def parse_file_plan(text: str, *, max_files: int = 6) -> list[FileSpec]:
    """Parse 'path: description' lines from a model plan, robust to prose/bullets."""
    specs: list[FileSpec] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        m = _FILE_LINE.match(raw.strip())
        if not m:
            continue
        name = m.group(1).strip()
        desc = m.group(2).strip().rstrip(".")
        # guard against absolute/escaping paths BEFORE normalizing
        if name.startswith("/") or ".." in name:
            continue
        if name.startswith("./"):
            name = name[2:]
        if not name or name in seen:
            continue
        seen.add(name)
        specs.append(FileSpec(name, desc))
        if len(specs) >= max_files:
            break
    return specs


_PLAN_SYSTEM = (
    "You are HAI-Architect. Given a project request, list the files to create.\n"
    "Output ONLY lines in the form `path/to/file.py: one-line purpose`.\n"
    "Rules: relative paths only; put tests in test_*.py; include every file needed "
    "to run; keep it minimal (2-6 files); no prose, no code, no markdown."
)


async def plan_files(
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    *,
    max_files: int = 6,
) -> list[FileSpec]:
    """Ask the model for a file plan; fall back to a sensible default on failure."""
    from engine.chatml import chat_prompt

    prompt = chat_prompt(_PLAN_SYSTEM, f"Project request:\n{description}\n\nList the files:")
    specialist = pool.get(TaskType.BUILD)
    raw = await specialist.generate(prompt)
    specs = parse_file_plan(raw, max_files=max_files)
    if specs:
        logger.info("Project plan: {}", ", ".join(s.filename for s in specs))
        return specs
    # Fallback: a minimal app + test pair so a project still gets built.
    logger.warning("Plan parse empty — falling back to app.py + test_app.py")
    return [
        FileSpec("app.py", description),
        FileSpec("test_app.py", f"pytest tests for the app described as: {description}"),
    ]


def _run_project_tests(ws: ProjectWorkspace, test_files: list[str]) -> tuple[bool, bool, str]:
    """Run the generated tests. Returns (ran, passed, output)."""
    if not test_files:
        return False, False, "no tests to run"
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=short", *test_files],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(ws.root),
        )
    except subprocess.TimeoutExpired:
        return True, False, "tests timed out"
    except OSError as exc:
        return False, False, str(exc)
    out = (proc.stdout or "") + (proc.stderr or "")
    return True, proc.returncode == 0, out[-1500:]


async def build_project(
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    *,
    max_files: int = 6,
) -> ProjectResult:
    """Plan → build each file (best-of-N) → run the project's tests."""
    specs = await plan_files(description, ws, pool, max_files=max_files)

    # Build non-test files first so tests have something to import.
    specs = sorted(specs, key=lambda s: s.filename.startswith("test_") or "/test" in s.filename)

    built: list[tuple[str, bool]] = []
    test_files: list[str] = []
    primary = specs[0].filename if specs else "app.py"

    for spec in specs:
        # Give each file the whole project's intent plus its specific job.
        file_desc = f"{spec.description}\n\n(Part of project: {description})"
        result = await compose_file(file_desc, spec.filename, ws, pool=pool, max_attempts=3)
        ok = bool(result.code) and result.lint_ok
        built.append((spec.filename, ok))
        if spec.filename.startswith("test_") or spec.filename.endswith("_test.py"):
            test_files.append(spec.filename)
        else:
            if primary.startswith("test_"):
                primary = spec.filename
        logger.info("Built {} (ok={})", spec.filename, ok)

    ran, passed, test_out = _run_project_tests(ws, test_files)

    files_ok = all(ok for _, ok in built)
    ok = files_ok and (passed if ran else True)

    n = len(built)
    parts = [f"Built {n} file{'s' if n != 1 else ''}: " + ", ".join(f for f, _ in built)]
    if ran:
        parts.append("✓ tests pass" if passed else f"⚠ tests failing:\n{test_out[-600:]}")
    if not files_ok:
        broken = ", ".join(f for f, o in built if not o)
        parts.append(f"⚠ files with issues: {broken}")
    message = "\n".join(parts) + "\n\nType **run** or `pytest` to verify."

    return ProjectResult(
        ok=ok,
        primary_file=primary,
        files=built,
        tests_passed=passed,
        tests_ran=ran,
        message=message,
    )
