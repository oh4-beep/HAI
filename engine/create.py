"""Create new files from natural language — the core CLI build workflow."""

from __future__ import annotations

import asyncio
import py_compile
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from engine.code_utils import ensure_valid_python_indent, extract_full_file_code
from engine.router import TaskType
from engine.specialists import SpecialistPool, build_create_prompt
from engine.workspace import ProjectWorkspace


@dataclass(frozen=True)
class CreateResult:
    """Result of creating a new file."""

    file_path: Path
    code: str
    syntax_ok: bool
    message: str
    task_type: str = "build"


def _validate_python(path: Path) -> tuple[bool, str]:
    """Check Python file compiles."""
    try:
        py_compile.compile(str(path), doraise=True)
        return True, "Syntax OK"
    except py_compile.PyCompileError as exc:
        return False, str(exc)


def parse_create_request(request: str) -> tuple[str | None, str]:
    """Parse 'create rps.py with rock paper scissors' into (filename, description)."""
    patterns = [
        r"create\s+(\S+\.\w+)\s+(?:with|that|to)\s+(.+)",
        r"create\s+(\S+\.\w+)\s*[:,-]\s*(.+)",
        r"create\s+(\S+\.\w+)\s+(.+)",
        r"make\s+(\S+\.\w+)\s+(?:with|that|for)\s+(.+)",
        r"write\s+(\S+\.\w+)\s+(.+)",
    ]
    for pat in patterns:
        m = re.search(pat, request.strip(), re.IGNORECASE | re.DOTALL)
        if m:
            return m.group(1), m.group(2).strip()
    return None, request.strip()


async def create_file(
    file_path: str | Path,
    description: str,
    workspace: ProjectWorkspace | None = None,
    prewarm: bool = True,
    overwrite: bool = False,
) -> CreateResult:
    """Generate code, write file, validate syntax."""
    ws = workspace or ProjectWorkspace.current()
    target = ws.rel_path(file_path)

    if target.exists() and not overwrite:
        return CreateResult(
            file_path=target,
            code="",
            syntax_ok=False,
            message=f"File already exists: {target}. Use --force to overwrite.",
        )

    target.parent.mkdir(parents=True, exist_ok=True)

    # Gather context from existing project files
    existing = ws.list_files()
    context_lines = [f"- {f}" for f in existing[:20]]
    context = "Existing project files:\n" + "\n".join(context_lines) if context_lines else "Empty project."

    pool = SpecialistPool(use_vllm=False)
    if prewarm:
        pool.prewarm()

    prompt = build_create_prompt(
        filename=target.name,
        description=description,
        context=context,
    )

    specialist = pool.get(TaskType.BUILD)
    raw = await specialist.generate(prompt)

    # Full-file extraction for BUILD (not single-function)
    code = ensure_valid_python_indent(extract_full_file_code(raw))

    if not code.strip() or code.startswith("# HAI stub"):
        return CreateResult(
            file_path=target,
            code=code,
            syntax_ok=False,
            message="Model generation failed. Set HAI_INFERENCE=mps and train checkpoint.",
        )

    if not code.endswith("\n"):
        code += "\n"

    target.write_text(code, encoding="utf-8")
    logger.info("Wrote {} ({} bytes)", target, len(code))

    ok, msg = _validate_python(target)
    return CreateResult(
        file_path=target,
        code=code,
        syntax_ok=ok,
        message=msg if ok else f"Wrote file but syntax error: {msg}",
        task_type="build",
    )


def run_file(
    file_path: str | Path,
    workspace: ProjectWorkspace | None = None,
    args: list[str] | None = None,
) -> int:
    """Run a Python file in the project directory."""
    ws = workspace or ProjectWorkspace.current()
    target = ws.rel_path(file_path)

    if not target.exists():
        logger.error("File not found: {}", target)
        return 1

    cmd = [sys.executable, str(target), *(args or [])]
    logger.info("Running: {}", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=ws.root)
    return proc.returncode


def run_create_sync(
    file_path: str | Path,
    description: str,
    workspace: ProjectWorkspace | None = None,
    overwrite: bool = False,
) -> CreateResult:
    """Synchronous wrapper for create_file."""
    return asyncio.run(
        create_file(
            file_path=file_path,
            description=description,
            workspace=workspace,
            overwrite=overwrite,
        )
    )
