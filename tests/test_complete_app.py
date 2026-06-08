"""Tests for complete-app verification bar."""

from __future__ import annotations

from pathlib import Path

from engine.complete_app import REQUIREMENTS, verify_complete_app
from engine.workspace import ProjectWorkspace
from engine.xcode_scaffolds import (
    collect_swift_sources,
    scaffold_habit_tracker,
    write_xcode_scaffold,
)


def test_habit_requirements_defined() -> None:
    reqs = REQUIREMENTS["habit_tracker"]
    keys = {r.key for r in reqs}
    assert "add_habit" in keys
    assert "delete_habit" in keys
    assert "mark_today" in keys
    assert "persist" in keys


def test_habit_scaffold_passes_complete_verification(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    (app / "HabitTrackerApp.swift").write_text(
        "import SwiftUI\n@main\nstruct HabitTrackerApp: App {\n"
        "  var body: some Scene { WindowGroup { ContentView() } }\n}\n",
        encoding="utf-8",
    )

    ws = ProjectWorkspace(root=tmp_path)
    write_xcode_scaffold(ws, scaffold_habit_tracker(ws))
    combined = collect_swift_sources(ws)

    ok, missing = verify_complete_app(ws, combined, "habit tracker", kind="habit_tracker")
    assert ok, missing
    assert not missing


def test_incomplete_habit_fails_verification(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    incomplete = """
import SwiftUI
struct HabitListView: View {
    @State private var habits: [String] = ["Read"]
    var body: some View { List(habits, id: \\.self) { Text($0) } }
}
"""
    (app / "HabitListView.swift").write_text(incomplete, encoding="utf-8")
    ws = ProjectWorkspace(root=tmp_path)

    ok, missing = verify_complete_app(ws, incomplete, kind="habit_tracker")
    assert not ok
    assert any("add" in m for m in missing)
    assert any("delete" in m for m in missing)
