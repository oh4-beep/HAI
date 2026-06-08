"""Tests for project kind detection, empty input, and habit refine routing."""

from __future__ import annotations

import asyncio
from pathlib import Path

from engine.agent import handle
from engine.intent import Intent, is_blank_message, parse_intent, resolve_edit_target
from engine.ios_patches import apply_swift_feature_patches
from engine.ios_templates import get_content_view_todo
from engine.project_kind import (
    detect_project_kind,
    is_habit_tracker_corrupted,
    recover_habit_tracker_if_corrupted,
    resolve_habit_edit_target,
)
from engine.verify_features import parse_expected_features
from engine.workspace import ProjectWorkspace
from engine.xcode_scaffolds import scaffold_habit_tracker, write_xcode_scaffold
from serve.ui import print_result
from engine.agent import AgentResult
from io import StringIO
from rich.console import Console


def _habit_ws(tmp_path: Path, *, corrupt_content_view: bool = False) -> ProjectWorkspace:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    (app / "HabitTrackerApp.swift").write_text(
        "import SwiftUI\n@main\nstruct HabitTrackerApp: App {\n"
        "  var body: some Scene { WindowGroup { ContentView() } }\n}\n",
        encoding="utf-8",
    )
    (app / "Models").mkdir()
    (app / "Store").mkdir()
    (app / "Views").mkdir()
    (app / "Models" / "Habit.swift").write_text("struct Habit {}\n", encoding="utf-8")
    (app / "Store" / "HabitStore.swift").write_text(
        "import Foundation\nfinal class HabitStore { func save() {} func load() {} }\n",
        encoding="utf-8",
    )
    if corrupt_content_view:
        (app / "ContentView.swift").write_text(get_content_view_todo(), encoding="utf-8")
    else:
        (app / "ContentView.swift").write_text(
            "import SwiftUI\nstruct ContentView: View { var body: some View { HabitListView() } }\n",
            encoding="utf-8",
        )
    return ProjectWorkspace(root=tmp_path)


def test_detect_habit_tracker_kind(tmp_path: Path) -> None:
    ws = _habit_ws(tmp_path)
    assert detect_project_kind(ws) == "habit_tracker"


def test_todo_patches_blocked_for_habit_tracker(tmp_path: Path) -> None:
    ws = _habit_ws(tmp_path)
    base = get_content_view_todo()
    result = apply_swift_feature_patches(base, "add task persistence with UserDefaults", ws=ws)
    assert result == base


def test_verify_no_toggle_for_habit_project(tmp_path: Path) -> None:
    ws = _habit_ws(tmp_path)
    feats = parse_expected_features("save habits with UserDefaults", ws=ws)
    keys = {f.key for f in feats}
    assert "toggle" not in keys
    assert "habit_store" in keys or "persist" not in keys


def test_persistence_routes_to_habit_store(tmp_path: Path) -> None:
    ws = _habit_ws(tmp_path)
    target = resolve_habit_edit_target("save habits with UserDefaults JSON", ws)
    assert target is not None
    assert target.endswith("HabitStore.swift")

    edit = resolve_edit_target("save habits with UserDefaults", ws, session_last_file="")
    assert edit is not None
    assert edit.endswith("HabitStore.swift")


def test_corruption_detection_and_recovery(tmp_path: Path) -> None:
    ws = _habit_ws(tmp_path, corrupt_content_view=True)
    assert is_habit_tracker_corrupted(ws)
    assert recover_habit_tracker_if_corrupted(ws)
    cv_text = (tmp_path / "HabitTracker" / "ContentView.swift").read_text(encoding="utf-8")
    assert "TodoItem" not in cv_text
    assert "HabitListView" in cv_text


def test_empty_message_not_success() -> None:
    assert is_blank_message("")
    assert is_blank_message("   ")
    assert is_blank_message("  \n\t ")
    intent, payload = parse_intent("")
    assert intent == Intent.CHAT
    assert payload == ""

    result = asyncio.run(handle(""))
    assert not result.success
    assert result.action == "chat"


def test_print_result_skips_done_for_chat() -> None:
    result = AgentResult(
        success=False,
        message="Type a request.\n  \"run\"",
        action="chat",
    )
    buf = StringIO()
    test_console = Console(file=buf, force_terminal=True, width=80)
    import serve.ui as ui_mod

    original = ui_mod.console
    ui_mod.console = test_console
    try:
        print_result(result)
    finally:
        ui_mod.console = original
    output = buf.getvalue()
    assert "Done" not in output
    assert "Type a request" in output
