"""Tests for AST mutation operators."""

from __future__ import annotations

import pytest

from data.mutations import (
    LanguageId,
    apply_random_mutation,
    extract_functions,
    mutate_wrong_operator,
)
from tree_sitter import Parser
import tree_sitter_python as tspython
from tree_sitter import Language


@pytest.fixture
def python_source() -> str:
    return (
        "def calculate_tax(amount):\n"
        "    if amount is None:\n"
        "        return 0\n"
        "    total = 0\n"
        "    for i in range(10):\n"
        "        total += amount\n"
        "    if amount == 0:\n"
        "        raise ValueError('zero')\n"
        "    return total * 0.1\n"
    )


def test_extract_functions(python_source: str) -> None:
    funcs = extract_functions(python_source, LanguageId.PYTHON)
    assert len(funcs) >= 1
    assert funcs[0].name == "calculate_tax"


def test_mutate_wrong_operator(python_source: str) -> None:
    parser = Parser(Language(tspython.language()))
    tree = parser.parse(python_source.encode())
    import random

    result = mutate_wrong_operator(python_source, tree, random.Random(42))
    assert result is not None
    assert result.mutated_source != python_source
    assert result.operator == "wrong_operator"


def test_apply_random_mutation_deterministic(python_source: str) -> None:
    r1 = apply_random_mutation(python_source, LanguageId.PYTHON, seed=123)
    r2 = apply_random_mutation(python_source, LanguageId.PYTHON, seed=123)
    assert r1 is not None
    assert r2 is not None
    assert r1.mutated_source == r2.mutated_source
    assert r1.operator == r2.operator


def test_apply_random_mutation_changes_code(python_source: str) -> None:
    result = apply_random_mutation(python_source, LanguageId.PYTHON, seed=0)
    assert result is not None
    assert result.mutated_source != python_source
