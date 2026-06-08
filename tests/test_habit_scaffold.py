"""Tests for multi-file habit tracker Xcode scaffold."""

from __future__ import annotations

from pathlib import Path

from engine.intent import infer_filename, is_xcode_multi_file_scaffold
from engine.ios_compose import compose_ios
from engine.complete_app import verify_complete_app
from engine.workspace import ProjectWorkspace
from engine.xcode_scaffolds import (
    collect_swift_sources,
    match_xcode_scaffold,
    scaffold_habit_tracker,
    scaffold_xcode_app,
    wants_multi_file_xcode_scaffold,
    write_xcode_scaffold,
)
from serve.ui import _project_hints


HABIT_PROMPT = (
    "Build full SwiftUI habit tracker split into "
    "Models/Habit.swift, Store/HabitStore.swift, "
    "Views/HabitListView.swift, Views/HabitRowView.swift, "
    "ContentView thin wrapper. Add/delete habits, mark today, persist."
)


def test_habit_scaffold_has_crud(tmp_path: Path) -> None:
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

    assert "func addHabit" in combined
    assert "func deleteHabit" in combined
    assert "func renameHabit" in combined
    assert "showingAddHabit" in combined
    assert "swipeActions" in combined
    assert "ContentUnavailableView" in combined


def test_wants_multi_file_scaffold_from_paths() -> None:
    assert wants_multi_file_xcode_scaffold(HABIT_PROMPT)
    assert match_xcode_scaffold(HABIT_PROMPT) == "habit_tracker"


def test_is_xcode_multi_file_scaffold(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    ws = ProjectWorkspace(root=tmp_path)
    assert is_xcode_multi_file_scaffold(HABIT_PROMPT, ws)


def test_infer_filename_routes_to_contentview(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    cv = tmp_path / "HabitTracker" / "ContentView.swift"
    cv.parent.mkdir(parents=True)
    cv.write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    path = infer_filename(HABIT_PROMPT, ws)
    assert path.endswith("ContentView.swift")
    assert "HabitTracker" in path


def test_scaffold_writes_all_files(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    (app / "HabitTrackerApp.swift").write_text(
        "import SwiftUI\n@main\nstruct HabitTrackerApp: App {\n"
        "  var body: some Scene { WindowGroup { ContentView() } }\n}\n",
        encoding="utf-8",
    )
    (app / "ContentView.swift").write_text("import SwiftUI\n", encoding="utf-8")

    ws = ProjectWorkspace(root=tmp_path)
    files = scaffold_habit_tracker(ws)
    main, written = write_xcode_scaffold(ws, files)

    assert (tmp_path / "HabitTracker" / "Models" / "Habit.swift").exists()
    assert (tmp_path / "HabitTracker" / "Store" / "HabitStore.swift").exists()
    assert (tmp_path / "HabitTracker" / "Views" / "HabitListView.swift").exists()
    assert (tmp_path / "HabitTracker" / "Views" / "HabitRowView.swift").exists()
    assert main.endswith("ContentView.swift")
    assert len(written) >= 5
    # Existing @main App.swift must not be overwritten
    app_text = (app / "HabitTrackerApp.swift").read_text(encoding="utf-8")
    assert "@main" in app_text
    assert "HabitTrackerApp" in app_text


def test_habit_feature_verification_passes(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    (app / "HabitTrackerApp.swift").write_text(
        "@main\nstruct HabitTrackerApp: App {}\n", encoding="utf-8"
    )

    ws = ProjectWorkspace(root=tmp_path)
    write_xcode_scaffold(ws, scaffold_habit_tracker(ws))
    combined = collect_swift_sources(ws)

    ok, missing = verify_complete_app(ws, combined, HABIT_PROMPT, kind="habit_tracker")
    assert ok, missing


def test_habit_project_hints(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    hints = _project_hints(tmp_path)
    texts = [h[1].lower() for h in hints]
    assert any("habit" in t for t in texts)
    assert not any("complete the todo" in t for t in texts)


def test_scaffold_xcode_app_result(tmp_path: Path) -> None:
    (tmp_path / "HabitTracker.xcodeproj").mkdir()
    app = tmp_path / "HabitTracker"
    app.mkdir()
    (app / "HabitTrackerApp.swift").write_text(
        "import SwiftUI\n@main\nstruct HabitTrackerApp: App {\n"
        "  var body: some Scene { WindowGroup { ContentView() } }\n}\n",
        encoding="utf-8",
    )

    ws = ProjectWorkspace(root=tmp_path)
    result = scaffold_xcode_app(ws, "habit_tracker", HABIT_PROMPT)
    assert len(result.files_written) >= 5
    assert result.lint_ok
    assert "struct Habit" in collect_swift_sources(ws)
