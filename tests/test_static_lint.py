"""Tests for static analysis lint gate."""

from __future__ import annotations

from engine.static_lint import lint_python


def test_lint_valid_rps_snippet() -> None:
    code = '''import random

def main() -> None:
    x = random.choice(["a", "b"])
    print(x)

if __name__ == "__main__":
    main()
'''
    result = lint_python(code)
    assert result.ok


def test_lint_catches_undefined_name() -> None:
    code = '''def broken():
    return player + 1
'''
    result = lint_python(code)
    assert not result.ok
    assert any("player" in i.message for i in result.issues)


def test_lint_catches_ctk_listbox() -> None:
    code = "import customtkinter as ctk\nx = ctk.CTkListbox(None)\n"
    result = lint_python(code)
    assert not result.ok
