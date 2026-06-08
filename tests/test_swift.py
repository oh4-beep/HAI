"""Tests for Swift/iOS language support."""

from __future__ import annotations

import re

from engine.intent import infer_filename
from engine.ios_templates import match_ios_template, scaffold_ios_project
from engine.languages import Language, detect_language
from engine.swift_lint import lint_swift


def test_detect_swift_ios() -> None:
    assert detect_language("build an ios todo app in swiftui") == Language.SWIFT
    assert detect_language("python rock paper scissors") == Language.PYTHON


def test_infer_swift_todo_path() -> None:
    path = infer_filename("ios todo list app in swiftui")
    assert path.endswith(".swift")
    assert "TodoApp" in path


def test_match_ios_template() -> None:
    assert match_ios_template("swiftui counter for iphone") == "counter"
    assert match_ios_template("to do list app in swift") == "todo"
    assert match_ios_template("build a simple todo list app") == "todo"
    assert match_ios_template("simple list view only") == "list"


def test_swipe_edit_patches_trailing_to_leading_delete() -> None:
    from engine.ios_patches import apply_swift_feature_patches
    from engine.ios_templates import get_content_view_todo

    # Old template had trailing delete only
    old = get_content_view_todo().replace(
        ".swipeActions(edge: .leading, allowsFullSwipe: true)",
        ".swipeActions(edge: .trailing, allowsFullSwipe: true)",
    ).replace(
        """
                        .swipeActions(edge: .trailing) {
                            Button {
                                startEdit(item)
                            } label: {
                                Label("Edit", systemImage: "pencil")
                            }
                        }""",
        "",
    )
    old = re.sub(r"@State private var editingItem.*?\n", "", old)
    old = re.sub(r"@State private var editText.*?\n", "", old)
    old = re.sub(r"\.alert\(\"Edit Task\".*?\n            \}", "", old, flags=re.DOTALL)
    old = re.sub(r"private func startEdit.*?editingItem = nil\n    \}\n", "", old, flags=re.DOTALL)

    result = apply_swift_feature_patches(
        old,
        "well it should let me delete by swiping right, and swiping left should edit",
    )
    assert ".swipeActions(edge: .leading" in result
    assert "Label(\"Delete\"" in result
    assert ".swipeActions(edge: .trailing" in result
    assert "Label(\"Edit\"" in result
    assert "startEdit" in result
    assert "editingItem" in result


def test_content_view_todo_has_swipe_edit_pattern() -> None:
    from engine.ios_templates import get_content_view_todo

    code = get_content_view_todo()
    assert ".swipeActions(edge: .leading" in code
    assert ".swipeActions(edge: .trailing" in code
    assert "startEdit" in code
    assert "editingItem" in code


def test_content_view_todo_lint() -> None:
    from engine.ios_templates import get_content_view_todo

    result = lint_swift(get_content_view_todo(), require_app_entry=False)
    assert result.ok


def test_swift_lint_valid_todo() -> None:
    files = scaffold_ios_project("todo")
    swift_key = next(k for k in files if k.endswith(".swift"))
    result = lint_swift(files[swift_key])
    assert result.ok


def test_swift_lint_catches_navigation_view() -> None:
    code = 'import SwiftUI\nstruct V: View { var body: some View { NavigationView { Text("hi") } } }\n'
    result = lint_swift(code, require_app_entry=False)
    assert not result.ok
