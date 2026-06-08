"""Tests for refinement routing and stub protection."""

from __future__ import annotations

from pathlib import Path

from engine.code_utils import is_stub_output
from engine.intent import infer_filename, is_refinement, parse_intent, resolve_edit_target, Intent
from engine.workspace import ProjectWorkspace


def test_is_refinement_swipe_delete() -> None:
    assert is_refinement("make so i can delete tasks by swiping")


def test_is_stub_output() -> None:
    assert is_stub_output("# HAI stub output — install mlx-lm")
    assert not is_stub_output("import SwiftUI\nstruct ContentView: View {}")


def test_parse_intent_refine_not_create() -> None:
    intent, _ = parse_intent("make so i can delete tasks by swiping left")
    assert intent == Intent.REFINE


def test_resolve_edit_target_xcode(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    target = resolve_edit_target(
        "make so i can delete tasks by swiping",
        ws,
        session_last_file="",
    )
    assert target == "Todolist/ContentView.swift"


def test_infer_filename_no_python_for_swipe_refinement(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    path = infer_filename(
        "make so i can delete tasks by swiping left on the task",
        ws,
        session_last_file="Todolist/ContentView.swift",
    )
    assert path.endswith("ContentView.swift")
    assert not path.endswith(".py")


def test_resolve_edit_target_swipe_left_edit(tmp_path: Path) -> None:
    (tmp_path / "Todolist.xcodeproj").mkdir()
    cv = tmp_path / "Todolist" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    target = resolve_edit_target("swipe left should edit", ws, session_last_file="")
    assert target == "Todolist/ContentView.swift"


def test_context_budget_defaults() -> None:
    from engine.context_budget import max_context_tokens

    assert max_context_tokens() >= 2_000_000
