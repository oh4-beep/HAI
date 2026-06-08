"""Complete-app verification — an app is not done until CRUD + UX exist."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from loguru import logger

from engine.project_kind import ProjectKind, detect_project_kind
from engine.workspace import ProjectWorkspace

FeatureCheck = Callable[[str], bool]


@dataclass(frozen=True)
class FeatureRequirement:
    key: str
    label: str
    patterns: tuple[str, ...]
    required: bool = True


def _any_pattern(code: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(p, code, re.DOTALL | re.IGNORECASE) for p in patterns)


def _all_patterns(code: str, patterns: tuple[str, ...]) -> bool:
    return all(re.search(p, code, re.DOTALL | re.IGNORECASE) for p in patterns)


def _check_delete_habit(code: str) -> bool:
    has_delete_fn = bool(re.search(r"func deleteHabit", code))
    has_swipe = bool(
        re.search(r"\.swipeActions[^)]*\)[^{]*\{[^}]*destructive", code, re.DOTALL)
        or re.search(r"\.onDelete\(perform:", code)
    )
    return has_delete_fn and has_swipe


def _check_add_habit(code: str) -> bool:
    has_fn = bool(re.search(r"func addHabit", code))
    has_ui = bool(
        re.search(r"ToolbarItem\(placement:\s*\.(topBarTrailing|navigationBarTrailing)", code)
        or re.search(r'Image\(systemName:\s*"plus', code)
        or re.search(r"showingAddHabit", code)
        or re.search(r"newHabitName", code)
    )
    return has_fn and has_ui


REQUIREMENTS: dict[ProjectKind, list[FeatureRequirement]] = {
    "habit_tracker": [
        FeatureRequirement(
            key="view_list",
            label="view habits list",
            patterns=(r"struct HabitListView", r"List\(store\.habits\)|ForEach\(store\.habits\)"),
        ),
        FeatureRequirement(
            key="add_habit",
            label="add new habit",
            patterns=(),  # custom check
        ),
        FeatureRequirement(
            key="delete_habit",
            label="delete habit",
            patterns=(),  # custom check
        ),
        FeatureRequirement(
            key="rename_habit",
            label="rename/edit habit",
            patterns=(r"func renameHabit", r"renameHabit\("),
            required=False,
        ),
        FeatureRequirement(
            key="mark_today",
            label="mark today (no double-mark)",
            patterns=(r"func markToday", r"alreadyDoneToday", r"\.disabled\(habit\.alreadyDoneToday\)"),
        ),
        FeatureRequirement(
            key="streak_row",
            label="7-day streak row",
            patterns=(r"var streak", r"weekDays|ForEach\(weekDays", r"Circle\(\)"),
        ),
        FeatureRequirement(
            key="persist",
            label="UserDefaults persistence",
            patterns=(r"UserDefaults", r"func save\(", r"func load\(", r"JSONEncoder"),
        ),
        FeatureRequirement(
            key="empty_state",
            label="empty state",
            patterns=(r"habits\.isEmpty|store\.habits\.isEmpty", r"ContentUnavailableView|No habits|empty"),
        ),
    ],
    "todo_app": [
        FeatureRequirement(
            key="add_task",
            label="add tasks",
            patterns=(r"func addTask|private func addTask", r"TextField\(", r"Button\(\"Add\""),
        ),
        FeatureRequirement(
            key="delete_task",
            label="delete tasks",
            patterns=(
                r"func delete\(_ item:|func delete\(at offsets:|\.onDelete\(perform:",
                r"removeAll|remove\(atOffsets:",
            ),
        ),
        FeatureRequirement(
            key="toggle_task",
            label="toggle complete",
            patterns=(r"func toggle|isDone\.toggle\(\)|checkmark\.circle"),
        ),
        FeatureRequirement(
            key="edit_task",
            label="edit/rename tasks",
            patterns=(r"func startEdit|editingItem|Edit Task"),
        ),
        FeatureRequirement(
            key="persist",
            label="task persistence",
            patterns=(r"UserDefaults", r"saveItems|JSONEncoder|\.encode\("),
        ),
    ],
}

_CUSTOM_CHECKS: dict[str, FeatureCheck] = {
    "add_habit": _check_add_habit,
    "delete_habit": _check_delete_habit,
}


def _feature_present(code: str, req: FeatureRequirement) -> bool:
    custom = _CUSTOM_CHECKS.get(req.key)
    if custom is not None:
        return custom(code)
    if not req.patterns:
        return False
    if req.key in ("mark_today", "persist", "streak_row"):
        return _all_patterns(code, req.patterns)
    return _any_pattern(code, req.patterns)


def verify_complete_app(
    ws: ProjectWorkspace,
    code_files: str,
    description: str = "",
    kind: ProjectKind | None = None,
) -> tuple[bool, list[str]]:
    """Return (ok, missing_labels) for a project kind's complete-app bar."""
    if kind is None:
        kind = detect_project_kind(ws)
    reqs = REQUIREMENTS.get(kind)
    if not reqs:
        return True, []

    missing: list[str] = []
    for req in reqs:
        if not req.required:
            continue
        if not _feature_present(code_files, req):
            missing.append(req.label)
    return not missing, missing


def summarize_complete(kind: ProjectKind, ok: bool, missing: list[str]) -> str:
    if ok:
        if kind == "habit_tracker":
            return (
                "Complete habit tracker: add/delete habits, mark today, streaks, persistence"
            )
        if kind == "todo_app":
            return "Complete todo app: add, delete, toggle, edit, persistence"
        return "Complete app verified."
    if missing:
        return "Still missing: " + ", ".join(missing)
    return "App incomplete."


def iter_until_complete(
    ws: ProjectWorkspace,
    kind: ProjectKind,
    description: str,
    collect_code: Callable[[], str],
    apply_patches: Callable[[list[str]], bool],
    *,
    max_passes: int = 3,
) -> tuple[bool, list[str], int]:
    """Run verify → patch → re-verify up to max_passes. Returns (ok, missing, passes)."""
    missing: list[str] = []
    for attempt in range(1, max_passes + 1):
        code = collect_code()
        ok, missing = verify_complete_app(ws, code, description, kind=kind)
        if ok:
            return True, [], attempt
        logger.info("Complete-app pass {}/{} missing: {}", attempt, max_passes, missing)
        if attempt >= max_passes:
            break
        changed = apply_patches(missing)
        if not changed:
            break
    return False, missing, max_passes
