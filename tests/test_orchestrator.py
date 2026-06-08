"""Tests for HAI orchestrator end-to-end pipeline."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from engine.orchestrator import HAIOrchestrator, run
from engine.router import TaskType


@pytest.fixture
def sample_repo() -> Path:
    with tempfile.TemporaryDirectory(prefix="hai_orch_") as tmp:
        repo = Path(tmp)
        (repo / "main.py").write_text(
            "def calculate_tax(amount):\n"
            "    if amount is None:\n"
            "        return 0\n"
            "    return amount * 0.1\n",
            encoding="utf-8",
        )
        (repo / "test_main.py").write_text(
            "from main import calculate_tax\n\n"
            "def test_calculate_tax():\n"
            "    assert calculate_tax(100) == 10\n"
            "    assert calculate_tax(None) == 0\n",
            encoding="utf-8",
        )
        yield repo


@pytest.mark.asyncio
async def test_orchestrator_run(sample_repo: Path) -> None:
    orchestrator = HAIOrchestrator(sample_repo, use_vllm=False)
    result = await orchestrator.run("fix the bug in calculate_tax()")
    assert result.task_type == TaskType.FIX
    assert result.attempts >= 1
    assert len(result.code) > 0


@pytest.mark.asyncio
async def test_orchestrator_route_build(sample_repo: Path) -> None:
    orchestrator = HAIOrchestrator(sample_repo, use_vllm=False)
    result = await orchestrator.run("add a new function for formatting currency")
    assert result.task_type == TaskType.BUILD


@pytest.mark.asyncio
async def test_run_convenience(sample_repo: Path) -> None:
    result = await run("fix calculate_tax", str(sample_repo))
    assert result.route_confidence > 0


@pytest.mark.asyncio
async def test_orchestrator_extracts_context(sample_repo: Path) -> None:
    orchestrator = HAIOrchestrator(sample_repo, use_vllm=False)
    result = await orchestrator.run("fix the bug in calculate_tax()")
    assert result.context is not None
    assert result.context.symbol_name == "calculate_tax"
