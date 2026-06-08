"""Xcode project helpers — find targets, build verify."""

from __future__ import annotations

import subprocess
from pathlib import Path

from engine.workspace import ProjectWorkspace


def find_content_view(ws: ProjectWorkspace) -> Path | None:
    """Find ContentView.swift in the workspace (excludes build artifacts)."""
    skip = {".build", ".git", ".hai", "DerivedData", "ListApp", "TodoApp", "CounterApp"}
    candidates: list[Path] = []
    for p in ws.root.rglob("ContentView.swift"):
        if any(part.startswith(".") for part in p.parts):
            continue
        if any(s in p.parts for s in skip):
            continue
        try:
            candidates.append(p.relative_to(ws.root))
        except ValueError:
            continue
    # Prefer shallow paths (app target, not templates)
    candidates.sort(key=lambda p: len(p.parts))
    return candidates[0] if candidates else None


def xcode_scheme_name(xcodeproj: Path) -> str:
    return xcodeproj.stem


def xcode_build(ws: ProjectWorkspace, timeout: int = 180) -> tuple[bool, str]:
    """Build Xcode project for iOS Simulator."""
    xproj = ws.find_xcode_project()
    if xproj is None:
        return False, "No .xcodeproj in workspace"
    scheme = xcode_scheme_name(xproj)
    try:
        proc = subprocess.run(
            [
                "xcodebuild",
                "-project", str(xproj),
                "-scheme", scheme,
                "-destination", "generic/platform=iOS Simulator",
                "build",
                "CODE_SIGNING_ALLOWED=NO",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(ws.root),
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, out[-2500:]
    except FileNotFoundError:
        return False, "xcodebuild not found — install Xcode"
    except subprocess.TimeoutExpired:
        return False, "xcodebuild timed out"
    except OSError as exc:
        return False, str(exc)
