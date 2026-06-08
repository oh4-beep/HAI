"""Detect project kind so HAI never applies todo templates to habit trackers."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from engine.workspace import ProjectWorkspace
from engine.xcode import find_content_view
from engine.xcode_scaffolds import scaffold_habit_tracker, write_xcode_scaffold

ProjectKind = Literal["habit_tracker", "todo_app", "generic_ios", "python"]

_SKIP_PARTS = {".build", ".git", ".hai", "DerivedData", "ListApp", "TodoApp", "CounterApp"}


def _rglob_swift(ws: ProjectWorkspace, name: str) -> Path | None:
    for path in ws.root.rglob(name):
        if any(s in path.parts for s in _SKIP_PARTS):
            continue
        if any(part.startswith(".") for part in path.parts):
            continue
        try:
            return path.relative_to(ws.root)
        except ValueError:
            continue
    return None


def _read_text(ws: ProjectWorkspace, rel: Path | str) -> str:
    try:
        return ws.rel_path(rel).read_text(encoding="utf-8")
    except OSError:
        return ""


def _has_habit_files(ws: ProjectWorkspace) -> bool:
    for name in ("Habit.swift", "HabitStore.swift"):
        if _rglob_swift(ws, name) is not None:
            return True
    for rel in ("Models/Habit.swift", "Store/HabitStore.swift"):
        if ws.rel_path(rel).exists():
            return True
    return False


def _content_view_text(ws: ProjectWorkspace) -> str:
    cv = find_content_view(ws)
    if cv is None:
        return ""
    return _read_text(ws, cv)


def _habit_name_signal(ws: ProjectWorkspace) -> bool:
    if "habit" in ws.root.name.lower():
        return True
    xproj = ws.find_xcode_project()
    if xproj is not None and "habit" in xproj.stem.lower():
        return True
    return False


def detect_project_kind(ws: ProjectWorkspace) -> ProjectKind:
    """Classify workspace: habit_tracker | todo_app | generic_ios | python."""
    if ws.find_xcode_project() is not None:
        cv_text = _content_view_text(ws)
        if (
            _has_habit_files(ws)
            or _habit_name_signal(ws)
            or ("HabitListView" in cv_text and "TodoItem" not in cv_text)
        ):
            return "habit_tracker"

        if "TodoItem" in cv_text and "struct Habit" not in cv_text:
            return "todo_app"
        return "generic_ios"

    if ws.list_files("*.py"):
        return "python"
    return "generic_ios"


def is_habit_tracker_project(ws: ProjectWorkspace) -> bool:
    return detect_project_kind(ws) == "habit_tracker"


def find_habit_store(ws: ProjectWorkspace) -> str | None:
    rel = _rglob_swift(ws, "HabitStore.swift")
    return str(rel) if rel is not None else None


def find_habit_model(ws: ProjectWorkspace) -> str | None:
    rel = _rglob_swift(ws, "Habit.swift")
    return str(rel) if rel is not None else None


def resolve_habit_edit_target(message: str, ws: ProjectWorkspace) -> str | None:
    """Pick the habit-tracker file to edit for a follow-up request."""
    lower = message.lower()

    if any(w in lower for w in ("persist", "save", "userdefaults", "user defaults", "storage", "json")):
        store = find_habit_store(ws)
        if store:
            return store

    if any(w in lower for w in ("row", "streak", "mark today", "week", "circle")):
        rel = _rglob_swift(ws, "HabitRowView.swift")
        if rel:
            return str(rel)

    if any(w in lower for w in ("list", "navigation", "habits", "second habit", "add habit")):
        rel = _rglob_swift(ws, "HabitListView.swift")
        if rel:
            return str(rel)

    if any(w in lower for w in ("model", "habit struct", "completeddates")):
        model = find_habit_model(ws)
        if model:
            return model

    cv = find_content_view(ws)
    return str(cv) if cv is not None else None


def is_habit_tracker_corrupted(ws: ProjectWorkspace) -> bool:
    """True when a habit tracker project has todo template contamination."""
    if not is_habit_tracker_project(ws):
        return False
    cv_text = _content_view_text(ws)
    return "TodoItem" in cv_text or "hai_todo_items" in cv_text


def recover_habit_tracker_if_corrupted(ws: ProjectWorkspace) -> bool:
    """Re-scaffold habit tracker files when ContentView was overwritten with todo junk."""
    if not is_habit_tracker_corrupted(ws):
        return False
    files = scaffold_habit_tracker(ws)
    write_xcode_scaffold(ws, files)
    return True
