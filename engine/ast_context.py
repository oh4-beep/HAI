"""AST-aware surgical context extraction for HAI-1.0.

Replaces dumb RAG with structurally relevant code extraction via RepoGraph.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from loguru import logger

from engine.repo_graph import ExtractedContext, RepoGraph


from engine.context_budget import max_context_tokens


def format_context(ctx: ExtractedContext, max_tokens_approx: int | None = None) -> str:
    """Format extracted context as a compact string for specialist prompts.

    Uses ~4 chars per token as a rough heuristic for truncation.
    """
    budget = max_tokens_approx if max_tokens_approx is not None else max(500, max_context_tokens() // 4000)
    max_chars = budget * 4
    parts = [
        f"## Function: {ctx.symbol_name}",
        f"## File: {ctx.file_path}",
        ctx.function_node,
    ]

    if ctx.callees:
        parts.append("## Called functions:")
        parts.extend(ctx.callees[:5])

    if ctx.callers:
        parts.append("## Callers:")
        parts.extend(ctx.callers[:5])

    if ctx.tests:
        parts.append("## Related tests:")
        parts.extend(ctx.tests[:3])

    if ctx.imports:
        parts.append("## Imports:")
        parts.extend(ctx.imports[:5])

    text = "\n\n".join(parts)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n... [truncated]"
    return text


def format_context_dict(ctx: ExtractedContext) -> dict[str, object]:
    """Return structured context dict for JSON serialization."""
    return {
        "function_node": ctx.function_node,
        "callees": ctx.callees,
        "callers": ctx.callers,
        "tests": ctx.tests,
        "imports": ctx.imports,
        "symbol_name": ctx.symbol_name,
        "file_path": ctx.file_path,
    }


class ASTContextEngine:
    """High-level AST context engine wrapping RepoGraph."""

    def __init__(self, repo_path: str | Path) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.graph = RepoGraph(self.repo_path)

    def index(self, force: bool = False) -> None:
        """Index the repository."""
        self.graph.index(force=force)

    def extract(self, symbol_name: str) -> ExtractedContext | None:
        """Extract surgical context for a symbol."""
        return self.graph.extract(symbol_name)

    def extract_for_request(self, user_request: str, task_type: str = "fix") -> ExtractedContext | None:
        """Extract context based on user request text."""
        return self.graph.extract_for_request(user_request, task_type)

    def update(self, file_path: str | Path) -> None:
        """Incrementally update after a file change."""
        self.graph.update(file_path)

    def to_prompt_context(self, ctx: ExtractedContext | None) -> str:
        """Convert context to prompt-ready string."""
        if ctx is None:
            return "No specific symbol context available."
        return format_context(ctx)

    def to_json(self, ctx: ExtractedContext | None) -> str:
        """Serialize context to JSON."""
        if ctx is None:
            return "{}"
        return json.dumps(format_context_dict(ctx), indent=2)


def build_context_engine(repo_path: str | Path) -> ASTContextEngine:
    """Factory for ASTContextEngine."""
    engine = ASTContextEngine(repo_path)
    engine.index()
    return engine
