"""AST-level surgical code merging — preserve file structure when patching."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class MergeResult:
    code: str
    strategy: str  # "full_file" | "function_replace" | "class_replace" | "append" | "passthrough"


def _parse_or_none(code: str) -> ast.Module | None:
    try:
        return ast.parse(code)
    except SyntaxError:
        return None


def _top_level_defs(module: ast.Module) -> list[str]:
    names: list[str] = []
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.append(node.name)
    return names


def _looks_like_full_file(code: str) -> bool:
    stripped = code.strip()
    if not stripped:
        return False
    tree = _parse_or_none(stripped)
    if tree is None:
        return False
    has_import = any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in tree.body)
    defs = _top_level_defs(tree)
    lines = len(stripped.splitlines())
    if has_import and lines >= 8:
        return True
    if "__name__" in stripped and "main" in stripped:
        return True
    if len(defs) >= 2:
        return True
    return lines >= 25


def _extract_node_source(original: str, node: ast.AST) -> str:
    lines = original.splitlines()
    start = node.lineno - 1
    end = getattr(node, "end_lineno", node.lineno) or node.lineno
    return "\n".join(lines[start:end])


def _replace_node(original: str, name: str, new_source: str, kind: str) -> str | None:
    tree = _parse_or_none(original)
    patch_tree = _parse_or_none(new_source)
    if tree is None or patch_tree is None:
        return None

    patch_node = None
    for node in patch_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            patch_node = node
            break
    if patch_node is None:
        return None

    lines = original.splitlines()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            start = node.lineno - 1
            end = (getattr(node, "end_lineno", node.lineno) or node.lineno)
            new_lines = new_source.splitlines()
            merged = lines[:start] + new_lines + lines[end:]
            return "\n".join(merged) + ("\n" if original.endswith("\n") else "")

    return None


def merge_code(original: str, patch_or_code: str) -> MergeResult:
    """Merge model output into existing source without destroying structure."""
    patch = patch_or_code.strip()
    if not patch:
        return MergeResult(original, "passthrough")

    if patch.startswith("---") or patch.startswith("+++"):
        return MergeResult(patch_or_code_fallback(original, patch), "passthrough")

    if _looks_like_full_file(patch):
        return MergeResult(patch, "full_file")

    orig_tree = _parse_or_none(original)
    patch_tree = _parse_or_none(patch)
    if orig_tree is None or patch_tree is None:
        return MergeResult(patch_or_code_fallback(original, patch), "passthrough")

    patch_defs = [
        n for n in patch_tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    if len(patch_defs) == 1 and len(_top_level_defs(orig_tree)) >= 1:
        node = patch_defs[0]
        kind = "class_replace" if isinstance(node, ast.ClassDef) else "function_replace"
        merged = _replace_node(original, node.name, patch, kind)
        if merged:
            return MergeResult(merged, kind)

    if not original.strip():
        return MergeResult(patch, "full_file")

    return MergeResult(patch_or_code_fallback(original, patch), "passthrough")


def patch_or_code_fallback(original: str, new_code: str) -> str:
    if len(new_code.strip()) > 10:
        return new_code
    return original
