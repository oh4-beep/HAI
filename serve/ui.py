"""HAI CLI presentation layer — banners, panels, spinners, result cards."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from rich import box
from rich.align import Align
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt
from rich.rule import Rule
from rich.style import Style
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

console = Console(highlight=False)

ACCENT = "#6C5CE7"
ACCENT2 = "#00CEC9"
SUCCESS = "#00B894"
ERROR = "#FF7675"
MUTED = "#636E72"

BANNER = r"""
 _   _    _    ___ 
| | | |  / \  |_ _|
| |_| | / _ \  | | 
|  _  |/ ___ \ | | 
|_| |_/_/   \_\___|
"""

SPINNER_LABEL = "Thinking"


def setup_cli_logging() -> None:
    try:
        from loguru import logger

        logger.remove()
        logger.add(lambda msg: None, level="WARNING")
    except ImportError:
        pass


def _short_path(path: Path, max_len: int = 48) -> str:
    text = str(path)
    if len(text) <= max_len:
        return text
    return "…" + text[-(max_len - 1) :]


def _infer_syntax_lang(file_path: Path | None, code: str) -> str:
    if file_path and file_path.suffix == ".swift":
        return "swift"
    if file_path and file_path.suffix == ".py":
        return "python"
    if "import SwiftUI" in code or "@main" in code:
        return "swift"
    return "python"


def print_banner(compact: bool = False) -> None:
    if compact:
        console.print(
            Text.assemble(
                (" HAI ", Style(color="white", bgcolor=ACCENT, bold=True)),
                (" coding agent ", Style(color=ACCENT2)),
            )
        )
        return

    logo = Text(BANNER.strip("\n"), style=Style(color=ACCENT, bold=True))
    tagline = Text("Mixture-of-Specialists · Python & Swift/iOS", style=MUTED)
    console.print(
        Panel(
            Align.center(Group(logo, Text(""), tagline)),
            border_style=ACCENT,
            box=box.ROUNDED,
            padding=(0, 2),
        )
    )


def _is_habit_xcode_project(ws: "ProjectWorkspace") -> bool:
    from engine.project_kind import is_habit_tracker_project

    return is_habit_tracker_project(ws)


def _project_hints(project: Path) -> list[tuple[str, str]]:
    """Context-aware example prompts based on workspace contents."""
    from engine.workspace import ProjectWorkspace

    ws = ProjectWorkspace(root=project)
    if ws.find_xcode_project():
        if _is_habit_xcode_project(ws):
            return [
                ("Build", "full habit tracker split into Models/ Store/ Views/"),
                ("Feature", "add a second habit with tap to mark today"),
                ("Persist", "save habits with UserDefaults JSON"),
                ("Run", "run"),
            ]
        return [
            ("Refine", "complete the todo app — add edit on swipe left"),
            ("Refine", "swipe right to delete tasks"),
            ("Persist", "add task persistence with UserDefaults"),
            ("Run", "run"),
        ]
    py_files = ws.list_files("*.py")
    if py_files:
        sample = py_files[0].name
        return [
            ("Build", "todo list app with customtkinter"),
            ("Run", "run"),
            ("Fix", f"fix {sample} bug"),
            ("Add", "add delete button to the list"),
        ]
    return [
        ("Build", "todo list app with customtkinter"),
        ("iOS", "swiftui todo app for iphone"),
        ("Run", "run"),
        ("Fix", "fix todo.py scoring bug"),
    ]


def print_welcome(project: Path) -> None:
    print_banner()

    info = Table.grid(padding=(0, 2))
    info.add_column(style=MUTED, justify="right")
    info.add_column()
    info.add_row("Project", f"[bold cyan]{_short_path(project)}[/]")
    info.add_row("Backend", f"[dim]{os.environ.get('HAI_INFERENCE', 'mps')}[/]")
    info.add_row("Turbo", f"[dim]{'on' if os.environ.get('HAI_TURBO', '1') == '1' else 'off'}[/]")

    examples = Table(show_header=False, box=box.SIMPLE, padding=(0, 1), expand=True)
    examples.add_column(style=f"bold {ACCENT2}")
    examples.add_column(style="dim")
    for label, hint in _project_hints(project):
        examples.add_row(label, hint)

    console.print(
        Panel(
            Group(info, Rule(style=MUTED), examples),
            title="[bold white]Welcome[/]",
            subtitle="[dim]Type naturally — no commands required[/]",
            border_style=ACCENT2,
            box=box.ROUNDED,
            padding=(1, 2),
        )
    )
    console.print()


def print_status(project: Path, files: list[Path]) -> None:
    table = Table(title="Project Status", box=box.ROUNDED, border_style=ACCENT)
    table.add_column("Key", style=MUTED)
    table.add_column("Value")
    table.add_row("Root", str(project))
    table.add_row("Files", ", ".join(str(f) for f in files[:8]) or "[dim](empty)[/]")
    console.print(table)


def print_open_success(project: Path) -> None:
    console.print(
        Panel(
            f"[green]✓[/green] Opened [bold cyan]{_short_path(project, 60)}[/]\n\n"
            "[dim]Try:[/] [bold]hai[/] [italic]\"ios todo app in swiftui\"[/]",
            title="[bold]Project ready[/]",
            border_style=SUCCESS,
            box=box.ROUNDED,
        )
    )


def print_result(result: object) -> None:
    from engine.agent import AgentResult

    if not isinstance(result, AgentResult):
        return

    if result.action == "chat":
        if result.message.strip():
            console.print(f"[dim]{result.message}[/]")
        return

    border = SUCCESS if result.success else ERROR
    icon = "✓" if result.success else "✗"
    title = f"[bold]{icon}[/bold] {'Done' if result.success else 'Failed'}"

    body_parts: list[object] = []

    if result.code.strip():
        lang = _infer_syntax_lang(result.file_path, result.code)
        syntax = Syntax(
            result.code,
            lang,
            theme="monokai",
            line_numbers=True,
            word_wrap=True,
            background_color="#1e1e1e",
        )
        fname = result.file_path.name if result.file_path else f"code.{lang}"
        body_parts.append(
            Panel(syntax, title=f"[dim]{fname}[/]", border_style="dim", box=box.SIMPLE_HEAVY)
        )

    body_parts.append(Markdown(result.message))

    if result.file_path and result.success:
        body_parts.append(Text(f"\n→ {result.file_path}", style=Style(color=ACCENT2, dim=True)))

    console.print(
        Panel(
            Group(*body_parts),
            title=title,
            border_style=border,
            box=box.ROUNDED,
            padding=(1, 2),
        )
    )
    console.print()


def print_goodbye() -> None:
    console.print(
        Panel(
            Align.center(Text("See you next time.", style=MUTED)),
            border_style=MUTED,
            box=box.ROUNDED,
            padding=(0, 2),
        )
    )


def ask_prompt() -> str:
    console.print(Rule(style=f"dim {MUTED}"))
    return Prompt.ask(
        Text.assemble(("› ", Style(color=ACCENT, bold=True)), ("you", Style(color=MUTED)))
    ).strip()


@contextmanager
def working_spinner(label: str = "Working") -> Iterator[None]:
    with Progress(
        SpinnerColumn(style=ACCENT2),
        TextColumn("[bold]{task.description}[/]"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task(label, total=None)
        yield


@contextmanager
def agent_progress() -> Iterator[None]:
    with Progress(
        SpinnerColumn(style=ACCENT2),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as progress:
        progress.add_task(f"[{ACCENT}]{SPINNER_LABEL}[/]…", total=None)
        yield
