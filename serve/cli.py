"""HAI CLI — talk to it like Claude Code. One sentence, working code out."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated, Optional

import typer

from engine.agent import handle, set_workspace
from engine.workspace import ProjectWorkspace, sanitize_path
from serve.ui import (
    agent_progress,
    ask_prompt,
    console,
    print_goodbye,
    print_open_success,
    print_result,
    print_status,
    print_welcome,
    setup_cli_logging,
    working_spinner,
)

app = typer.Typer(
    name="hai",
    help="HAI — tell it what you want in plain English.",
    no_args_is_help=False,
    invoke_without_command=True,
    rich_markup_mode="rich",
)


def _setup_env() -> None:
    root = Path(__file__).parent.parent.resolve()
    os.environ.setdefault("HAI_INFERENCE", "mps")
    os.environ.setdefault("HAI_TURBO", "1")
    # Best-of-N: sample several diverse drafts and keep the one that actually
    # holds up under execution. The biggest quality lever for a small model.
    os.environ.setdefault("HAI_BEST_OF", "3")
    os.environ.setdefault("HAI_MAX_CONTEXT", "2000000")
    if not os.environ.get("HAI_PROJECT"):
        os.environ["HAI_PROJECT"] = str(Path.cwd().resolve())
    os.environ.pop("HAI_USE_FIXER_ADAPTER", None)
    router = root / "checkpoints" / "hai-router"
    if router.is_dir():
        os.environ.setdefault("HAI_ROUTER_CHECKPOINT", str(router))
    setup_cli_logging()


def _run_async(coro: object) -> object:
    return asyncio.run(coro)  # type: ignore[arg-type]


def _repl() -> None:
    ws = ProjectWorkspace.current()
    set_workspace(ws)

    from engine.project_kind import recover_habit_tracker_if_corrupted

    if recover_habit_tracker_if_corrupted(ws):
        console.print("[dim]Restored habit tracker files (removed todo contamination).[/]")

    print_welcome(ws.root)

    while True:
        try:
            text = ask_prompt()
            if not text.strip():
                continue
        except (EOFError, KeyboardInterrupt):
            console.print()
            print_goodbye()
            break

        from engine.intent import is_blank_message

        if is_blank_message(text):
            continue
        if text.lower() in ("exit", "quit", "q", ":q"):
            print_goodbye()
            break

        with agent_progress():
            result = _run_async(handle(text))
        print_result(result)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    prompt: Annotated[Optional[list[str]], typer.Argument(help="Tell HAI what to do")] = None,
    open_path: Annotated[Optional[Path], typer.Option("--open", help="Open a project folder and start REPL")] = None,
) -> None:
    _setup_env()

    if open_path:
        path = sanitize_path(open_path)
        if str(open_path) in (".", "./"):
            path = Path.cwd().resolve()
        ws = ProjectWorkspace.open(path)
        set_workspace(ws)
        os.environ["HAI_PROJECT"] = str(ws.root)
        print_open_success(ws.root)
        
        if ctx.invoked_subcommand is not None:
            return
            
        if prompt:
            text = " ".join(prompt)
            with agent_progress():
                result = _run_async(handle(text))
            print_result(result)
            if not result.success:
                raise typer.Exit(code=1)
            return

        _repl()
        return

    if ctx.invoked_subcommand is not None:
        return

    if prompt:
        text = " ".join(prompt)
        ws = ProjectWorkspace.current()
        set_workspace(ws)
        with agent_progress():
            result = _run_async(handle(text))
        print_result(result)
        if not result.success:
            raise typer.Exit(code=1)
        return

    _repl()


@app.command()
def chat() -> None:
    """Start interactive chat."""
    _setup_env()
    _repl()


@app.command("open")
def open_cmd(
    folder: Path = typer.Argument(Path("."), help="Folder to work in"),
) -> None:
    """Open a project folder."""
    _setup_env()
    path = sanitize_path(folder)
    if str(folder) in (".", "./"):
        path = Path.cwd().resolve()
    ws = ProjectWorkspace.open(path)
    set_workspace(ws)
    print_open_success(ws.root)


@app.command()
def run(
    file: Path = typer.Argument(..., help="File to run"),
) -> None:
    """Run a Python or Swift file."""
    _setup_env()
    with agent_progress():
        result = _run_async(handle(f"run {file.name}"))
    print_result(result)


@app.command()
def status() -> None:
    """Show current project."""
    _setup_env()
    ws = ProjectWorkspace.current()
    files = ws.list_files()
    print_status(ws.root, files)


if __name__ == "__main__":
    app()


def entrypoint() -> None:
    """Console script entry — `hai` from any directory after install."""
    app()
