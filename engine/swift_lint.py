"""Swift static analysis — catch common iOS/SwiftUI mistakes before compile."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SwiftLintIssue:
    line: int
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class SwiftLintResult:
    ok: bool
    issues: tuple[SwiftLintIssue, ...]

    @property
    def summary(self) -> str:
        if not self.issues:
            return "OK"
        return "\n".join(f"Line {i.line}: {i.message}" for i in self.issues[:10])


_INVALID_SWIFT: list[tuple[str, str]] = [
    (r"\b@StateObject\b.*\[String\]", "@StateObject requires ObservableObject class, not [String] — use @State for value types"),
    (r"\b@ObservedObject\b.*=\s*\[", "@ObservedObject cannot wrap array literals — use @State or a ViewModel class"),
    (r"\bUIHostingController\b", "Prefer pure SwiftUI @main App — avoid UIHostingController in new SwiftUI apps"),
    (r"\bimport UIKit\b", "SwiftUI app should import SwiftUI, not UIKit (unless mixing intentionally)"),
    (r"\bNavigationView\b", "NavigationView is deprecated — use NavigationStack"),
]

_REQUIRED_SWIFTUI_APP = (
    r"@main",
    r"struct\s+\w+\s*:\s*App",
    r"import SwiftUI",
)


def _brace_balance(code: str) -> bool:
    stack: list[str] = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    closes = set(pairs.values())
    in_string = False
    escape = False
    for ch in code:
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch in pairs:
            stack.append(pairs[ch])
        elif ch in closes:
            if not stack or stack[-1] != ch:
                return False
            stack.pop()
    return len(stack) == 0


def lint_swift(code: str, *, require_app_entry: bool = True) -> SwiftLintResult:
    """Lint Swift source with iOS/SwiftUI-focused rules."""
    issues: list[SwiftLintIssue] = []

    if not code.strip():
        return SwiftLintResult(False, (SwiftLintIssue(0, "Empty file"),))

    if not _brace_balance(code):
        issues.append(SwiftLintIssue(0, "Unbalanced braces/brackets/parens"))

    lines = code.splitlines()
    for i, line in enumerate(lines, 1):
        for pattern, msg in _INVALID_SWIFT:
            if re.search(pattern, line):
                issues.append(SwiftLintIssue(i, msg, "error"))

    if require_app_entry and "import SwiftUI" in code:
        for pattern in _REQUIRED_SWIFTUI_APP:
            if not re.search(pattern, code):
                issues.append(SwiftLintIssue(0, f"SwiftUI app missing: {pattern}", "error"))

    # struct View must have body
    for m in re.finditer(r"struct\s+(\w+)\s*:\s*View\s*\{", code):
        name = m.group(1)
        if f"var body" not in code[code.find(m.group(0)):]:
            issues.append(SwiftLintIssue(0, f"View '{name}' missing var body", "error"))

    errors = [i for i in issues if i.severity == "error"]
    return SwiftLintResult(len(errors) == 0, tuple(errors))
