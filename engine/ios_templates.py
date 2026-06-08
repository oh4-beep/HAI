"""Curated SwiftUI iOS scaffolds — verified templates + Swift Package layout."""

from __future__ import annotations

import re

TODO_APP_SWIFT = '''import SwiftUI

@main
struct TodoApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
        }
    }
}

struct TodoItem: Identifiable, Equatable {
    let id = UUID()
    var title: String
    var isDone: Bool = false
}

struct ContentView: View {
    @State private var items: [TodoItem] = []
    @State private var newTask = ""

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                HStack {
                    TextField("New task", text: $newTask)
                        .textFieldStyle(.roundedBorder)
                    Button("Add") {
                        addTask()
                    }
                    .buttonStyle(.borderedProminent)
                }
                .padding(.horizontal)

                List {
                    ForEach(items) { item in
                        HStack {
                            Image(systemName: item.isDone ? "checkmark.circle.fill" : "circle")
                                .foregroundStyle(item.isDone ? .green : .secondary)
                            Text(item.title)
                                .strikethrough(item.isDone)
                            Spacer()
                        }
                        .contentShape(Rectangle())
                        .onTapGesture { toggle(item) }
                    }
                    .onDelete(perform: delete)
                }
            }
            .navigationTitle("Todo")
        }
    }

    private func addTask() {
        let trimmed = newTask.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        items.append(TodoItem(title: trimmed))
        newTask = ""
    }

    private func delete(at offsets: IndexSet) {
        items.remove(atOffsets: offsets)
    }

    private func toggle(_ item: TodoItem) {
        guard let index = items.firstIndex(of: item) else { return }
        items[index].isDone.toggle()
    }
}

#Preview {
    ContentView()
}
'''

# ContentView-only — for existing Xcode projects that already have @main App
CONTENT_VIEW_TODO = '''import SwiftUI

struct TodoItem: Identifiable, Equatable {
    let id = UUID()
    var title: String
    var isDone: Bool = false
}

struct ContentView: View {
    @State private var items: [TodoItem] = []
    @State private var newTask = ""
    @State private var editingItem: TodoItem?
    @State private var editText = ""

    var body: some View {
        NavigationStack {
            VStack(spacing: 12) {
                HStack {
                    TextField("New task", text: $newTask)
                        .textFieldStyle(.roundedBorder)
                        .onSubmit { addTask() }
                    Button("Add", action: addTask)
                        .buttonStyle(.borderedProminent)
                }
                .padding(.horizontal)

                List {
                    ForEach(items) { item in
                        HStack(spacing: 12) {
                            Button {
                                toggle(item)
                            } label: {
                                Image(systemName: item.isDone ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(item.isDone ? .green : .secondary)
                            }
                            .buttonStyle(.plain)
                            Text(item.title)
                                .strikethrough(item.isDone)
                                .foregroundStyle(item.isDone ? .secondary : .primary)
                        }
                        .swipeActions(edge: .leading, allowsFullSwipe: true) {
                            Button(role: .destructive) {
                                delete(item)
                            } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                        .swipeActions(edge: .trailing) {
                            Button {
                                startEdit(item)
                            } label: {
                                Label("Edit", systemImage: "pencil")
                            }
                        }
                    }
                    .onDelete(perform: delete)
                }
            }
            .navigationTitle("Todo")
            .alert("Edit Task", isPresented: Binding(
                get: { editingItem != nil },
                set: { if !$0 { editingItem = nil } }
            )) {
                TextField("Task name", text: $editText)
                Button("Save") { saveEdit() }
                Button("Cancel", role: .cancel) { editingItem = nil }
            } message: {
                Text("Rename this task")
            }
        }
    }

    private func addTask() {
        let trimmed = newTask.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        items.append(TodoItem(title: trimmed))
        newTask = ""
    }

    private func delete(at offsets: IndexSet) {
        items.remove(atOffsets: offsets)
    }

    private func delete(_ item: TodoItem) {
        items.removeAll { $0.id == item.id }
    }

    private func toggle(_ item: TodoItem) {
        guard let index = items.firstIndex(of: item) else { return }
        items[index].isDone.toggle()
    }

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
}

#Preview {
    ContentView()
}
'''

COUNTER_APP_SWIFT = '''import SwiftUI

@main
struct CounterApp: App {
    var body: some Scene {
        WindowGroup {
            CounterView()
        }
    }
}

struct CounterView: View {
    @State private var count = 0

    var body: some View {
        VStack(spacing: 20) {
            Text("\\(count)")
                .font(.system(size: 64, weight: .bold, design: .rounded))
            HStack(spacing: 16) {
                Button("−") { count -= 1 }
                    .buttonStyle(.bordered)
                Button("+") { count += 1 }
                    .buttonStyle(.borderedProminent)
            }
        }
        .padding()
    }
}

#Preview {
    CounterView()
}
'''

LIST_APP_SWIFT = '''import SwiftUI

@main
struct ListApp: App {
    var body: some Scene {
        WindowGroup {
            ItemListView()
        }
    }
}

struct Item: Identifiable {
    let id = UUID()
    let name: String
}

struct ItemListView: View {
    @State private var items: [Item] = [
        Item(name: "SwiftUI"),
        Item(name: "Combine"),
        Item(name: "Core Data"),
    ]

    var body: some View {
        NavigationStack {
            List(items) { item in
                Label(item.name, systemImage: "star.fill")
            }
            .navigationTitle("Topics")
        }
    }
}

#Preview {
    ItemListView()
}
'''

SWIFT_SOURCES: dict[str, str] = {
    "todo": TODO_APP_SWIFT,
    "counter": COUNTER_APP_SWIFT,
    "list": LIST_APP_SWIFT,
}

IOS_PATTERNS: list[tuple[str, str]] = [
    (r"to[\s-]*do|todo\s*list|\btodo\b", "todo"),
    (r"\bcounter\b|\bcount(er)?\s*app", "counter"),
    (r"\bsimple\s*list(?!\s*app)|\blist\s*view\s*only", "list"),
]


def wants_content_view(description: str) -> bool:
    text = description.lower()
    return any(p in text for p in ("content view", "contentview", "content_view", "this folder", "in the folder", "existing project"))


def get_content_view_todo() -> str:
    return CONTENT_VIEW_TODO

PROJECT_NAMES: dict[str, str] = {
    "todo": "TodoApp",
    "counter": "CounterApp",
    "list": "ListApp",
}


def match_ios_template(description: str) -> str | None:
    text = description.lower()
    for pattern, key in IOS_PATTERNS:
        if re.search(pattern, text):
            return key
    return None


def package_swift(name: str) -> str:
    return f'''// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "{name}",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
    ],
    targets: [
        .executableTarget(
            name: "{name}",
            path: "Sources/{name}"
        ),
    ]
)
'''


def scaffold_ios_project(template_key: str) -> dict[str, str]:
    """Return relative path → content for a complete Swift Package iOS app."""
    source = SWIFT_SOURCES[template_key]
    name = PROJECT_NAMES[template_key]
    return {
        f"{name}/Package.swift": package_swift(name),
        f"{name}/Sources/{name}/{name}.swift": source.replace(f"struct {name}:", f"struct {name}:"),
    }


def get_ios_source(template_key: str) -> str:
    return SWIFT_SOURCES[template_key]
