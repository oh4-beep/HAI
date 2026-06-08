"""Tests for AST patch merging."""

from __future__ import annotations

from engine.patch import merge_code


def test_merge_full_file() -> None:
    original = "def old():\n    pass\n"
    new = "import os\n\ndef main():\n    print('hi')\n\nif __name__ == '__main__':\n    main()\n"
    result = merge_code(original, new)
    assert result.strategy == "full_file"
    assert "import os" in result.code


def test_merge_function_replace() -> None:
    original = "def add(a, b):\n    return a - b\n\ndef sub(a, b):\n    return a - b\n"
    patch = "def add(a, b):\n    return a + b\n"
    result = merge_code(original, patch)
    assert result.strategy == "function_replace"
    assert "return a + b" in result.code
    assert "def sub" in result.code
