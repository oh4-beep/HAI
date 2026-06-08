"""Static analysis gate — catch bugs before runtime."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LintIssue:
    line: int
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class LintResult:
    ok: bool
    issues: tuple[LintIssue, ...]

    @property
    def summary(self) -> str:
        if not self.issues:
            return "OK"
        return "\n".join(f"Line {i.line}: {i.message}" for i in self.issues[:10])


_INVALID_APIS: list[tuple[str, str, str]] = [
    (r"\bctk\.CTkListbox\b", "customtkinter has no CTkListbox — use CTkScrollableFrame + CTkButton"),
    (r"\bctk\.CTkText\b(?!\w)", "customtkinter has CTkTextbox not CTkText"),
]


class _ScopeVisitor(ast.NodeVisitor):
    BUILTINS = {
        "print", "len", "range", "int", "str", "float", "bool", "list", "dict",
        "set", "tuple", "type", "isinstance", "enumerate", "zip", "map", "filter",
        "sum", "min", "max", "abs", "round", "open", "input", "super", "property",
        "staticmethod", "classmethod", "any", "all", "sorted", "reversed",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "RuntimeError", "AttributeError", "NameError", "ImportError",
        "True", "False", "None", "NotImplemented", "Ellipsis", "__name__",
    }

    def __init__(self) -> None:
        self.scopes: list[set[str]] = [set(self.BUILTINS)]
        self.issues: list[LintIssue] = []

    def _define(self, name: str) -> None:
        self.scopes[-1].add(name)

    def _lookup(self, name: str, node: ast.AST) -> None:
        if name.startswith("_") or name in ("self", "cls"):
            return
        for scope in reversed(self.scopes):
            if name in scope:
                return
        line = getattr(node, "lineno", 0)
        self.issues.append(LintIssue(line, f"Undefined name '{name}'", "error"))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._define(alias.asname or alias.name.split(".")[0])

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            self._define(alias.asname or alias.name)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if len(self.scopes) == 1:
            self._define(node.name)
        self.scopes.append(set())
        for arg in node.args.args + node.args.kwonlyargs:
            self._define(arg.arg)
        if node.args.vararg:
            self._define(node.args.vararg.arg)
        if node.args.kwarg:
            self._define(node.args.kwarg.arg)
        self.generic_visit(node)
        self.scopes.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._define(node.name)
        self.scopes.append(set())
        self.generic_visit(node)
        self.scopes.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self._collect_assign_targets(target)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if isinstance(node.target, ast.Name):
            self._define(node.target.id)
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        self._collect_assign_targets(node.target)
        self.generic_visit(node)

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            if item.optional_vars and isinstance(item.optional_vars, ast.Name):
                self._define(item.optional_vars.id)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name:
            self._define(node.name)
        self.generic_visit(node)

    def visit_Global(self, node: ast.Global) -> None:
        for name in node.names:
            self._define(name)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self._lookup(node.id, node)

    def _collect_assign_targets(self, target: ast.AST) -> None:
        if isinstance(target, ast.Name):
            self._define(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                self._collect_assign_targets(elt)


def _check_invalid_apis(code: str) -> list[LintIssue]:
    issues: list[LintIssue] = []
    for i, line in enumerate(code.splitlines(), 1):
        for pattern, msg in _INVALID_APIS:
            if re.search(pattern, line):
                issues.append(LintIssue(i, msg, "error"))
    return issues


def lint_python(code: str) -> LintResult:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return LintResult(False, (LintIssue(exc.lineno or 0, f"SyntaxError: {exc.msg}"),))

    visitor = _ScopeVisitor()
    visitor.visit(tree)
    issues = list(visitor.issues) + _check_invalid_apis(code)
    errors = [i for i in issues if i.severity == "error"]
    return LintResult(len(errors) == 0, tuple(errors))
