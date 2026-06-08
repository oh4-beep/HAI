"""Language detection and file-type routing."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from engine.workspace import ProjectWorkspace


class Language(str, Enum):
    PYTHON = "python"
    SWIFT = "swift"


IOS_SIGNALS = (
    "swift", "swiftui", "ios", "iphone", "ipad", "xcode", "uikit",
    "watchos", "macos app", "ios app", "apple", "viewcontroller",
    "contentview", "content view", "content_view",
)

PYTHON_SIGNALS = (
    "python", ".py", "customtkinter", "tkinter", "pip ", "pytest",
)


def detect_language(
    text: str,
    filename: str | None = None,
    *,
    ws: ProjectWorkspace | None = None,
) -> Language:
    """Infer target language from request text, filename, or workspace."""
    if filename:
        ext = Path(filename).suffix.lower()
        if ext == ".swift":
            return Language.SWIFT
        if ext == ".py":
            return Language.PYTHON

    lower = text.lower()

    if ws is not None and ws.find_xcode_project() is not None:
        if any(s in lower for s in IOS_SIGNALS) or "todo" in lower or "to do" in lower:
            return Language.SWIFT

    ios_score = sum(1 for s in IOS_SIGNALS if s in lower)
    py_score = sum(1 for s in PYTHON_SIGNALS if s in lower)
    if ios_score > py_score:
        return Language.SWIFT
    if "todo" in lower or "to do" in lower:
        if ios_score > 0 or (ws is not None and ws.find_xcode_project() is not None):
            return Language.SWIFT
    if py_score > 0:
        return Language.PYTHON
    return Language.PYTHON


def is_swift_path(path: str | Path) -> bool:
    return str(path).endswith(".swift")


def default_extension(language: Language) -> str:
    return ".swift" if language == Language.SWIFT else ".py"
