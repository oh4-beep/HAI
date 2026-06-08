"""Multi-file Xcode app scaffolds — habit tracker and future templates."""

from __future__ import annotations

import re
from pathlib import Path

from loguru import logger

from engine.swift_lint import lint_swift
from engine.workspace import ProjectWorkspace
from engine.xcode import find_content_view, xcode_build

MULTI_FILE_SCAFFOLD_SIGNALS = (
    "full app",
    "full multi-file",
    "multi-file",
    "multi file",
    "multiple file",
    "multiple files",
    "split into",
    "split across",
    "scaffold into",
)

PATH_SCAFFOLD_SIGNALS = (
    "models/",
    "store/",
    "views/",
    "habit.swift",
    "habitstore",
    "habitlistview",
    "habitrowview",
)


def wants_multi_file_xcode_scaffold(description: str) -> bool:
    """True when the user asks for a multi-file Xcode app layout."""
    lower = description.lower()
    if any(s in lower for s in MULTI_FILE_SCAFFOLD_SIGNALS):
        return True
    swift_paths = re.findall(r"[\w./-]+\.swift\b", description, re.IGNORECASE)
    if len(swift_paths) >= 2:
        return True
    if any(s in lower for s in PATH_SCAFFOLD_SIGNALS):
        return True
    if re.search(r"\b(models|store|views)/[\w.]+\.swift", lower):
        return True
    return False


def match_xcode_scaffold(description: str) -> str | None:
    """Return scaffold key for a multi-file Xcode template request."""
    lower = description.lower()
    habit_words = ("habit", "streak", "habittracker", "habit tracker", "habit app")
    if any(w in lower for w in habit_words):
        return "habit_tracker"
    if any(s in lower for s in ("habit.swift", "habitstore", "habitlistview", "habitrowview")):
        return "habit_tracker"
    return None


def _app_folder_name(ws: ProjectWorkspace) -> str:
    xproj = ws.find_xcode_project()
    if xproj is not None:
        return xproj.stem
    cv = find_content_view(ws)
    if cv is not None and len(cv.parts) >= 2:
        return cv.parts[0]
    return "App"


def _has_main_app_entry(ws: ProjectWorkspace, app_folder: str) -> bool:
    """True when the project already defines @main in *App.swift."""
    folder = ws.root / app_folder
    if not folder.is_dir():
        return False
    for path in folder.glob("*App.swift"):
        try:
            if "@main" in path.read_text(encoding="utf-8"):
                return True
        except OSError:
            continue
    return False


def scaffold_habit_tracker(ws: ProjectWorkspace) -> dict[str, str]:
    """Return relative path → Swift content for a habit tracker Xcode app."""
    app = _app_folder_name(ws)

    habit_swift = '''import Foundation

struct Habit: Identifiable, Codable, Equatable {
    let id: UUID
    var name: String
    var completedDates: [Date]

    init(id: UUID = UUID(), name: String, completedDates: [Date] = []) {
        self.id = id
        self.name = name
        self.completedDates = completedDates
    }

    var alreadyDoneToday: Bool {
        completedDates.contains { Calendar.current.isDateInToday($0) }
    }

    mutating func markToday() {
        guard !alreadyDoneToday else { return }
        completedDates.append(Calendar.current.startOfDay(for: Date()))
    }

    var streak: Int {
        let calendar = Calendar.current
        var count = 0
        var day = calendar.startOfDay(for: Date())
        let done = Set(completedDates.map { calendar.startOfDay(for: $0) })
        while done.contains(day) {
            count += 1
            guard let previous = calendar.date(byAdding: .day, value: -1, to: day) else { break }
            day = previous
        }
        return count
    }

    func isCompleted(on date: Date) -> Bool {
        let calendar = Calendar.current
        let target = calendar.startOfDay(for: date)
        return completedDates.contains { calendar.startOfDay(for: $0) == target }
    }
}
'''

    store_swift = '''import Foundation
import Observation

@Observable
final class HabitStore {
    var habits: [Habit] = []
    private let storageKey = "hai_habit_tracker_habits"

    init() { load() }

    func addHabit(name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        habits.append(Habit(name: trimmed))
        save()
    }

    func deleteHabit(_ habit: Habit) {
        habits.removeAll { $0.id == habit.id }
        save()
    }

    func renameHabit(_ habit: Habit, to newName: String) {
        let trimmed = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let index = habits.firstIndex(where: { $0.id == habit.id }) else { return }
        habits[index].name = trimmed
        save()
    }

    func markToday(_ habit: Habit) {
        guard let index = habits.firstIndex(where: { $0.id == habit.id }) else { return }
        habits[index].markToday()
        save()
    }

    func save() {
        guard let data = try? JSONEncoder().encode(habits) else { return }
        UserDefaults.standard.set(data, forKey: storageKey)
    }

    func load() {
        guard let data = UserDefaults.standard.data(forKey: storageKey),
              let decoded = try? JSONDecoder().decode([Habit].self, from: data) else { return }
        habits = decoded
    }
}
'''

    list_swift = '''import SwiftUI

struct HabitListView: View {
    @State private var store = HabitStore()
    @State private var showingAddHabit = false
    @State private var newHabitName = ""
    @State private var editingHabit: Habit?
    @State private var editName = ""

    var body: some View {
        NavigationStack {
            Group {
                if store.habits.isEmpty {
                    ContentUnavailableView("No habits", systemImage: "list.bullet",
                        description: Text("Tap + to add your first habit"))
                } else {
                    List(store.habits) { habit in
                        HabitRowView(habit: habit,
                            onMarkToday: { store.markToday(habit) },
                            onDelete: { store.deleteHabit(habit) },
                            onRename: { editingHabit = habit; editName = habit.name })
                    }
                }
            }
            .navigationTitle("Habits")
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showingAddHabit = true } label: {
                        Image(systemName: "plus")
                    }
                }
            }
            .alert("New Habit", isPresented: $showingAddHabit) {
                TextField("Habit name", text: $newHabitName)
                Button("Add") { store.addHabit(name: newHabitName); newHabitName = "" }
                Button("Cancel", role: .cancel) { newHabitName = "" }
            } message: { Text("Enter a habit to track") }
            .alert("Rename Habit", isPresented: Binding(
                get: { editingHabit != nil },
                set: { if !$0 { editingHabit = nil } }
            )) {
                TextField("Name", text: $editName)
                Button("Save") {
                    if let h = editingHabit { store.renameHabit(h, to: editName) }
                    editingHabit = nil
                }
                Button("Cancel", role: .cancel) { editingHabit = nil }
            }
        }
    }
}

#Preview { HabitListView() }
'''

    row_swift = '''import SwiftUI

struct HabitRowView: View {
    let habit: Habit
    let onMarkToday: () -> Void
    let onDelete: () -> Void
    let onRename: () -> Void

    private var weekDays: [Date] {
        let calendar = Calendar.current
        let today = calendar.startOfDay(for: Date())
        return (0..<7).compactMap { offset in
            calendar.date(byAdding: .day, value: -(6 - offset), to: today)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(habit.name).font(.headline)
                        .onTapGesture(count: 2, perform: onRename)
                    Text("\\(habit.streak) day streak")
                        .font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Button(habit.alreadyDoneToday ? "Done today" : "Mark today", action: onMarkToday)
                    .buttonStyle(.borderedProminent)
                    .disabled(habit.alreadyDoneToday)
            }
            HStack(spacing: 8) {
                ForEach(weekDays, id: \\.self) { day in
                    VStack(spacing: 4) {
                        Circle()
                            .fill(habit.isCompleted(on: day) ? Color.green : Color.gray.opacity(0.25))
                            .frame(width: 22, height: 22)
                        Text(day, format: .dateTime.weekday(.narrow))
                            .font(.caption2).foregroundStyle(.secondary)
                    }
                }
            }
        }
        .padding(.vertical, 4)
        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
            Button(role: .destructive, action: onDelete) {
                Label("Delete", systemImage: "trash")
            }
        }
    }
}

#Preview {
    HabitRowView(habit: Habit(name: "Read"), onMarkToday: {}, onDelete: {}, onRename: {})
}
'''

    content_swift = '''import SwiftUI

struct ContentView: View {
    var body: some View {
        HabitListView()
    }
}

#Preview {
    ContentView()
}
'''

    files = {
        f"{app}/Models/Habit.swift": habit_swift,
        f"{app}/Store/HabitStore.swift": store_swift,
        f"{app}/Views/HabitListView.swift": list_swift,
        f"{app}/Views/HabitRowView.swift": row_swift,
        f"{app}/ContentView.swift": content_swift,
    }

    if not _has_main_app_entry(ws, app):
        files[f"{app}/HabitTrackerApp.swift"] = f'''import SwiftUI

@main
struct {app}App: App {{
    var body: some Scene {{
        WindowGroup {{
            ContentView()
        }}
    }}
}}
'''

    return files


def write_xcode_scaffold(ws: ProjectWorkspace, files: dict[str, str]) -> tuple[str, tuple[str, ...]]:
    """Write scaffold files; skip *App.swift when @main already exists."""
    written: list[str] = []
    main_file = ""
    for rel, content in files.items():
        target = ws.rel_path(rel)
        if rel.endswith("App.swift") and target.exists():
            try:
                existing = target.read_text(encoding="utf-8")
            except OSError:
                existing = ""
            if "@main" in existing:
                logger.info("Skipping existing @main entry: {}", rel)
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
        written.append(rel)
        if rel.endswith("ContentView.swift"):
            main_file = rel
    if not main_file:
        cv = find_content_view(ws)
        main_file = str(cv) if cv else (written[0] if written else "")
    return main_file, tuple(written)


def collect_swift_sources(ws: ProjectWorkspace) -> str:
    """Concatenate Swift sources for cross-file feature verification."""
    skip = {".build", ".git", ".hai", "DerivedData", "ListApp", "TodoApp", "CounterApp"}
    parts: list[str] = []
    for path in sorted(ws.root.rglob("*.swift")):
        if any(s in path.parts for s in skip):
            continue
        if any(part.startswith(".") for part in path.parts):
            continue
        try:
            parts.append(path.read_text(encoding="utf-8"))
        except OSError:
            continue
    return "\n\n".join(parts)


def scaffold_xcode_app(
    ws: ProjectWorkspace,
    scaffold_key: str,
    description: str = "",
) -> "IOSComposeResult":
    """Write a multi-file Xcode scaffold and verify build + complete-app bar."""
    from engine.complete_app import iter_until_complete, summarize_complete
    from engine.habit_patches import apply_habit_patches
    from engine.ios_compose import IOSComposeResult
    from engine.project_kind import detect_project_kind
    from engine.verify_features import summarize_verification, verify_swift_features

    if scaffold_key == "habit_tracker":
        files = scaffold_habit_tracker(ws)
    else:
        raise ValueError(f"Unknown Xcode scaffold: {scaffold_key}")

    main_file, written = write_xcode_scaffold(ws, files)
    kind = "habit_tracker" if scaffold_key == "habit_tracker" else detect_project_kind(ws)

    def _collect() -> str:
        return collect_swift_sources(ws)

    def _patch(missing: list[str]) -> bool:
        if scaffold_key == "habit_tracker":
            return apply_habit_patches(ws, description, missing)
        return False

    complete_ok, missing, passes = iter_until_complete(
        ws, kind, description, _collect, _patch, max_passes=3,
    )

    combined = collect_swift_sources(ws)
    lint = lint_swift(combined, require_app_entry=False)
    build_ok, build_out = xcode_build(ws)
    if not build_ok:
        logger.warning("xcode scaffold build: {}", build_out[:300])

    code = ""
    if main_file:
        main_path = ws.rel_path(main_file)
        if main_path.exists():
            code = main_path.read_text(encoding="utf-8")

    verification = verify_swift_features(combined, description or "habit tracker streak persist", "")
    feature_summary = summarize_complete(kind, complete_ok, missing)
    if not complete_ok and missing:
        feature_summary = summarize_verification(verification) + ". " + feature_summary
    elif complete_ok:
        feature_summary = summarize_complete(kind, True, [])

    verified = complete_ok and verification.passed and lint.ok and build_ok

    return IOSComposeResult(
        main_file=main_file,
        files_written=written,
        source="template",
        attempts=passes,
        lint_ok=lint.ok,
        build_ok=build_ok,
        code=code,
        feature_summary=feature_summary,
        verified=verified,
    )
