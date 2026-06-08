"""AST mutation operators for synthetic bug injection.

Each operator takes a parsed tree + source code and returns mutated source
plus a description of what changed. All operators are deterministic when seeded.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from tree_sitter import Node, Parser, Tree

import tree_sitter_javascript as tsjavascript
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript
from tree_sitter import Language


class LanguageId(str, Enum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"


@dataclass(frozen=True)
class MutationResult:
    """Result of applying a mutation operator."""

    mutated_source: str
    description: str
    operator: str


@dataclass(frozen=True)
class FunctionSpan:
    """A function definition extracted from source."""

    name: str
    start_byte: int
    end_byte: int
    source: str
    language: LanguageId


def _make_parser(language: LanguageId) -> Parser:
    if language == LanguageId.PYTHON:
        lang = Language(tspython.language())
    elif language == LanguageId.JAVASCRIPT:
        lang = Language(tsjavascript.language())
    else:
        lang = Language(tstypescript.language_typescript())
    parser = Parser(lang)
    return parser


def detect_language(file_path: str) -> LanguageId | None:
    """Detect language from file extension."""
    if file_path.endswith(".py"):
        return LanguageId.PYTHON
    if file_path.endswith(".js") or file_path.endswith(".mjs"):
        return LanguageId.JAVASCRIPT
    if file_path.endswith(".ts") or file_path.endswith(".tsx"):
        return LanguageId.TYPESCRIPT
    return None


def _node_text(source: bytes, node: Node) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def extract_functions(source: str, language: LanguageId) -> list[FunctionSpan]:
    """Extract function definitions from source using tree-sitter."""
    source_bytes = source.encode("utf-8")
    parser = _make_parser(language)
    tree = parser.parse(source_bytes)
    functions: list[FunctionSpan] = []

    if language == LanguageId.PYTHON:
        query_types = ("function_definition",)
    else:
        query_types = ("function_declaration", "method_definition", "arrow_function")

    def walk(node: Node) -> None:
        if node.type in query_types:
            name = _extract_function_name(node, source_bytes, language)
            if name:
                functions.append(
                    FunctionSpan(
                        name=name,
                        start_byte=node.start_byte,
                        end_byte=node.end_byte,
                        source=_node_text(source_bytes, node),
                        language=language,
                    )
                )
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    return functions


def _extract_function_name(node: Node, source: bytes, language: LanguageId) -> str | None:
    if language == LanguageId.PYTHON:
        for child in node.children:
            if child.type == "identifier":
                return _node_text(source, child)
    else:
        for child in node.children:
            if child.type in ("identifier", "property_identifier"):
                return _node_text(source, child)
    return None


def _replace_span(source: str, start: int, end: int, replacement: str) -> str:
    return source[:start] + replacement + source[end:]


# ---------------------------------------------------------------------------
# Mutation operators
# ---------------------------------------------------------------------------


def mutate_off_by_one(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Inject off-by-one errors in loop bounds (±1)."""
    source_bytes = source.encode("utf-8")
    candidates: list[tuple[Node, str, str]] = []

    def walk(node: Node) -> None:
        if node.type in ("for_statement", "while_statement"):
            for child in node.children:
                if child.type in ("integer", "number"):
                    val_text = _node_text(source_bytes, child)
                    try:
                        val = int(float(val_text))
                    except ValueError:
                        continue
                    delta = rng.choice([-1, 1])
                    candidates.append((child, val_text, str(val + delta)))
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    if not candidates:
        # Fallback: replace range() upper bound in Python
        matches = list(re.finditer(r"range\((\d+)\)", source))
        if not matches:
            matches = list(re.finditer(r"range\([^,]+,\s*(\d+)\)", source))
        if matches:
            m = rng.choice(matches)
            val = int(m.group(1))
            delta = rng.choice([-1, 1])
            new_val = str(val + delta)
            mutated = source[: m.start(1)] + new_val + source[m.end(1) :]
            return MutationResult(
                mutated_source=mutated,
                description=f"Changed loop bound {val} → {val + delta}",
                operator="off_by_one",
            )
        return None

    node, old_val, new_val = rng.choice(candidates)
    mutated = _replace_span(source, node.start_byte, node.end_byte, new_val)
    return MutationResult(
        mutated_source=mutated,
        description=f"Changed loop bound {old_val} → {new_val}",
        operator="off_by_one",
    )


_OPERATOR_SUBS: list[tuple[str, str]] = [
    ("==", "!="),
    ("!=", "=="),
    ("<=", "<"),
    (">=", ">"),
    ("<", "<="),
    (">", ">="),
    ("&&", "||"),
    ("||", "&&"),
    ("+", "-"),
    ("-", "+"),
    ("*", "/"),
    ("/", "*"),
]


def mutate_wrong_operator(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Substitute comparison or arithmetic operators."""
    del tree  # tree available for future AST-aware substitutions
    candidates: list[tuple[int, int, str, str]] = []
    for old_op, new_op in _OPERATOR_SUBS:
        start = 0
        while True:
            idx = source.find(old_op, start)
            if idx == -1:
                break
            candidates.append((idx, idx + len(old_op), old_op, new_op))
            start = idx + 1

    if not candidates:
        return None

    start, end, old_op, new_op = rng.choice(candidates)
    mutated = _replace_span(source, start, end, new_op)
    return MutationResult(
        mutated_source=mutated,
        description=f"Substituted operator '{old_op}' → '{new_op}'",
        operator="wrong_operator",
    )


def mutate_missing_null_check(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Remove null/None guard clauses."""
    del rng
    patterns = [
        (r"(\n\s*)if\s+(\w+)\s+is\s+None:\s*\n\s*return\s+[^\n]+\n", r"\1"),
        (r"(\n\s*)if\s+(\w+)\s+is\s+not\s+None:\s*\n", r"\1"),
        (r"(\n\s*)if\s+(\w+)\s*==\s*None:\s*\n\s*return\s+[^\n]+\n", r"\1"),
        (r"(\n\s*)if\s*\(\s*(\w+)\s*===?\s*null\s*\)\s*\{[^}]+\}\s*", r"\1"),
        (r"(\n\s*)if\s*\(\s*(\w+)\s*!==?\s*null\s*\)\s*\{", r"\1{"),
    ]
    for pattern, repl in patterns:
        match = re.search(pattern, source)
        if match:
            mutated = re.sub(pattern, repl, source, count=1)
            if mutated != source:
                return MutationResult(
                    mutated_source=mutated,
                    description="Removed null/None guard clause",
                    operator="missing_null_check",
                )
    return None


def _collect_same_type_vars(tree: Tree, source: str) -> list[tuple[str, str]]:
    """Find pairs of variables that could be swapped."""
    del tree
    # DESIGN DECISION: Use regex to find assignment targets as a simple heuristic.
    # Full type inference would require a separate analysis pass.
    vars_found = re.findall(r"\b([a-z_][a-z0-9_]*)\s*=", source, re.IGNORECASE)
    pairs: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for i, v1 in enumerate(vars_found):
        for v2 in vars_found[i + 1 :]:
            if v1 != v2:
                key = tuple(sorted((v1, v2)))
                if key not in seen:
                    seen.add(key)
                    pairs.append((v1, v2))
    return pairs


def mutate_wrong_variable(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Swap two same-scope variables of similar usage."""
    pairs = _collect_same_type_vars(tree, source)
    if not pairs:
        return None

    v1, v2 = rng.choice(pairs)
    # Replace v1 with v2 in a single occurrence (not all, to keep mutation subtle)
    pattern = rf"\b{re.escape(v1)}\b"
    matches = list(re.finditer(pattern, source))
    if len(matches) < 2:
        return None
    # Skip the definition occurrence
    match = rng.choice(matches[1:])
    mutated = source[: match.start()] + v2 + source[match.end() :]
    return MutationResult(
        mutated_source=mutated,
        description=f"Swapped variable '{v1}' → '{v2}' at position {match.start()}",
        operator="wrong_variable",
    )


def mutate_missing_return(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Remove a return statement from a function."""
    del rng
    source_bytes = source.encode("utf-8")
    return_nodes: list[Node] = []

    def walk(node: Node) -> None:
        if node.type == "return_statement":
            return_nodes.append(node)
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    if not return_nodes:
        return None

    # Prefer non-bare returns (with a value)
    valued = [n for n in return_nodes if len(n.children) > 1]
    target = valued[0] if valued else return_nodes[0]
    mutated = _replace_span(source, target.start_byte, target.end_byte, "pass  # mutated: removed return")
    return MutationResult(
        mutated_source=mutated,
        description="Removed return statement",
        operator="missing_return",
    )


_EXCEPTION_SWAPS: list[tuple[str, str]] = [
    ("ValueError", "TypeError"),
    ("TypeError", "ValueError"),
    ("KeyError", "IndexError"),
    ("IndexError", "KeyError"),
    ("RuntimeError", "ValueError"),
    ("Exception", "BaseException"),
    ("Error", "TypeError"),  # JS
]


def mutate_wrong_exception(source: str, tree: Tree, rng: random.Random) -> MutationResult | None:
    """Change exception type in raise/throw statements."""
    del tree
    candidates: list[tuple[int, int, str, str]] = []
    for old_exc, new_exc in _EXCEPTION_SWAPS:
        for match in re.finditer(rf"\b{re.escape(old_exc)}\b", source):
            candidates.append((match.start(), match.end(), old_exc, new_exc))
        for match in re.finditer(rf"raise\s+{re.escape(old_exc)}\b", source):
            candidates.append((match.start(), match.end(), old_exc, new_exc))

    if not candidates:
        # Try generic raise/throw
        match = re.search(r"raise\s+(\w+)", source)
        if match:
            old_exc = match.group(1)
            new_exc = "RuntimeError"
            mutated = source[: match.start(1)] + new_exc + source[match.end(1) :]
            return MutationResult(
                mutated_source=mutated,
                description=f"Changed exception {old_exc} → {new_exc}",
                operator="wrong_exception",
            )
        return None

    start, end, old_exc, new_exc = rng.choice(candidates)
    mutated = _replace_span(source, start, end, new_exc)
    return MutationResult(
        mutated_source=mutated,
        description=f"Changed exception {old_exc} → {new_exc}",
        operator="wrong_exception",
    )


OPERATORS: list[tuple[str, Callable[[str, Tree, random.Random], MutationResult | None]]] = [
    ("off_by_one", mutate_off_by_one),
    ("wrong_operator", mutate_wrong_operator),
    ("missing_null_check", mutate_missing_null_check),
    ("wrong_variable", mutate_wrong_variable),
    ("missing_return", mutate_missing_return),
    ("wrong_exception", mutate_wrong_exception),
]


def apply_random_mutation(
    source: str,
    language: LanguageId,
    seed: int | None = None,
) -> MutationResult | None:
    """Apply a random mutation operator deterministically."""
    rng = random.Random(seed)
    parser = _make_parser(language)
    tree = parser.parse(source.encode("utf-8"))

    operator_order = list(OPERATORS)
    rng.shuffle(operator_order)

    for _name, operator_fn in operator_order:
        result = operator_fn(source, tree, rng)
        if result is not None and result.mutated_source != source:
            return result

    return None


def apply_mutation_to_function(
    func: FunctionSpan,
    seed: int | None = None,
) -> MutationResult | None:
    """Apply a mutation to an extracted function span."""
    return apply_random_mutation(func.source, func.language, seed=seed)
