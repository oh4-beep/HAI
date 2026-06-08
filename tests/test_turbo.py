"""Tests for Turbo Composer template fast path."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from engine.game_templates import match_template
from engine.turbo import compose_file
from engine.workspace import ProjectWorkspace


def test_match_template_rps() -> None:
    assert match_template("rock paper scissors against computer") == "rps.py"


def test_match_template_tictactoe() -> None:
    assert match_template("tic tac toe vs computer") == "tictactoe.py"


@pytest.mark.asyncio
async def test_turbo_template_instant(tmp_path: Path) -> None:
    """Template fast path should succeed without model (HAI_TURBO=1)."""
    ws = ProjectWorkspace(root=tmp_path)
    result = await compose_file(
        "rock paper scissors game against the computer in python",
        "rps.py",
        ws,
        pool=None,
        max_attempts=0,
    )
    assert result.source == "template"
    assert result.lint_ok
    assert "random" in result.code
