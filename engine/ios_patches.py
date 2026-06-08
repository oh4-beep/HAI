"""Surgical SwiftUI patches for incremental app refinements."""

from __future__ import annotations

import re

from engine.workspace import ProjectWorkspace


def _is_todo_project(code: str) -> bool:
    return "TodoItem" in code or "func addTask" in code or "items: [TodoItem]" in code


def _is_habit_project(code: str) -> bool:
    return "struct Habit" in code or "HabitStore" in code


def apply_swift_feature_patches(
    code: str,
    description: str,
    ws: ProjectWorkspace | None = None,
) -> str:
    """Apply known feature patches based on the user's request."""
    if ws is not None:
        from engine.project_kind import is_habit_tracker_project

        if is_habit_tracker_project(ws):
            return code

    lower = description.lower()
    result = code

    if _is_habit_project(code) or any(w in lower for w in ("habit tracker", "habit app", "streak")):
        return code

    if not _is_todo_project(code):
        return code

    wants_swipe = "swipe" in lower
    wants_delete = any(w in lower for w in ("delete", "remove"))
    wants_edit = "edit" in lower or "rename" in lower
    swipe_right = "swipe right" in lower or ("right" in lower and wants_swipe)
    swipe_left = "swipe left" in lower or ("left" in lower and wants_swipe)

    if wants_delete or (wants_swipe and wants_delete):
        prefer_leading = swipe_right or not swipe_left
        result = _ensure_delete_support(
            result,
            prefer_swipe=True,
            edge="leading" if prefer_leading else "trailing",
        )

    elif wants_swipe and not wants_edit:
        result = _ensure_delete_support(result, prefer_swipe=True, edge="leading")

    if wants_edit or (swipe_left and wants_edit) or (wants_swipe and wants_edit):
        result = _ensure_edit_support(result)

    if any(w in lower for w in ("complete", "check", "toggle", "done", "mark")):
        result = _ensure_toggle_support(result)

    if any(w in lower for w in ("add task", "new task", "textfield", "text field", "add button")):
        result = _ensure_add_task_support(result)

    if any(w in lower for w in ("persist", "save", "userdefaults", "user defaults", "keep tasks")):
        result = _ensure_persist_support(result)

    if any(w in lower for w in ("due date", "duedate", "deadline", "reminder")):
        result = _ensure_due_date_support(result)

    if any(w in lower for w in ("categor", "tag")):
        result = _ensure_category_support(result)

    return result


def _ensure_delete_support(code: str, *, prefer_swipe: bool = False, edge: str = "leading") -> str:
    result = code

    if "private func delete(_ item:" not in result and "func delete(_ item:" not in result:
        helper = """
    private func delete(_ item: TodoItem) {
        items.removeAll { $0.id == item.id }
    }
"""
        if "private func delete(at offsets" in result:
            result = result.replace(
                "    private func delete(at offsets: IndexSet) {",
                "    private func delete(at offsets: IndexSet) {" + helper,
                1,
            )
        else:
            insert = """
    private func delete(at offsets: IndexSet) {
        items.remove(atOffsets: offsets)
    }
"""
            result = result.replace("\n}\n\n#Preview", insert + helper + "\n}\n\n#Preview", 1)

    if ".onDelete" not in result:
        result = re.sub(
            r"(ForEach\(items\)\s*\{[^}]+\})\s*(\})",
            r"\1\n                    .onDelete(perform: delete)\2",
            result,
            count=1,
            flags=re.DOTALL,
        )

    if not prefer_swipe:
        return result

    leading_delete = re.search(
        r"\.swipeActions\(edge:\s*\.leading[^)]*\)\s*\{[^}]*destructive[^}]*\}",
        result,
        flags=re.DOTALL,
    )
    if leading_delete and edge == "leading":
        result = _remove_trailing_delete_swipe(result)
        return result

    trailing_delete = re.search(
        r"\.swipeActions\(edge:\s*\.trailing[^)]*\)\s*\{[^}]*destructive[^}]*\}",
        result,
        flags=re.DOTALL,
    )

    if edge == "leading":
        if trailing_delete:
            result = _remove_trailing_delete_swipe(result)
        if not re.search(r"\.swipeActions\(edge:\s*\.leading", result):
            result = _insert_leading_delete_swipe(result)
    elif edge == "trailing" and not trailing_delete and not leading_delete:
        swipe = """
                        .swipeActions(edge: .trailing, allowsFullSwipe: true) {
                            Button(role: .destructive) {
                                delete(item)
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }"""
        result = re.sub(
            r"(\.foregroundStyle\(item\.isDone \? \.secondary : \.primary\)\n\s*\})",
            r"\1" + swipe,
            result,
            count=1,
        )

    return result


def _remove_trailing_delete_swipe(code: str) -> str:
    return re.sub(
        r"\n\s*\.swipeActions\(edge:\s*\.trailing[^)]*\)\s*\{[^}]*destructive[^}]*\}",
        "",
        code,
        count=1,
        flags=re.DOTALL,
    )


def _insert_leading_delete_swipe(code: str) -> str:
    swipe = """
                        .swipeActions(edge: .leading, allowsFullSwipe: true) {
                            Button(role: .destructive) {
                                delete(item)
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }"""
    if re.search(r"\.foregroundStyle\(item\.isDone", code):
        return re.sub(
            r"(\.foregroundStyle\(item\.isDone \? \.secondary : \.primary\)\n\s*\})",
            r"\1" + swipe,
            code,
            count=1,
        )
    return re.sub(
        r"(Text\(item\.title\)[^\n]*\n[^\n]*\})",
        r"\1" + swipe,
        code,
        count=1,
    )


def _ensure_edit_support(code: str) -> str:
    result = code

    if "editingItem" not in result:
        result = re.sub(
            r"(@State private var newTask = \"\")",
            r"\1\n    @State private var editingItem: TodoItem?\n    @State private var editText = \"\"",
            result,
            count=1,
        )

    if not re.search(r"\.swipeActions\(edge:\s*\.trailing[^)]*\)[^{]*\{[^}]*Edit", result, re.DOTALL):
        if not re.search(r"\.swipeActions\(edge:\s*\.trailing[^)]*\)[^{]*\{[^}]*pencil", result, re.DOTALL):
            edit_swipe = """
                        .swipeActions(edge: .trailing) {
                            Button {
                                startEdit(item)
                            } label: {
                                Label("Edit", systemImage: "pencil")
                            }
                        }"""
            if re.search(r"\.swipeActions\(edge:\s*\.leading", result):
                result = re.sub(
                    r"(\.swipeActions\(edge:\s*\.leading[^)]*\)\s*\{[^}]*\})",
                    r"\1" + edit_swipe,
                    result,
                    count=1,
                    flags=re.DOTALL,
                )
            else:
                result = re.sub(
                    r"(\.foregroundStyle\(item\.isDone \? \.secondary : \.primary\)\n\s*\})",
                    r"\1" + edit_swipe,
                    result,
                    count=1,
                )

    if ".alert(\"Edit Task\"" not in result and '.alert("Edit Task"' not in result:
        alert = """
            .alert("Edit Task", isPresented: Binding(
                get: { editingItem != nil },
                set: { if !$0 { editingItem = nil } }
            )) {
                TextField("Task name", text: $editText)
                Button("Save") { saveEdit() }
                Button("Cancel", role: .cancel) { editingItem = nil }
            } message: {
                Text("Rename this task")
            }"""
        result = re.sub(
            r"(\.navigationTitle\([^\)]+\))",
            r"\1" + alert,
            result,
            count=1,
        )

    if "func startEdit" not in result:
        helpers = """
    private func startEdit(_ item: TodoItem) {
        editingItem = item
        editText = item.title
    }

    private func saveEdit() {
        guard let editing = editingItem,
              let index = items.firstIndex(where: { $0.id == editing.id }) else { return }
        let trimmed = editText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        items[index].title = trimmed
        editingItem = nil
    }
"""
        result = result.replace("\n}\n\n#Preview", helpers + "\n}\n\n#Preview", 1)

    return result


def _ensure_toggle_support(code: str) -> str:
    if "func toggle" in code or ".isDone.toggle()" in code:
        return code
    return code


def _ensure_add_task_support(code: str) -> str:
    if "func addTask" in code or "TextField" in code:
        return code
    return code


def _ensure_persist_support(code: str) -> str:
    if "UserDefaults" in code or "saveItems" in code:
        return code

    result = code
    if "Codable" not in result and "struct TodoItem" in result:
        result = result.replace(
            "struct TodoItem: Identifiable, Equatable {",
            "struct TodoItem: Identifiable, Equatable, Codable {",
            1,
        )

    if "private let storageKey" not in result:
        result = re.sub(
            r"(@State private var items: \[TodoItem\])",
            r"\1\n    private let storageKey = \"hai_todo_items\"",
            result,
            count=1,
        )

    if ".onAppear" not in result and "loadItems()" not in result:
        result = re.sub(
            r"(\.navigationTitle\([^\)]+\))",
            r"\1\n            .onAppear { loadItems() }",
            result,
            count=1,
        )

    if "func saveItems" not in result:
        helpers = """
    private func loadItems() {
        guard let data = UserDefaults.standard.data(forKey: storageKey),
              let decoded = try? JSONDecoder().decode([TodoItem].self, from: data) else { return }
        items = decoded
    }

    private func saveItems() {
        guard let data = try? JSONEncoder().encode(items) else { return }
        UserDefaults.standard.set(data, forKey: storageKey)
    }
"""
        result = result.replace("\n}\n\n#Preview", helpers + "\n}\n\n#Preview", 1)

    if "saveItems()" not in result:
        for fn in ("addTask", "delete(_ item", "saveEdit", "toggle"):
            if f"func {fn}" in result or f"private func {fn}" in result:
                result = re.sub(
                    rf"(private func {fn}[^\{{]+\{{[^}}]+)(\n    \}})",
                    r"\1\n        saveItems()\2",
                    result,
                    count=1,
                    flags=re.DOTALL,
                )

    return result


def _ensure_due_date_support(code: str) -> str:
    if "dueDate" in code:
        return code

    result = code
    if "var dueDate" not in result and "struct TodoItem" in result:
        result = result.replace(
            "var isDone: Bool = false",
            "var isDone: Bool = false\n    var dueDate: Date? = nil",
            1,
        )

    if "DatePicker" not in result and "HStack(spacing: 12)" in result:
        result = result.replace(
            """                            Text(item.title)
                                .strikethrough(item.isDone)
                                .foregroundStyle(item.isDone ? .secondary : .primary)""",
            """                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.title)
                                    .strikethrough(item.isDone)
                                    .foregroundStyle(item.isDone ? .secondary : .primary)
                                if let due = item.dueDate {
                                    Text(due, style: .date)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }""",
            1,
        )
    return result


def _ensure_category_support(code: str) -> str:
    if "category" in code.lower() and "Picker" in code:
        return code

    result = code
    if "var category" not in result and "struct TodoItem" in result:
        result = result.replace(
            "var isDone: Bool = false",
            'var isDone: Bool = false\n    var category: String = "General"',
            1,
        )

    if "@State private var filterCategory" not in result:
        result = re.sub(
            r"(@State private var newTask = \"\")",
            r'\1\n    @State private var filterCategory = "All"',
            result,
            count=1,
        )
    return result
