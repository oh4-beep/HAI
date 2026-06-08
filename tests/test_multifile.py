"""Tests for the multi-file project builder."""

import tempfile
from pathlib import Path

import pytest

import engine.multifile as multifile
from engine.multifile import FileSpec, parse_file_plan, wants_multifile
from engine.workspace import ProjectWorkspace


def test_wants_multifile_positive():
    assert wants_multifile("build me a FastAPI todo API with sqlite and tests")
    assert wants_multifile("a flask backend with a database")
    assert wants_multifile("python package with unit tests")


def test_wants_multifile_negative():
    assert not wants_multifile("make a snake game")
    assert not wants_multifile("create rps.py for rock paper scissors")
    assert not wants_multifile("write a fibonacci function")


def test_parse_file_plan_extracts_specs():
    text = """\
Here is the plan:
- app.py: FastAPI application with todo endpoints
* models.py: SQLAlchemy models for tasks
1. test_app.py: pytest tests for the endpoints
some trailing prose that should be ignored
"""
    specs = parse_file_plan(text)
    names = [s.filename for s in specs]
    assert names == ["app.py", "models.py", "test_app.py"]
    assert "FastAPI" in specs[0].description


def test_parse_file_plan_rejects_unsafe_paths_and_dupes():
    text = "/etc/passwd: bad\n../escape.py: bad\napp.py: good\napp.py: dupe\n"
    specs = parse_file_plan(text)
    assert [s.filename for s in specs] == ["app.py"]


def test_parse_file_plan_caps_files():
    text = "\n".join(f"f{i}.py: file {i}" for i in range(20))
    assert len(parse_file_plan(text, max_files=4)) == 4


@pytest.mark.asyncio
async def test_build_project_end_to_end_tests_pass(monkeypatch):
    """One request → module + test file → the generated test suite passes."""

    async def fake_plan(description, ws, pool, *, max_files=6):
        return [
            FileSpec("calc.py", "add two numbers"),
            FileSpec("test_calc.py", "tests for calc"),
        ]

    file_bodies = {
        "calc.py": "def add(a, b):\n    return a + b\n",
        "test_calc.py": "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
    }

    class FakeTurbo:
        def __init__(self, code):
            self.code = code
            self.lint_ok = True
            self.smoke_ok = True
            self.source = "ai"
            self.attempts = 1

    async def fake_compose(description, filename, ws, pool=None, max_attempts=3):
        body = file_bodies[filename]
        ws.rel_path(filename).write_text(body, encoding="utf-8")
        return FakeTurbo(body)

    monkeypatch.setattr(multifile, "plan_files", fake_plan)
    monkeypatch.setattr(multifile, "compose_file", fake_compose)

    with tempfile.TemporaryDirectory() as d:
        ws = ProjectWorkspace.open(Path(d))
        result = await multifile.build_project("calc api with tests", ws, pool=object())

    # tests_passed proves calc.py was created and importable by test_calc.py
    assert result.ok
    assert result.tests_ran
    assert result.tests_passed
    assert ("calc.py", True) in result.files
    assert ("test_calc.py", True) in result.files


@pytest.mark.asyncio
async def test_build_project_reports_failing_tests(monkeypatch):
    async def fake_plan(description, ws, pool, *, max_files=6):
        return [FileSpec("calc.py", "broken"), FileSpec("test_calc.py", "tests")]

    bodies = {
        "calc.py": "def add(a, b):\n    return a - b\n",  # wrong
        "test_calc.py": "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
    }

    class FakeTurbo:
        def __init__(self, code):
            self.code, self.lint_ok, self.smoke_ok, self.source, self.attempts = code, True, True, "ai", 1

    async def fake_compose(description, filename, ws, pool=None, max_attempts=3):
        ws.rel_path(filename).write_text(bodies[filename], encoding="utf-8")
        return FakeTurbo(bodies[filename])

    monkeypatch.setattr(multifile, "plan_files", fake_plan)
    monkeypatch.setattr(multifile, "compose_file", fake_compose)

    with tempfile.TemporaryDirectory() as d:
        ws = ProjectWorkspace.open(Path(d))
        result = await multifile.build_project("calc with tests", ws, pool=object())

    assert result.tests_ran
    assert not result.tests_passed
    assert not result.ok
