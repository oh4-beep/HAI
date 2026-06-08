"""HAI Turbo Composer — plan → scaffold → generate → lint → micro-repair.

Small model + surgical pipeline beats raw generation. This is the core speed/quality
leap: we don't ask a 1.5B model to be Opus — we orchestrate it like a senior engineer.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from engine.candidates import score_python_candidate
from engine.code_utils import ensure_valid_python_indent, extract_full_file_code
from engine.game_templates import get_template, match_template
from engine.languages import Language
from engine.router import TaskType
from engine.specialists import (
    GenerationConfig,
    SpecialistPool,
    build_create_prompt,
    build_plan_prompt,
    build_repair_prompt,
)
from engine.static_lint import lint_python
from engine.workspace import ProjectWorkspace


def _best_of_n() -> int:
    """Number of diverse candidates to sample on the first build attempt."""
    try:
        return max(1, int(os.environ.get("HAI_BEST_OF", "1")))
    except ValueError:
        return 1


# Temperature ladder for candidate diversity — first stays near-greedy for a
# strong baseline, later ones explore for a candidate that the greedy miss.
_CANDIDATE_TEMPS = (0.15, 0.45, 0.7, 0.9)


@dataclass(frozen=True)
class TurboResult:
    code: str
    source: str  # "template" | "ai" | "template+ai" | "repair"
    attempts: int
    lint_ok: bool
    smoke_ok: bool
    plan: str = ""


def _validate_syntax(code: str, path: Path) -> tuple[bool, str]:
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"
    path.write_text(code, encoding="utf-8")
    try:
        import py_compile

        py_compile.compile(str(path), doraise=True)
    except Exception as exc:
        return False, str(exc)
    return True, "OK"


def _runtime_smoke(path: Path, inputs: str = "rock\nn\n5\n") -> tuple[bool, str]:
    """Quick run — GUI apps get import-only check."""
    code = path.read_text(encoding="utf-8")
    gui_markers = ("customtkinter", "tkinter", "PyQt", "PySide", "wx")
    if any(m in code for m in gui_markers):
        return _import_smoke(path)

    try:
        proc = subprocess.run(
            [sys.executable, str(path)],
            input=inputs,
            capture_output=True,
            text=True,
            timeout=3,
            cwd=str(path.parent),
        )
        err = (proc.stderr or "") + (proc.stdout or "")
        if proc.returncode != 0 and ("Traceback" in err or "Error" in err):
            return False, err[-1200:]
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "Program timed out — likely hung or waiting for input"
    except OSError as exc:
        return False, str(exc)


def _import_smoke(path: Path) -> tuple[bool, str]:
    """Verify GUI module: parse, compile, and check widget APIs exist."""
    code = path.read_text(encoding="utf-8")
    script = f"""
import ast, py_compile, importlib, sys
path = {str(path)!r}
src = open(path).read()
ast.parse(src)
py_compile.compile(path, doraise=True)
# Catch invalid customtkinter APIs at class-instantiation time
if 'customtkinter' in src:
    import customtkinter as ctk
    bad = ['CTkListbox', 'CTkText']
    for name in bad:
        if name in src and not hasattr(ctk, name):
            raise AttributeError(f'customtkinter has no {{name}}')
print('ok')
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=8,
            cwd=str(path.parent),
        )
        if proc.returncode != 0:
            return False, (proc.stderr or proc.stdout or "")[-1200:]
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "Import smoke timed out"
    except OSError as exc:
        return False, str(exc)


async def _plan(description: str, filename: str, pool: SpecialistPool) -> str:
    """Fast planning pass (~128 tokens) — structure before code."""
    if os.environ.get("HAI_SKIP_PLAN", "").lower() in ("1", "true"):
        return ""
    prompt = build_plan_prompt(filename, description)
    specialist = pool.get(TaskType.BUILD)
    raw = await specialist.generate(prompt)
    plan = raw.strip()[:800]
    logger.debug("Plan: {}", plan[:120])
    return plan


async def _generate(
    filename: str,
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    plan: str = "",
    scaffold: str = "",
    error_context: str = "",
    config: GenerationConfig | None = None,
) -> str:
    context_parts = [f"Project: {ws.root}"]
    files = ws.list_files()
    if files:
        context_parts.append("Existing: " + ", ".join(str(f) for f in files[:8]))
    if plan:
        context_parts.append(f"## Plan (follow exactly):\n{plan}")
    if scaffold:
        context_parts.append(
            "## Reference scaffold (adapt to request, fix any issues):\n```python\n"
            + scaffold[:2000]
            + "\n```"
        )
    desc = description
    if error_context:
        desc = (
            f"{description}\n\nFAILED ATTEMPT — fix ALL issues:\n{error_context}\n"
            "Output the COMPLETE corrected file. Every variable must be defined."
        )
    prompt = build_create_prompt(filename, desc, "\n".join(context_parts))
    specialist = pool.get(TaskType.BUILD)
    raw = await specialist.generate(prompt, config=config)
    return ensure_valid_python_indent(extract_full_file_code(raw))


async def _generate_best(
    filename: str,
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    plan: str = "",
    scaffold: str = "",
    n: int = 1,
) -> str:
    """Sample N diverse candidates and return the best by execution-grounded score.

    For a small model this is the single biggest quality lever: one greedy draft
    is often subtly broken, but the best of several — ranked by what compiles,
    defines real structure, and has no placeholder holes — usually works.
    """
    if n <= 1:
        return await _generate(filename, description, ws, pool, plan=plan, scaffold=scaffold)

    candidates: list[str] = []
    for i in range(n):
        temp = _CANDIDATE_TEMPS[min(i, len(_CANDIDATE_TEMPS) - 1)]
        cfg = GenerationConfig(max_tokens=1536, temperature=temp)
        code = await _generate(
            filename, description, ws, pool, plan=plan, scaffold=scaffold, config=cfg
        )
        if code.strip() and not code.startswith("# HAI stub"):
            candidates.append(code)

    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0]

    scored = [(score_python_candidate(c), c) for c in candidates]
    best_score, best_code = max(scored, key=lambda sc: sc[0].score)
    logger.info(
        "Best-of-{}: chose candidate (score={:.1f}, {})",
        len(candidates),
        best_score.score,
        best_score.detail,
    )
    return best_code


async def _micro_repair(
    code: str,
    error: str,
    filename: str,
    pool: SpecialistPool,
) -> str:
    """Targeted repair — fixer on full file, not single function."""
    prompt = build_repair_prompt(code, error, filename)
    os.environ["HAI_USE_FIXER_ADAPTER"] = "1"
    try:
        specialist = pool.get(TaskType.FIX)
        raw = await specialist.generate(prompt)
        fixed = ensure_valid_python_indent(extract_full_file_code(raw))
        return fixed if fixed.strip() else code
    finally:
        os.environ.pop("HAI_USE_FIXER_ADAPTER", None)


async def compose_file(
    description: str,
    filename: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool | None = None,
    max_attempts: int = 2,
) -> TurboResult:
    """Turbo Composer pipeline — the main quality/speed engine."""
    target = ws.rel_path(filename)
    template = get_template(filename)
    matched = match_template(description)

    # FAST PATH: known pattern + high-confidence match → template instantly
    turbo_templates = os.environ.get("HAI_TURBO", "1").lower() not in ("0", "false", "no")
    if turbo_templates and template and matched == filename:
        ok, _ = _validate_syntax(template, target)
        lint = lint_python(template)
        smoke_ok, _ = _runtime_smoke(target) if ok else (False, "")
        if ok and lint.ok:
            logger.info("Turbo template hit: {}", filename)
            return TurboResult(
                code=template,
                source="template",
                attempts=0,
                lint_ok=True,
                smoke_ok=smoke_ok,
            )

    pool = pool or SpecialistPool(use_vllm=False)

    plan = await _plan(description, filename, pool)
    scaffold = template or ""
    code = ""
    last_error = ""
    source = "ai"

    n_candidates = _best_of_n()
    for attempt in range(1, max_attempts + 1):
        if attempt == 1 and not last_error and n_candidates > 1:
            # First clean attempt: best-of-N for the strongest possible draft.
            code = await _generate_best(
                filename, description, ws, pool,
                plan=plan, scaffold=scaffold, n=n_candidates,
            )
        else:
            code = await _generate(
                filename, description, ws, pool,
                plan=plan, scaffold=scaffold, error_context=last_error,
            )
        if not code.strip() or code.startswith("# HAI stub"):
            last_error = "Empty model output"
            continue

        ok, err = _validate_syntax(code, target)
        if not ok:
            last_error = err
            continue

        lint = lint_python(code)
        if not lint.ok:
            last_error = f"Static analysis:\n{lint.summary}"
            code = await _micro_repair(code, last_error, filename, pool)
            source = "repair"
            ok, err = _validate_syntax(code, target)
            if not ok:
                last_error = err
                continue
            lint = lint_python(code)

        target.write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
        smoke_ok, smoke_err = _runtime_smoke(target)
        if not smoke_ok:
            last_error = smoke_err
            code = await _micro_repair(code, smoke_err, filename, pool)
            source = "repair"
            target.write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
            smoke_ok, smoke_err = _runtime_smoke(target)
            if not smoke_ok:
                last_error = smoke_err
                continue

        return TurboResult(
            code=code,
            source=source,
            attempts=attempt,
            lint_ok=lint.ok,
            smoke_ok=smoke_ok,
            plan=plan,
        )

    # Final fallback: curated template — must pass gates
    if template:
        target.write_text(template, encoding="utf-8")
        lint = lint_python(template)
        smoke_ok, _ = _runtime_smoke(target) if lint.ok else (False, "")
        return TurboResult(
            code=template,
            source="template",
            attempts=max_attempts,
            lint_ok=lint.ok,
            smoke_ok=smoke_ok,
            plan=plan,
        )

    return TurboResult(
        code=code,
        source=source,
        attempts=max_attempts,
        lint_ok=False,
        smoke_ok=False,
        plan=plan,
    )
