"""Tests for code extraction utilities."""

from __future__ import annotations

from engine.code_utils import extract_function_code, strip_markdown_fences


def test_strip_markdown_fences() -> None:
    raw = "```python\ndef foo():\n    return 1\n```"
    assert "def foo" in strip_markdown_fences(raw)
    assert "```" not in strip_markdown_fences(raw)


def test_extract_function_code() -> None:
    raw = "Here is the fix:\n\ndef add(a, b):\n    return a + b\n\nThis should work."
    code = extract_function_code(raw)
    assert code.startswith("def add")
    assert "This should" not in code
