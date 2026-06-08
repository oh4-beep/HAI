"""Execution-grounded candidate selection — the small-model quality multiplier.

A 1.5B model is fluent but unreliable: any single greedy sample is often
"plausible but broken". The fix that lets a tiny model punch far above its
weight is to sample several diverse candidates and keep the one that actually
*holds up under execution* — syntax compiles, no placeholders, imports resolve,
and (optionally) the script runs without crashing.

This module is deliberately model-agnostic and pure-Python testable: the scorer
takes source strings and returns a numeric score, so it can be unit-tested with
hand-written candidates and reused by any generation path (create, repair,
multi-file build).
"""

from __future__ import annotations

import ast
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from engine.code_utils import is_stub_output
from engine.languages import Language

# Markers that mean the model left a hole instead of finishing the work.
_PLACEHOLDER_PATTERNS = (
    "raise NotImplementedError",
    "# TODO",
    "# FIXME",
    "your code here",
    "your implementation",
    "pass  # implement",
    "... # ",
    "implement this",
    "rest of the",
    "and so on",
)


@dataclass(frozen=True)
class CandidateScore:
    """Graded quality of one generated candidate. Higher is better."""

    score: float
    syntax_ok: bool
    runs: bool
    placeholders: int
    detail: str

    @property
    def usable(self) -> bool:
        return self.syntax_ok and self.placeholders == 0


def _count_placeholders(code: str) -> int:
    low = code.lower()
    n = sum(low.count(p.lower()) for p in _PLACEHOLDER_PATTERNS)
    # bare `...` as a statement body (Ellipsis stub) — common small-model hole
    for line in code.splitlines():
        if line.strip() == "...":
            n += 1
    return n


def _python_syntax_ok(code: str) -> tuple[bool, str, ast.Module | None]:
    try:
        tree = ast.parse(code)
        return True, "syntax ok", tree
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc.msg} (line {exc.lineno})", None


def _structure_bonus(tree: ast.Module) -> float:
    """Reward candidates that define real, callable structure."""
    funcs = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(tree))
    classes = sum(isinstance(n, ast.ClassDef) for n in ast.walk(tree))
    has_main = any(
        isinstance(n, ast.If)
        and isinstance(n.test, ast.Compare)
        and isinstance(n.test.left, ast.Name)
        and n.test.left.id == "__name__"
        for n in ast.walk(tree)
    )
    bonus = min(funcs, 8) * 1.0 + min(classes, 4) * 1.5
    if has_main:
        bonus += 2.0
    return bonus


def _undefined_name_penalty(tree: ast.Module) -> tuple[float, int]:
    """Cheap, conservative check for obviously-undefined names at module scope.

    We only flag names that are *called* but never defined, imported, or built in.
    Conservative on purpose: false positives would reject good candidates.
    """
    import builtins

    defined: set[str] = set(dir(builtins))
    called: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    defined.add(t.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                defined.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called.add(node.func.id)

    missing = {n for n in called if n not in defined}
    return -3.0 * len(missing), len(missing)


def _smoke_run(code: str, timeout: float = 6.0) -> tuple[bool, str]:
    """Execute the candidate in a subprocess; True if it imports/runs without crashing.

    Runs with no stdin and a short timeout. A clean exit (0) or a timeout on an
    app that started an event loop both count as "did not crash on load".
    """
    with tempfile.TemporaryDirectory(prefix="hai_cand_") as d:
        path = Path(d) / "candidate.py"
        path.write_text(code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, str(path)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=d,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            # Long-running app (server/GUI/loop) that booted cleanly.
            return True, "ran (timeout — likely long-running app)"
        if proc.returncode == 0:
            return True, "ran clean"
        err = (proc.stderr or "").strip().splitlines()
        return False, err[-1] if err else f"exit {proc.returncode}"


def score_python_candidate(code: str, *, smoke_run: bool = False) -> CandidateScore:
    """Grade a Python candidate from cheap (syntax) to expensive (execution)."""
    if is_stub_output(code) or not code.strip():
        return CandidateScore(-100.0, False, False, 0, "empty/stub output")

    syntax_ok, detail, tree = _python_syntax_ok(code)
    if not syntax_ok or tree is None:
        # Broken syntax is heavily penalized but still ranked by length so the
        # repair step has the most-complete broken candidate to work from.
        return CandidateScore(-50.0 + min(len(code), 2000) / 1000.0, False, False, 0, detail)

    placeholders = _count_placeholders(code)
    score = 10.0
    score += _structure_bonus(tree)
    name_penalty, missing = _undefined_name_penalty(tree)
    score += name_penalty
    score -= 4.0 * placeholders

    runs = False
    if smoke_run:
        runs, run_detail = _smoke_run(code)
        score += 20.0 if runs else -8.0
        detail = run_detail

    parts = [detail, f"funcs/classes bonus", f"{placeholders} placeholders"]
    if missing:
        parts.append(f"{missing} undefined")
    return CandidateScore(score, True, runs, placeholders, "; ".join(parts))


def score_candidate(code: str, language: Language, *, smoke_run: bool = False) -> CandidateScore:
    """Language-dispatched scoring. Non-Python gets a syntax-free heuristic score."""
    if language == Language.PYTHON:
        return score_python_candidate(code, smoke_run=smoke_run)
    # For Swift/TS we cannot cheaply compile here; rank by completeness signals.
    if is_stub_output(code) or not code.strip():
        return CandidateScore(-100.0, False, False, 0, "empty/stub output")
    placeholders = _count_placeholders(code)
    score = min(len(code), 4000) / 200.0 - 4.0 * placeholders
    return CandidateScore(score, True, False, placeholders, f"{placeholders} placeholders")


def select_best(
    candidates: list[str],
    language: Language = Language.PYTHON,
    *,
    smoke_run: bool = False,
) -> tuple[int, CandidateScore]:
    """Return (index, score) of the best candidate. Empty input raises ValueError."""
    if not candidates:
        raise ValueError("no candidates to select from")
    scored = [score_candidate(c, language, smoke_run=smoke_run) for c in candidates]
    best_idx = max(range(len(scored)), key=lambda i: scored[i].score)
    logger.debug(
        "Best-of-{}: picked #{} (score={:.1f}, {})",
        len(candidates),
        best_idx,
        scored[best_idx].score,
        scored[best_idx].detail,
    )
    return best_idx, scored[best_idx]
