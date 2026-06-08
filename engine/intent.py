"""Intent parsing and filename inference for the agent."""

from __future__ import annotations

import re
from enum import Enum

from engine.game_templates import match_template
from engine.ios_templates import PROJECT_NAMES, match_ios_template, wants_content_view
from engine.languages import Language, detect_language
from engine.workspace import ProjectWorkspace
from engine.xcode_scaffolds import match_xcode_scaffold, wants_multi_file_xcode_scaffold


class Intent(str, Enum):
    CREATE = "create"
    REFINE = "refine"
    RUN = "run"
    FIX = "fix"
    OPEN = "open"
    STATUS = "status"
    CHAT = "chat"


UI_FEATURE_WORDS = (
    "delete", "swipe", "remove", "toggle", "complete", "task", "checkmark",
    "strikethrough", "textfield", "text field", "button", "list", "tap",
    "edit", "rename", "leading", "trailing", "persist", "save", "due date",
    "category", "finish", "adding",
)

REFINEMENT_PHRASES = (
    "complete the", "finish the", "finish up", "keep working", "add buttons",
    "adding ", "please ", "hey ", "bro ", "can you ", "could you ",
)

CORRECTION_PHRASES = (
    "no i mean", "no, i mean", "in the swift", "swift app", "not python",
    "in swift", "the swift ui", "contentview", "content view",
)


def is_refinement(text: str) -> bool:
    """Follow-up that edits the current app rather than starting fresh."""
    if wants_multi_file_xcode_scaffold(text) and match_xcode_scaffold(text):
        return False
    lower = text.lower().strip()
    if any(p in lower for p in CORRECTION_PHRASES):
        return True
    if any(p in lower for p in REFINEMENT_PHRASES):
        return True
    if any(lower.startswith(s) for s in (
        "make ", "add ", "change ", "update ", "enable ", "allow ", "also ",
        "fix ", "please ", "hey ", "bro ",
    )):
        return True
    if "so i can" in lower or "so that i can" in lower:
        return True
    if any(w in lower for w in UI_FEATURE_WORDS):
        return True
    if "complete" in lower and any(w in lower for w in ("todo", "app", "task", "list")):
        return True
    if "finish" in lower and any(w in lower for w in ("todo", "app", "task", "list")):
        return True
    return False


def is_xcode_multi_file_scaffold(text: str, ws: ProjectWorkspace | None = None) -> bool:
    """Multi-file Xcode scaffold (Models/, Store/, Views/) instead of ContentView-only."""
    if not wants_multi_file_xcode_scaffold(text):
        return False
    if match_xcode_scaffold(text) is None:
        return False
    if ws is not None and ws.find_xcode_project() is None:
        return False
    return True


def is_greenfield_create(text: str) -> bool:
    """Brand-new app/file request, not a follow-up tweak."""
    lower = text.lower().strip()
    if is_refinement(text):
        if any(w in lower for w in ("from scratch", "new app")):
            return True
        if any(lower.startswith(s) for s in ("create ", "build ", "scaffold ", "generate ", "write ")):
            if not any(w in lower for w in ("complete", "finish", "adding", "add ")):
                return True
        return False
    if any(w in lower for w in ("from scratch", "new app", "todo list app", "todo app", "simple app")):
        return True
    return any(lower.startswith(s) for s in ("create ", "build ", "scaffold ", "generate ", "write "))


def resolve_edit_target(
    message: str,
    ws: ProjectWorkspace,
    session_last_file: str = "",
) -> str | None:
    """Pick the file to edit for a follow-up request."""
    from engine.project_kind import is_habit_tracker_project, resolve_habit_edit_target

    lower = message.lower()

    if is_habit_tracker_project(ws):
        habit_target = resolve_habit_edit_target(message, ws)
        if habit_target is not None:
            return habit_target

    if any(p in lower for p in CORRECTION_PHRASES):
        from engine.xcode import find_content_view

        cv = find_content_view(ws)
        if cv is not None:
            return str(cv)

    if session_last_file and ws.rel_path(session_last_file).exists():
        if is_refinement(message) and not is_greenfield_create(message):
            return session_last_file

    if ws.find_xcode_project():
        from engine.xcode import find_content_view

        cv = find_content_view(ws)
        if cv is not None and (
            is_refinement(message)
            or any(w in lower for w in UI_FEATURE_WORDS)
            or any(p in lower for p in REFINEMENT_PHRASES)
        ):
            return str(cv)

    return None


def infer_filename(
    description: str,
    ws: ProjectWorkspace | None = None,
    session_last_file: str = "",
) -> str:
    ws = ws or ProjectWorkspace.current()

    if is_refinement(description) and not is_greenfield_create(description):
        target = resolve_edit_target(description, ws, session_last_file)
        if target is not None:
            return target

    # Multi-file Xcode scaffold → ContentView is the entry wrapper, not the only file
    if is_xcode_multi_file_scaffold(description, ws):
        from engine.xcode import find_content_view

        cv = find_content_view(ws)
        if cv is not None:
            return str(cv)
        xproj = ws.find_xcode_project()
        if xproj is not None:
            return f"{xproj.stem}/ContentView.swift"

    from engine.project_kind import detect_project_kind

    if ws.find_xcode_project() and detect_project_kind(ws) == "habit_tracker":
        from engine.xcode import find_content_view

        cv = find_content_view(ws)
        if cv is not None:
            return str(cv)

    # Existing Xcode project → edit ContentView in place before Python templates
    if ws.find_xcode_project():
        from engine.xcode import find_content_view

        lower = description.lower()
        if (
            detect_project_kind(ws) != "habit_tracker"
            and (
                match_ios_template(description)
                or wants_content_view(description)
                or "todo" in lower
                or "to do" in lower
            )
        ):
            cv = find_content_view(ws)
            if cv is not None:
                return str(cv)

    lang = detect_language(description, ws=ws)

    if lang == Language.SWIFT:
        ios_key = match_ios_template(description)
        # Existing Xcode project → edit ContentView.swift in place
        if ws.find_xcode_project() and ios_key == "todo":
            from engine.xcode import find_content_view

            cv = find_content_view(ws)
            if cv is not None:
                return str(cv)
        if ios_key or wants_content_view(description) or "todo" in description.lower():
            cv = None
            if ws.find_xcode_project():
                from engine.xcode import find_content_view

                cv = find_content_view(ws)
            if cv is not None:
                return str(cv)

        if ios_key:
            name = PROJECT_NAMES[ios_key]
            return f"{name}/Sources/{name}/{name}.swift"

        m = re.search(r"(\w+\.swift)\b", description, re.IGNORECASE)
        if m:
            return m.group(1)

        if ws.find_xcode_project():
            from engine.xcode import find_content_view

            cv = find_content_view(ws)
            if cv is not None:
                return str(cv)

        words = re.findall(r"[a-z]{3,}", description.lower())
        skip = {
            "create", "make", "build", "write", "swift", "swiftui", "ios", "iphone",
            "ipad", "xcode", "with", "the", "and", "for", "app", "using", "simple",
            "minimal", "just", "folder", "view", "content",
        }
        words = [w for w in words if w not in skip][:2]
        base = "".join(w.capitalize() for w in words) or "MyApp"
        if not base.endswith("App"):
            base += "App"
        return f"{base}/Sources/{base}/{base}.swift"

    matched = match_template(description)
    if matched:
        return matched

    m = re.search(r"(\w+\.py)\b", description, re.IGNORECASE)
    if m:
        return m.group(1)

    words = re.findall(r"[a-z]{3,}", description.lower())
    skip = {
        "create", "make", "build", "write", "python", "game", "with", "the", "and",
        "for", "that", "computer", "player", "versus", "against", "customtkinter",
        "tkinter", "list", "with",
    }
    words = [w for w in words if w not in skip][:3]
    if words:
        return "_".join(words) + ".py"
    return "main.py"


def is_blank_message(message: str) -> bool:
    """True for empty, whitespace-only, or meaningless paste fragments."""
    text = message.strip()
    if not text:
        return True
    if len(text) <= 2 and not any(ch.isalnum() for ch in text):
        return True
    return False


def parse_intent(message: str) -> tuple[Intent, str]:
    text = message.strip()
    if is_blank_message(message):
        return Intent.CHAT, ""
    lower = text.lower()

    if lower in ("status", "pwd", "where"):
        return Intent.STATUS, text
    if lower.startswith("open "):
        return Intent.OPEN, text[5:].strip()
    if lower.startswith("run "):
        return Intent.RUN, text[4:].strip()
    if lower.startswith("fix "):
        return Intent.FIX, text[4:].strip()
    if lower in ("run it", "run", "play it", "play", "start it", "start"):
        return Intent.RUN, "last"

    create_markers = ("create", "make", "build", "write", "generate", "scaffold")
    if any(lower.startswith(m + " ") or lower == m for m in create_markers):
        if is_refinement(text) and not is_greenfield_create(text):
            return Intent.REFINE, text
        for m in create_markers:
            if lower.startswith(m):
                payload = text[len(m):].strip(" :,-")
                return Intent.CREATE, payload or text

    build_signals = (
        "game", "app", "script", "program", "function", "api", "cli",
        "in python", ".py", "swift", "swiftui", "ios", "iphone", ".swift",
        "to do", "todo", "content view", "contentview",
    )
    if is_refinement(text) and not is_greenfield_create(text):
        return Intent.REFINE, text
    if any(s in lower for s in build_signals):
        return Intent.CREATE, text

    return Intent.CHAT, text
