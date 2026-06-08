"""Feature verification and no-op detection for agent refinements."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from engine.workspace import ProjectWorkspace


@dataclass(frozen=True)
class FeatureExpectation:
    key: str
    label: str
    patterns: tuple[str, ...]


@dataclass
class FeatureVerification:
    passed: bool
    is_noop: bool
    missing: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    expected: list[str] = field(default_factory=list)


def normalize_code(code: str) -> str:
    """Collapse whitespace for meaningful diff comparison."""
    return re.sub(r"\s+", " ", code.strip())


def is_noop_change(old_code: str, new_code: str) -> bool:
    """True when new code is unchanged (ignoring whitespace)."""
    if not old_code.strip() and not new_code.strip():
        return True
    return normalize_code(old_code) == normalize_code(new_code)


def _wants(lower: str, *words: str) -> bool:
    return any(w in lower for w in words)


def is_habit_tracker_request(description: str) -> bool:
    lower = description.lower()
    return _wants(lower, "habit", "streak", "habittracker", "habit tracker", "habit app")


def _is_habit_project_context(description: str, ws: ProjectWorkspace | None) -> bool:
    if is_habit_tracker_request(description):
        return True
    if ws is not None:
        from engine.project_kind import is_habit_tracker_project

        return is_habit_tracker_project(ws)
    return False


def parse_expected_features(
    description: str,
    ws: ProjectWorkspace | None = None,
) -> list[FeatureExpectation]:
    """Extract expected capabilities from a natural-language request."""
    lower = description.lower()
    features: list[FeatureExpectation] = []

    if _is_habit_project_context(description, ws):
        features.extend(
            [
                FeatureExpectation(
                    key="habit_model",
                    label="Habit model",
                    patterns=(r"struct Habit\b", r"completedDates"),
                ),
                FeatureExpectation(
                    key="habit_store",
                    label="habit persistence",
                    patterns=(r"HabitStore", r"UserDefaults", r"func save", r"func load"),
                ),
                FeatureExpectation(
                    key="mark_today",
                    label="mark today",
                    patterns=(r"markToday", r"alreadyDoneToday", r"Mark today"),
                ),
                FeatureExpectation(
                    key="streak",
                    label="streak tracking",
                    patterns=(r"var streak", r"day streak", r"completedDates"),
                ),
            ]
        )
        if _wants(lower, "persist", "save", "userdefaults", "user defaults"):
            pass  # covered by habit_store
        return features

    wants_swipe = "swipe" in lower
    swipe_left = "swipe left" in lower or (wants_swipe and "left" in lower)
    swipe_right = "swipe right" in lower or (wants_swipe and "right" in lower)

    wants_delete = _wants(lower, "delete", "remove")
    wants_edit = _wants(lower, "edit", "rename")

    if wants_delete or (wants_swipe and wants_delete):
        edge = "leading" if swipe_right or (not swipe_left and wants_delete) else "trailing"
        features.append(
            FeatureExpectation(
                key=f"delete_swipe_{edge}",
                label=f"swipe-{'right' if edge == 'leading' else 'left'} delete",
                patterns=(
                    rf"\.swipeActions\(edge:\s*\.{edge}[^)]*\)[^{{]*\{{[^}}]*destructive",
                    r"func delete\(_ item:",
                    r"\.onDelete\(perform:",
                ),
            )
        )
    elif wants_delete:
        features.append(
            FeatureExpectation(
                key="delete",
                label="delete tasks",
                patterns=(r"func delete\(_ item:", r"\.onDelete\(perform:", r"removeAll"),
            )
        )

    if wants_edit or (wants_swipe and wants_edit):
        edit_edge = "trailing" if swipe_left or (not swipe_right and wants_edit) else "leading"
        features.append(
            FeatureExpectation(
                key=f"edit_swipe_{edit_edge}",
                label=f"swipe-{'left' if edit_edge == 'trailing' else 'right'} edit",
                patterns=(
                    rf"\.swipeActions\(edge:\s*\.{edit_edge}[^)]*\)[^{{]*\{{[^}}]*Edit",
                    rf"\.swipeActions\(edge:\s*\.{edit_edge}[^)]*\)[^{{]*\{{[^}}]*pencil",
                    r"func startEdit",
                    r"editingItem",
                    r'\.alert\("Edit Task"',
                ),
            )
        )
    elif wants_edit:
        features.append(
            FeatureExpectation(
                key="edit",
                label="edit/rename tasks",
                patterns=(r"func startEdit", r"editingItem", r'\.alert\("Edit Task"'),
            )
        )

    if _wants(lower, "persist", "save", "userdefaults", "user defaults", "keep tasks"):
        features.append(
            FeatureExpectation(
                key="persist",
                label="task persistence",
                patterns=(r"UserDefaults", r"\.encode\(", r"JSONEncoder", r"saveItems", r"loadItems"),
            )
        )

    if _wants(lower, "due date", "duedate", "deadline", "reminder"):
        features.append(
            FeatureExpectation(
                key="due_date",
                label="due dates",
                patterns=(r"dueDate", r"DatePicker", r"due date"),
            )
        )

    if _wants(lower, "categor", "tag", "label"):
        features.append(
            FeatureExpectation(
                key="category",
                label="categories",
                patterns=(r"category", r"Category", r"Picker\("),
            )
        )

    if (
        _wants(lower, "complete", "check", "toggle", "done", "mark")
        and not wants_delete
        and not _is_habit_project_context(description, ws)
    ):
        features.append(
            FeatureExpectation(
                key="toggle",
                label="toggle completion",
                patterns=(r"func toggle", r"isDone\.toggle\(\)", r"checkmark\.circle"),
            )
        )

    if _wants(lower, "add task", "new task", "textfield", "text field", "add button"):
        features.append(
            FeatureExpectation(
                key="add_task",
                label="add new tasks",
                patterns=(r"func addTask", r"TextField\(", r"newTask"),
            )
        )

    return features


def _feature_present(code: str, feat: FeatureExpectation) -> bool:
    """Check feature presence — swipe actions need both gesture and handler."""
    if feat.key.startswith("delete_swipe_"):
        edge = feat.key.rsplit("_", 1)[-1]
        has_swipe = bool(
            re.search(
                rf"\.swipeActions\(edge:\s*\.{edge}[^)]*\)[^{{]*\{{[^}}]*destructive",
                code,
                re.DOTALL | re.IGNORECASE,
            )
        )
        has_handler = bool(
            re.search(r"func delete\(_ item:", code)
            or re.search(r"\.onDelete\(perform:", code)
        )
        return has_swipe and has_handler

    if feat.key.startswith("edit_swipe_"):
        edge = feat.key.rsplit("_", 1)[-1]
        has_swipe = bool(
            re.search(
                rf"\.swipeActions\(edge:\s*\.{edge}[^)]*\)[^{{]*\{{[^}}]*(Edit|pencil)",
                code,
                re.DOTALL | re.IGNORECASE,
            )
        )
        has_handler = bool(
            re.search(r"func startEdit", code)
            and re.search(r"editingItem", code)
            and re.search(r'\.alert\("Edit Task"', code)
        )
        return has_swipe and has_handler

    if feat.key == "edit":
        return bool(
            re.search(r"func startEdit", code)
            and re.search(r"editingItem", code)
        )

    if feat.key == "delete":
        return bool(
            re.search(r"func delete\(_ item:", code)
            or re.search(r"\.onDelete\(perform:", code)
        )

    return any(re.search(p, code, re.DOTALL | re.IGNORECASE) for p in feat.patterns)


def _feature_was_added(old_code: str, new_code: str, feat: FeatureExpectation) -> bool:
    was = _feature_present(old_code, feat)
    now = _feature_present(new_code, feat)
    return now and not was


def verify_swift_features(
    code: str,
    description: str,
    old_code: str = "",
    ws: ProjectWorkspace | None = None,
) -> FeatureVerification:
    """Check that generated Swift code satisfies the user's requested features."""
    expected = parse_expected_features(description, ws=ws)
    if not expected:
        noop = bool(old_code) and is_noop_change(old_code, code)
        return FeatureVerification(passed=not noop, is_noop=noop)

    missing: list[str] = []
    added: list[str] = []
    for feat in expected:
        if not _feature_present(code, feat):
            missing.append(feat.label)
        elif old_code and _feature_was_added(old_code, code, feat):
            added.append(feat.label)

    noop = bool(old_code) and is_noop_change(old_code, code)
    passed = not missing and not noop
    return FeatureVerification(
        passed=passed,
        is_noop=noop,
        missing=missing,
        added=added,
        expected=[f.label for f in expected],
    )


def summarize_verification(v: FeatureVerification) -> str:
    """Human-readable summary for agent messages."""
    if v.is_noop:
        return "No code changes were made."
    if v.passed:
        if v.added:
            return "Added: " + ", ".join(v.added)
        if v.expected:
            return "Verified: " + ", ".join(v.expected)
        return "Changes applied."
    parts: list[str] = []
    if v.missing:
        parts.append("Still missing: " + ", ".join(v.missing))
    if v.is_noop:
        parts.append("Code unchanged.")
    return ". ".join(parts) if parts else "Verification failed."
