"""Integration test: best-of-N selection inside the turbo compose pipeline."""

import tempfile
from pathlib import Path

import pytest

import engine.turbo as turbo
from engine.workspace import ProjectWorkspace


@pytest.mark.asyncio
async def test_compose_file_best_of_n_picks_working_candidate(monkeypatch):
    monkeypatch.setenv("HAI_BEST_OF", "3")
    monkeypatch.setenv("HAI_TURBO", "0")  # skip template fast-path
    monkeypatch.setenv("HAI_SKIP_PLAN", "1")

    drafts = iter(
        [
            "def add(a, b)\n    return a + b\n",  # syntax error
            "def add(a, b):\n    raise NotImplementedError  # TODO\n",  # placeholder
            'def add(a, b):\n    return a + b\n\n\nif __name__ == "__main__":\n    print(add(2, 3))\n',
        ]
    )

    async def fake_generate(filename, description, ws, pool, plan="", scaffold="", error_context="", config=None):
        try:
            return next(drafts)
        except StopIteration:
            return "def add(a, b):\n    return a + b\n"

    monkeypatch.setattr(turbo, "_generate", fake_generate)

    with tempfile.TemporaryDirectory() as d:
        ws = ProjectWorkspace.open(Path(d))
        result = await turbo.compose_file(
            "add two numbers", "calc.py", ws, pool=object(), max_attempts=2
        )

    assert "NotImplementedError" not in result.code, "best-of-N picked the placeholder candidate"
    assert "return a + b" in result.code
    assert result.lint_ok
    assert result.smoke_ok


@pytest.mark.asyncio
async def test_best_of_n_default_is_single_shot(monkeypatch):
    """Without HAI_BEST_OF set, the first attempt is a single greedy draft."""
    monkeypatch.delenv("HAI_BEST_OF", raising=False)
    monkeypatch.setenv("HAI_TURBO", "0")
    monkeypatch.setenv("HAI_SKIP_PLAN", "1")

    calls = {"n": 0}

    async def fake_generate(filename, description, ws, pool, plan="", scaffold="", error_context="", config=None):
        calls["n"] += 1
        return 'def add(a, b):\n    return a + b\n\n\nif __name__ == "__main__":\n    print(add(1, 2))\n'

    monkeypatch.setattr(turbo, "_generate", fake_generate)

    with tempfile.TemporaryDirectory() as d:
        ws = ProjectWorkspace.open(Path(d))
        await turbo.compose_file("add", "calc.py", ws, pool=object(), max_attempts=1)

    assert calls["n"] == 1  # single-shot by default, no extra sampling cost
