"""HAI Agent Loop — plan, act, verify, repeat until done."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from loguru import logger

from engine.code_utils import is_stub_output
from engine.intent import (
    infer_filename,
    is_greenfield_create,
    is_refinement,
    is_xcode_multi_file_scaffold,
    resolve_edit_target,
)
from engine.xcode_scaffolds import match_xcode_scaffold, scaffold_xcode_app
from engine.ios_compose import compose_ios, refine_habit_tracker, refine_ios
from engine.project_kind import is_habit_tracker_project, recover_habit_tracker_if_corrupted
from engine.languages import Language, detect_language, is_swift_path
from engine.router import TaskType
from engine.session import load_session, save_session
from engine.specialists import SpecialistPool, build_repair_prompt
from engine.tools import lint_file, list_dir, run_file, write_file
from engine.turbo import compose_file
from engine.workspace import ProjectWorkspace


@dataclass
class AgentTurn:
    success: bool
    message: str
    file_path: str | None = None
    code: str = ""
    steps: list[str] = field(default_factory=list)


async def _repair_file(
    ws: ProjectWorkspace,
    path: str,
    code: str,
    error: str,
    pool: SpecialistPool,
) -> str:
    lang = Language.SWIFT if is_swift_path(path) else Language.PYTHON
    prompt = build_repair_prompt(code, error, path, language=lang)
    os.environ["HAI_USE_FIXER_ADAPTER"] = "1"
    try:
        from engine.code_utils import ensure_valid_python_indent, extract_full_file_code, extract_full_swift_code

        specialist = pool.get(TaskType.FIX)
        raw = await specialist.generate(prompt)
        if lang == Language.SWIFT:
            fixed = extract_full_swift_code(raw).strip()
        else:
            fixed = ensure_valid_python_indent(extract_full_file_code(raw))
        if fixed.strip() and not is_stub_output(fixed):
            result = write_file(ws, path, fixed, merge=False)
            if result.ok:
                return fixed
    finally:
        os.environ.pop("HAI_USE_FIXER_ADAPTER", None)
    return code


def _ios_success_message(ios, *, refined: bool = False) -> str:
    if ios.source == "patch":
        source_note = "targeted SwiftUI patches"
    elif ios.source == "template":
        source_note = "curated SwiftUI template"
    elif ios.source == "ai":
        source_note = "AI refinement + xcodebuild verify"
    else:
        source_note = "Qwen + verify"

    feature_line = ""
    if getattr(ios, "feature_summary", ""):
        feature_line = f"\n\n{ios.feature_summary}"

    verb = "Updated" if refined else "Created"
    return (
        f"{verb} [bold]{ios.main_file}[/bold] ({source_note}).{feature_line}"
        + "\n\nOpen in **Xcode** and press ⌘R to run on simulator."
        + "\nType **run** to verify build."
    )


def _ios_complete_ok(ios) -> bool:
    return ios.verified and ios.lint_ok and ios.build_ok


def _ios_failure_message(ios, description: str) -> str:
    summary = getattr(ios, "feature_summary", "") or "Could not apply the requested changes."
    return (
        f"Couldn't fully update [bold]{ios.main_file}[/bold] yet.\n\n{summary}"
        + "\n\nTry rephrasing (e.g. \"swipe left to edit, swipe right to delete\")"
        + " or type **fix ContentView.swift** with more detail."
    )


async def run_agent(
    message: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    max_repairs: int = 3,
) -> AgentTurn:
    steps: list[str] = []
    lower = message.lower().strip()
    session = load_session(ws)

    if lower.startswith("run ") or lower in ("run", "run it", "play it"):
        fname = message[4:].strip() if lower.startswith("run ") else ""
        if not fname or fname in ("it", "last"):
            if session.last_file and ws.rel_path(session.last_file).exists():
                fname = session.last_file
            else:
                files = ws.list_files()
                fname = str(files[0]) if files else ""
        if not fname:
            return AgentTurn(False, "Nothing to run.", steps=steps)
        result = run_file(ws, fname)
        steps.append(f"run {fname}")
        hint = " (open in Xcode for iOS Simulator)" if is_swift_path(fname) and result.ok else ""
        return AgentTurn(result.ok, (result.output or "Done.") + hint, file_path=fname, steps=steps)

    if lower.strip() in ("fix", "fix it", "fix project", "repair"):
        if recover_habit_tracker_if_corrupted(ws):
            steps.append("recover habit tracker")
            from engine.xcode import find_content_view

            cv = find_content_view(ws)
            main = str(cv) if cv else None
            code = ws.rel_path(main).read_text(encoding="utf-8") if main else ""
            return AgentTurn(
                True,
                "Restored habit tracker files (removed todo contamination).",
                file_path=main,
                code=code,
                steps=steps,
            )

    fix_match = re.match(r"fix\s+(\S+\.(?:py|swift))\s*(.*)", message, re.IGNORECASE)
    if fix_match or lower.startswith("fix "):
        fname = fix_match.group(1) if fix_match else infer_filename(message, ws, session.last_file)
        issue = fix_match.group(2).strip() if fix_match else message[4:].strip()
        if not ws.rel_path(fname).exists():
            return AgentTurn(False, f"{fname} not found.", steps=steps)

        code = ws.rel_path(fname).read_text(encoding="utf-8")
        lint = lint_file(ws, fname)
        steps.append(f"read {fname}")
        error = issue or lint.output

        if lint.ok and not issue:
            run = run_file(ws, fname)
            if run.ok:
                return AgentTurn(True, f"{fname} passes lint and build.", file_path=fname, code=code, steps=steps)
            error = run.output

        for attempt in range(1, max_repairs + 1):
            steps.append(f"repair attempt {attempt}")
            code = await _repair_file(ws, fname, code, error, pool)
            lint = lint_file(ws, fname)
            if not lint.ok:
                error = lint.output
                continue
            run = run_file(ws, fname)
            if run.ok:
                save_session(ws, fname, "swift" if is_swift_path(fname) else "python")
                return AgentTurn(
                    True,
                    f"Fixed {fname} ({attempt} repair{'s' if attempt > 1 else ''}).",
                    file_path=fname,
                    code=code,
                    steps=steps,
                )
            error = run.output

        return AgentTurn(False, f"Could not fix {fname}:\n{error[-800:]}", file_path=fname, code=code, steps=steps)

    edit_target = resolve_edit_target(message, ws, session.last_file)
    if edit_target and is_refinement(message) and not is_greenfield_create(message):
        steps.append(f"refine → {edit_target}")
        if is_swift_path(edit_target):
            original_code = ws.rel_path(edit_target).read_text(encoding="utf-8")
            if is_habit_tracker_project(ws):
                ios = await refine_habit_tracker(message, ws, pool=pool, max_attempts=max_repairs)
            else:
                ios = await refine_ios(message, edit_target, ws, pool=pool, max_attempts=max_repairs)
            steps.append(f"ios refine ({ios.source}, {ios.attempts} attempts)")
            from engine.verify_features import is_noop_change

            ok = _ios_complete_ok(ios) and not is_noop_change(original_code, ios.code)
            if ok:
                save_session(ws, ios.main_file, "swift")
                msg = _ios_success_message(ios, refined=True)
            else:
                msg = _ios_failure_message(ios, message)
            return AgentTurn(
                ok,
                msg,
                file_path=ios.main_file,
                code=ios.code,
                steps=steps,
            )

        code = ws.rel_path(edit_target).read_text(encoding="utf-8")
        if is_stub_output(code):
            return AgentTurn(False, f"{edit_target} contains invalid stub output.", steps=steps)
        original = code
        fixed = await _repair_file(ws, edit_target, code, message, pool)
        lint = lint_file(ws, edit_target)
        from engine.verify_features import is_noop_change

        noop = is_noop_change(original, fixed)
        ok = lint.ok and not is_stub_output(fixed) and not noop
        if ok:
            save_session(ws, edit_target, "python")
        msg = f"Updated {edit_target}." if ok else (
            f"No changes made to {edit_target}." if noop
            else f"Could not update {edit_target}:\n{lint.output[-500:]}"
        )
        return AgentTurn(
            ok,
            msg,
            file_path=edit_target,
            code=fixed,
            steps=steps,
        )

    description = message
    for prefix in ("create", "make", "build", "write", "generate"):
        if lower.startswith(prefix):
            description = message[len(prefix):].strip(" :,-")
            break

    fname = infer_filename(description, ws, session.last_file)
    lang = detect_language(description, fname, ws=ws)
    steps.append(f"plan → {fname} ({lang.value})")

    listing = list_dir(ws)
    if listing.ok:
        logger.debug("Project files:\n{}", listing.output[:200])

    if lang == Language.SWIFT:
        scaffold_key = match_xcode_scaffold(description)
        if scaffold_key and is_xcode_multi_file_scaffold(description, ws):
            ios = scaffold_xcode_app(ws, scaffold_key, description)
            steps.append(f"ios scaffold ({scaffold_key}, {len(ios.files_written)} files)")
            ok = _ios_complete_ok(ios)
            if ok:
                save_session(ws, ios.main_file, "swift")
            files_note = ", ".join(ios.files_written[:4])
            if len(ios.files_written) > 4:
                files_note += f", +{len(ios.files_written) - 4} more"
            msg = _ios_success_message(ios)
            if ios.files_written:
                msg = msg.replace(
                    f"[bold]{ios.main_file}[/bold]",
                    f"[bold]{ios.main_file}[/bold] (+ {len(ios.files_written) - 1} files: {files_note})",
                    1,
                )
            return AgentTurn(
                ok,
                msg,
                file_path=ios.main_file,
                code=ios.code,
                steps=steps,
            )

        ios = await compose_ios(description, fname, ws, pool=pool, max_attempts=3)
        steps.append(f"ios compose ({ios.source}, {ios.attempts} attempts)")
        ok = _ios_complete_ok(ios)
        if ok:
            save_session(ws, ios.main_file, "swift")
        return AgentTurn(
            ok,
            _ios_success_message(ios),
            file_path=ios.main_file,
            code=ios.code,
            steps=steps,
        )

    # Multi-file project? ("FastAPI todo API with sqlite and tests" → several files)
    from engine.multifile import build_project, wants_multifile

    if wants_multifile(description) and os.environ.get("HAI_MULTIFILE", "1").lower() not in ("0", "false", "no"):
        steps.append("multi-file project build")
        project = await build_project(description, ws, pool)
        if project.ok and project.files:
            save_session(ws, project.primary_file, "python")
        return AgentTurn(
            project.ok,
            project.message,
            file_path=project.primary_file,
            code=ws.rel_path(project.primary_file).read_text(encoding="utf-8")
            if ws.rel_path(project.primary_file).exists()
            else "",
            steps=steps,
        )

    turbo = await compose_file(description, fname, ws, pool=pool, max_attempts=4)
    steps.append(f"compose ({turbo.source}, {turbo.attempts} attempts)")

    if not turbo.code or is_stub_output(turbo.code):
        return AgentTurn(False, "Generation failed — empty or stub output.", steps=steps)

    ws.rel_path(fname).write_text(
        turbo.code if turbo.code.endswith("\n") else turbo.code + "\n",
        encoding="utf-8",
    )

    lint = lint_file(ws, fname)
    turbo_code = turbo.code
    if not lint.ok:
        steps.append("lint failed → repair")
        turbo_code = await _repair_file(ws, fname, turbo.code, lint.output, pool)
        lint = lint_file(ws, fname)

    run = run_file(ws, fname)
    steps.append("run check")
    if not run.ok:
        turbo_code = await _repair_file(ws, fname, turbo_code, run.output, pool)
        run = run_file(ws, fname)

    ok = lint.ok and run.ok and not is_stub_output(turbo_code)
    if ok:
        save_session(ws, fname, "python")
    source_note = "curated template" if turbo.source == "template" else "Qwen + verify loop"
    msg = (
        f"Created {fname} via {source_note}"
        + (f" ({turbo.attempts} pass{'es' if turbo.attempts != 1 else ''})" if turbo.attempts else " (instant)")
        + ("" if ok else f"\n⚠ Issues remain:\n{(run.output or lint.output)[-500:]}")
        + "\n\nType **run** to launch it."
    )
    return AgentTurn(ok, msg, file_path=fname, code=turbo_code, steps=steps)
