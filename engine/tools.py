"""Agent tools — read, write, search, run, lint. The hands of HAI."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from engine.languages import Language, detect_language, is_swift_path
from engine.patch import merge_code
from engine.static_lint import lint_python
from engine.swift_lint import lint_swift
from engine.workspace import ProjectWorkspace


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    output: str


def read_file(ws: ProjectWorkspace, path: str, start: int = 1, end: int | None = None) -> ToolResult:
    target = ws.rel_path(path)
    if not target.exists():
        return ToolResult(False, f"File not found: {path}")
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    end = end or len(lines)
    start = max(1, start)
    end = min(len(lines), end)
    if start > end:
        return ToolResult(False, "Invalid line range")
    numbered = "\n".join(f"{i:4d}| {lines[i-1]}" for i in range(start, end + 1))
    return ToolResult(True, numbered)


def write_file(ws: ProjectWorkspace, path: str, content: str, merge: bool = True) -> ToolResult:
    target = ws.rel_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if merge and target.exists() and not is_swift_path(path):
        original = target.read_text(encoding="utf-8", errors="replace")
        merged = merge_code(original, content)
        content = merged.code
    target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
    lint = lint_file(ws, path)
    if not lint.ok:
        return ToolResult(False, f"Wrote {path} but lint failed:\n{lint.output}")
    return ToolResult(True, f"Wrote {path} ({len(content)} bytes, merge={merge})")


def search_repo(ws: ProjectWorkspace, pattern: str, glob: str = "*.py") -> ToolResult:
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        return ToolResult(False, f"Invalid regex: {exc}")
    hits: list[str] = []
    for f in ws.list_files(glob):
        text = ws.rel_path(f).read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                hits.append(f"{f}:{i}: {line.strip()[:120]}")
                if len(hits) >= 30:
                    break
        if len(hits) >= 30:
            break
    if not hits:
        return ToolResult(True, "No matches.")
    return ToolResult(True, "\n".join(hits))


def list_dir(ws: ProjectWorkspace, subpath: str = ".") -> ToolResult:
    base = ws.rel_path(subpath)
    if not base.exists():
        return ToolResult(False, f"Not found: {subpath}")
    entries = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    lines = []
    for e in entries[:50]:
        kind = "d" if e.is_dir() else "f"
        lines.append(f"[{kind}] {e.name}")
    return ToolResult(True, "\n".join(lines) or "(empty)")


def run_file(ws: ProjectWorkspace, path: str, args: str = "", timeout: int = 8) -> ToolResult:
    """Run Python script or build Swift package."""
    if is_swift_path(path):
        return run_swift(ws, path, timeout=timeout)
    return run_python(ws, path, args=args, timeout=timeout)


def run_python(ws: ProjectWorkspace, path: str, args: str = "", timeout: int = 8) -> ToolResult:
    target = ws.rel_path(path)
    if not target.exists():
        return ToolResult(False, f"File not found: {path}")
    code = target.read_text(encoding="utf-8", errors="replace")
    gui = any(m in code for m in ("customtkinter", "tkinter", "PyQt", "PySide"))
    if gui:
        proc = subprocess.run(
            [sys.executable, "-c", f"import ast; ast.parse(open({str(target)!r}).read()); print('import-ok')"],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(ws.root),
        )
    else:
        cmd = [sys.executable, str(target)]
        if args.strip():
            cmd.extend(args.split())
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(ws.root),
        )
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 0
    return ToolResult(ok, out[-2000:] if out else ("OK" if ok else f"exit {proc.returncode}"))


def run_swift(ws: ProjectWorkspace, path: str, timeout: int = 120) -> ToolResult:
    """Build Swift package or typecheck single file."""
    from engine.ios_compose import _project_root_from_swift_path, _swift_build, _swift_typecheck

    project = _project_root_from_swift_path(path)
    if project and (ws.rel_path(project) / "Package.swift").exists():
        ok, out = _swift_build(ws, project)
        if ok:
            # Try running the executable on macOS
            exe = ws.rel_path(project) / ".build/debug" / project
            if exe.exists():
                try:
                    proc = subprocess.run(
                        [str(exe)],
                        capture_output=True,
                        text=True,
                        timeout=min(timeout, 10),
                        cwd=str(ws.root),
                    )
                    run_out = (proc.stdout or "") + (proc.stderr or "")
                    return ToolResult(True, f"Build OK\n{run_out[-500:]}")
                except (subprocess.TimeoutExpired, OSError):
                    return ToolResult(True, "Build OK (GUI app — run in Xcode Simulator)")
            return ToolResult(True, "Build OK — open in Xcode to run on simulator")
        return ToolResult(False, out)
    ok, out = _swift_typecheck(ws, path)
    return ToolResult(ok, out)


def lint_file(ws: ProjectWorkspace, path: str) -> ToolResult:
    target = ws.rel_path(path)
    if not target.exists():
        return ToolResult(False, f"File not found: {path}")
    code = target.read_text(encoding="utf-8", errors="replace")
    if is_swift_path(path):
        result = lint_swift(code)
        return ToolResult(result.ok, result.summary)
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return ToolResult(False, f"SyntaxError: {exc}")
    result = lint_python(code)
    return ToolResult(result.ok, result.summary)
