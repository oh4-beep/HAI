"""Tests for AST context engine and RepoGraph."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from engine.ast_context import ASTContextEngine, format_context
from engine.repo_graph import RepoGraph


@pytest.fixture
def sample_repo() -> Path:
    with tempfile.TemporaryDirectory(prefix="hai_test_") as tmp:
        repo = Path(tmp)
        (repo / "main.py").write_text(
            "import os\n\n"
            "def calculate_tax(amount):\n"
            "    if amount is None:\n"
            "        return 0\n"
            "    return amount * 0.1\n\n"
            "def format_total(amount):\n"
            "    tax = calculate_tax(amount)\n"
            "    return amount + tax\n",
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


def test_repo_graph_index(sample_repo: Path) -> None:
    graph = RepoGraph(sample_repo)
    graph.index()
    symbols = graph.list_symbols()
    assert "calculate_tax" in symbols
    assert "format_total" in symbols


def test_repo_graph_extract(sample_repo: Path) -> None:
    graph = RepoGraph(sample_repo)
    ctx = graph.extract("calculate_tax")
    assert ctx is not None
    assert "calculate_tax" in ctx.function_node
    assert ctx.symbol_name == "calculate_tax"
    assert ctx.file_path == "main.py"


def test_repo_graph_extract_for_request(sample_repo: Path) -> None:
    graph = RepoGraph(sample_repo)
    ctx = graph.extract_for_request("fix the bug in calculate_tax()", "fix")
    assert ctx is not None
    assert ctx.symbol_name == "calculate_tax"


def test_repo_graph_incremental_update(sample_repo: Path) -> None:
    graph = RepoGraph(sample_repo)
    graph.index()

    main_file = sample_repo / "main.py"
    content = main_file.read_text(encoding="utf-8")
    main_file.write_text(
        content + "\ndef new_function():\n    return 42\n",
        encoding="utf-8",
    )
    graph.update("main.py")
    assert "new_function" in graph.list_symbols()


def test_ast_context_engine(sample_repo: Path) -> None:
    engine = ASTContextEngine(sample_repo)
    engine.index()
    ctx = engine.extract_for_request("fix calculate_tax")
    assert ctx is not None
    prompt_ctx = engine.to_prompt_context(ctx)
    assert "calculate_tax" in prompt_ctx
    assert len(format_context(ctx)) > 0


def test_ast_context_cache(sample_repo: Path) -> None:
    graph = RepoGraph(sample_repo)
    graph.index(force=True)
    cache_dir = sample_repo / ".hai_cache"
    assert cache_dir.exists()

    graph2 = RepoGraph(sample_repo)
    graph2.index()
    assert "calculate_tax" in graph2.list_symbols()
