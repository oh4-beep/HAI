"""Targeted multi-file patches for incomplete habit tracker apps."""

from __future__ import annotations

import re

from engine.workspace import ProjectWorkspace
from engine.xcode_scaffolds import scaffold_habit_tracker, write_xcode_scaffold


def apply_habit_patches(
    ws: ProjectWorkspace,
    description: str,
    missing: list[str] | None = None,
) -> bool:
    """Apply habit CRUD patches based on missing features or description keywords."""
    missing = missing or []
    lower = description.lower()
    changed = False

    needs_add = any("add" in m for m in missing) or any(
        w in lower for w in ("add habit", "create habit", "new habit", "+")
    )
    needs_delete = any("delete" in m for m in missing) or any(
        w in lower for w in ("delete habit", "remove habit", "swipe")
    )
    needs_rename = any("rename" in m or "edit" in m for m in missing) or any(
        w in lower for w in ("rename", "edit habit")
    )
    needs_persist = any("persist" in m or "userdefaults" in m.lower() for m in missing) or any(
        w in lower for w in ("persist", "userdefaults", "user defaults", "save", "storage")
    )
    needs_empty = any("empty" in m for m in missing)
    needs_full = len(missing) >= 3 or (
        needs_add and needs_delete and not _has_crud(ws)
    )

    if needs_full:
        files = scaffold_habit_tracker(ws)
        write_xcode_scaffold(ws, files)
        return True

    if needs_add:
        changed = _patch_add_habit(ws) or changed
    if needs_delete:
        changed = _patch_delete_habit(ws) or changed
    if needs_rename:
        changed = _patch_rename_habit(ws) or changed
    if needs_persist:
        changed = _patch_persist(ws) or changed
    if needs_empty:
        changed = _patch_empty_state(ws) or changed

    return changed


def _read(ws: ProjectWorkspace, rel: str) -> str:
    try:
        return ws.rel_path(rel).read_text(encoding="utf-8")
    except OSError:
        return ""


def _write(ws: ProjectWorkspace, rel: str, content: str) -> None:
    target = ws.rel_path(rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")


def _find_rel(ws: ProjectWorkspace, name: str) -> str | None:
    for path in ws.root.rglob(name):
        if ".build" in path.parts or ".git" in path.parts:
            continue
        try:
            return str(path.relative_to(ws.root))
        except ValueError:
            continue
    return None


def _has_crud(ws: ProjectWorkspace) -> bool:
    store = _find_rel(ws, "HabitStore.swift")
    list_v = _find_rel(ws, "HabitListView.swift")
    if not store or not list_v:
        return False
    store_text = _read(ws, store)
    list_text = _read(ws, list_v)
    return (
        "func addHabit" in store_text
        and "func deleteHabit" in store_text
        and ("plus" in list_text.lower() or "showingAddHabit" in list_text)
    )


def _patch_add_habit(ws: ProjectWorkspace) -> bool:
    store_rel = _find_rel(ws, "HabitStore.swift")
    list_rel = _find_rel(ws, "HabitListView.swift")
    if not store_rel or not list_rel:
        return False

    store = _read(ws, store_rel)
    if "func addHabit" not in store:
        insert = """
    func addHabit(name: String) {
        let trimmed = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        habits.append(Habit(name: trimmed))
        save()
    }
"""
        store = store.replace("    func markToday", insert + "\n    func markToday", 1)
        _write(ws, store_rel, store)

    list_code = _read(ws, list_rel)
    if "showingAddHabit" in list_code:
        return True

    patched = list_code.replace(
        "struct HabitListView: View {\n    @State private var store = HabitStore()",
        "struct HabitListView: View {\n    @State private var store = HabitStore()\n"
        "    @State private var showingAddHabit = false\n"
        "    @State private var newHabitName = \"\"",
        1,
    )
    patched = patched.replace(
        "            .navigationTitle(\"Habits\")",
        """            .navigationTitle("Habits")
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
            } message: {
                Text("Enter a habit to track")
            }""",
        1,
    )
    if patched != list_code:
        _write(ws, list_rel, patched)
        return True
    return False


def _patch_delete_habit(ws: ProjectWorkspace) -> bool:
    store_rel = _find_rel(ws, "HabitStore.swift")
    list_rel = _find_rel(ws, "HabitListView.swift")
    row_rel = _find_rel(ws, "HabitRowView.swift")
    changed = False

    if store_rel:
        store = _read(ws, store_rel)
        if "func deleteHabit" not in store:
            insert = """
    func deleteHabit(_ habit: Habit) {
        habits.removeAll { $0.id == habit.id }
        save()
    }
"""
            store = store.replace("    func markToday", insert + "\n    func markToday", 1)
            _write(ws, store_rel, store)
            changed = True

    if list_rel:
        list_code = _read(ws, list_rel)
        if ".onDelete" not in list_code and "deleteHabit" not in list_code:
            list_code = list_code.replace(
                "HabitRowView(habit: habit) {\n                    store.markToday(habit)\n                }",
                "HabitRowView(habit: habit,\n"
                "                    onMarkToday: { store.markToday(habit) },\n"
                "                    onDelete: { store.deleteHabit(habit) })",
                1,
            )
            _write(ws, list_rel, list_code)
            changed = True

    if row_rel:
        row = _read(ws, row_rel)
        if "swipeActions" not in row and "onDelete" not in row:
            if "let onMarkToday" in row and "onDelete" not in row:
                row = row.replace(
                    "let onMarkToday: () -> Void",
                    "let onMarkToday: () -> Void\n    let onDelete: () -> Void",
                    1,
                )
                row = row.replace(
                    "HabitRowView(habit: Habit(name: \"Read\")) {}",
                    'HabitRowView(habit: Habit(name: "Read"), onMarkToday: {}, onDelete: {})',
                    1,
                )
            row = row.replace(
                "        .padding(.vertical, 4)",
                """        .padding(.vertical, 4)
        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
            Button(role: .destructive, action: onDelete) {
                Label("Delete", systemImage: "trash")
            }
        }""",
                1,
            )
            _write(ws, row_rel, row)
            changed = True

    return changed


def _patch_rename_habit(ws: ProjectWorkspace) -> bool:
    store_rel = _find_rel(ws, "HabitStore.swift")
    list_rel = _find_rel(ws, "HabitListView.swift")
    if not store_rel or not list_rel:
        return False

    store = _read(ws, store_rel)
    if "func renameHabit" not in store:
        insert = """
    func renameHabit(_ habit: Habit, to newName: String) {
        let trimmed = newName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty,
              let index = habits.firstIndex(where: { $0.id == habit.id }) else { return }
        habits[index].name = trimmed
        save()
    }
"""
        store = store.replace("    func markToday", insert + "\n    func markToday", 1)
        _write(ws, store_rel, store)

    list_code = _read(ws, list_rel)
    if "editingHabit" in list_code:
        return True

    patched = list_code.replace(
        "    @State private var store = HabitStore()",
        "    @State private var store = HabitStore()\n"
        "    @State private var editingHabit: Habit?\n"
        "    @State private var editName = \"\"",
        1,
    )
    if "onRename:" not in patched:
        patched = re.sub(
            r"HabitRowView\(habit: habit[^)]*\)",
            "HabitRowView(habit: habit,\n"
            "                    onMarkToday: { store.markToday(habit) },\n"
            "                    onDelete: { store.deleteHabit(habit) },\n"
            "                    onRename: { editingHabit = habit; editName = habit.name })",
            patched,
            count=1,
        )
    patched = patched.replace(
        "            .navigationTitle(\"Habits\")",
        """            .navigationTitle("Habits")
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
            }""",
        1,
    )
    if patched != list_code:
        _write(ws, list_rel, patched)
        return True
    return False


def _patch_persist(ws: ProjectWorkspace) -> bool:
    store_rel = _find_rel(ws, "HabitStore.swift")
    if not store_rel:
        return False
    store = _read(ws, store_rel)
    if "UserDefaults" in store and "func save" in store and "func load" in store:
        return False
    for rel, content in scaffold_habit_tracker(ws).items():
        if rel.endswith("HabitStore.swift"):
            _write(ws, rel, content)
            return True
    return False


def _patch_empty_state(ws: ProjectWorkspace) -> bool:
    list_rel = _find_rel(ws, "HabitListView.swift")
    if not list_rel:
        return False
    list_code = _read(ws, list_rel)
    if "habits.isEmpty" in list_code or "ContentUnavailableView" in list_code:
        return False
    patched = list_code.replace(
        "        NavigationStack {\n            List(store.habits)",
        "        NavigationStack {\n            Group {\n            if store.habits.isEmpty {\n"
        "                ContentUnavailableView(\"No habits\", systemImage: \"list.bullet\",\n"
        "                    description: Text(\"Tap + to add your first habit\"))\n"
        "            } else {\n            List(store.habits)",
        1,
    )
    patched = patched.replace(
        "            }\n            .navigationTitle",
        "            }\n            }\n            }\n            .navigationTitle",
        1,
    )
    if patched != list_code:
        _write(ws, list_rel, patched)
        return True
    return False
