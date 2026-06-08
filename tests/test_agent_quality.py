"""Agent quality tests — verification, no-op detection, routing, hints."""

from __future__ import annotations

from pathlib import Path

from engine.intent import Intent, infer_filename, is_refinement, parse_intent, resolve_edit_target
from engine.ios_patches import apply_swift_feature_patches
from engine.ios_templates import get_content_view_todo
from engine.verify_features import (
    is_noop_change,
    parse_expected_features,
    verify_swift_features,
)
from engine.workspace import ProjectWorkspace
from serve.ui import _project_hints


def test_noop_detection_whitespace() -> None:
    old = "import SwiftUI\nstruct X {}\n"
    new = "import SwiftUI\n\nstruct X {}\n"
    assert is_noop_change(old, new)


def test_noop_detection_real_change() -> None:
    old = "struct X { var a = 1 }"
    new = "struct X { var a = 2 }"
    assert not is_noop_change(old, new)


def test_verify_swipe_edit_delete() -> None:
    code = get_content_view_todo()
    v = verify_swift_features(
        code,
        "swipe left edit, swipe right delete",
    )
    assert v.passed
    assert not v.missing


def test_verify_missing_edit() -> None:
    base = get_content_view_todo()
    stripped = base.replace("startEdit", "removedEdit")
    v = verify_swift_features(stripped, "swipe left to edit tasks")
    assert not v.passed
    assert any("edit" in m for m in v.missing)


def test_parse_expected_features_directions() -> None:
    feats = parse_expected_features("swipe right delete and swipe left edit")
    keys = {f.key for f in feats}
    assert "delete_swipe_leading" in keys
    assert "edit_swipe_trailing" in keys


def test_xcode_workspace_hints(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    hints = _project_hints(tmp_path)
    texts = [h[1] for h in hints]
    assert any("swipe" in t.lower() or "todo" in t.lower() for t in texts)
    assert not any("customtkinter" in t for t in texts)


def test_python_workspace_hints(tmp_path: Path) -> None:
    (tmp_path / "todo.py").write_text("print('hi')\n", encoding="utf-8")
    hints = _project_hints(tmp_path)
    texts = [h[1] for h in hints]
    assert any("customtkinter" in t for t in texts)


def test_complete_todo_routes_to_contentview(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    msg = "complete the todo app adding delete and edit"
    assert is_refinement(msg)
    intent, _ = parse_intent(msg)
    assert intent == Intent.REFINE
    target = resolve_edit_target(msg, ws, session_last_file="")
    assert target == "Todolist/ContentView.swift"
    path = infer_filename(msg, ws, session_last_file="")
    assert path.endswith("ContentView.swift")


def test_casual_please_still_refines(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    msg = "hey can you please add swipe to delete"
    assert is_refinement(msg)
    target = resolve_edit_target(msg, ws, session_last_file="Todolist/ContentView.swift")
    assert target == "Todolist/ContentView.swift"


def test_patches_add_persist() -> None:
    base = get_content_view_todo()
    result = apply_swift_feature_patches(base, "add task persistence with UserDefaults")
    assert "UserDefaults" in result
    assert "saveItems" in result
    assert not is_noop_change(base, result)
