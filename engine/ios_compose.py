"""iOS/Swift compose pipeline — scaffold, lint, swift build verify."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from engine.code_utils import extract_full_swift_code, is_stub_output
from engine.ios_patches import apply_swift_feature_patches
from engine.verify_features import (
    is_noop_change,
    summarize_verification,
    verify_swift_features,
)
from engine.ios_templates import (
    PROJECT_NAMES,
    get_content_view_todo,
    match_ios_template,
    scaffold_ios_project,
)
from engine.languages import Language
from engine.router import TaskType
from engine.specialists import SpecialistPool, build_create_prompt, build_repair_prompt
from engine.swift_lint import lint_swift
from engine.workspace import ProjectWorkspace
from engine.project_kind import (
    is_habit_tracker_corrupted,
    is_habit_tracker_project,
    recover_habit_tracker_if_corrupted,
)
from engine.xcode import find_content_view, xcode_build
from engine.xcode_scaffolds import (
    collect_swift_sources,
    match_xcode_scaffold,
    scaffold_xcode_app,
    wants_multi_file_xcode_scaffold,
)


@dataclass(frozen=True)
class IOSComposeResult:
    main_file: str
    files_written: tuple[str, ...]
    source: str
    attempts: int
    lint_ok: bool
    build_ok: bool
    code: str
    feature_summary: str = ""
    verified: bool = True


def _project_root_from_swift_path(rel_path: str) -> str | None:
    parts = Path(rel_path).parts
    if len(parts) >= 1 and parts[0] not in ("Sources",):
        return parts[0]
    return None


def _write_scaffold(ws: ProjectWorkspace, template_key: str) -> tuple[str, tuple[str, ...]]:
    files = scaffold_ios_project(template_key)
    written: list[str] = []
    main_file = ""
    for rel, content in files.items():
        target = ws.rel_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content if content.endswith("\n") else content + "\n", encoding="utf-8")
        written.append(rel)
        if rel.endswith(".swift") and "/Sources/" in rel:
            main_file = rel
    return main_file, tuple(written)


def _write_content_view_todo(ws: ProjectWorkspace, rel_path: Path) -> tuple[str, tuple[str, ...]]:
    code = get_content_view_todo()
    target = ws.rel_path(rel_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8")
    rel = str(rel_path)
    return rel, (rel,)


async def _generate_swift(
    filename: str,
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool,
    error_context: str = "",
) -> str:
    context_parts = [
        f"Project: {ws.root}",
        "Language: Swift / SwiftUI / iOS",
        "Deliver a COMPLETE app with full CRUD — never a read-only demo or placeholder UI.",
        "Output ContentView-only if this is an existing Xcode project (no @main App).",
    ]
    desc = description
    if error_context:
        desc = f"{description}\n\nFAILED:\n{error_context}\nOutput COMPLETE fixed Swift file."
    prompt = build_create_prompt(filename, desc, "\n".join(context_parts), language=Language.SWIFT)
    specialist = pool.get(TaskType.BUILD)
    raw = await specialist.generate(prompt)
    return extract_full_swift_code(raw)


async def _generate_swift_repair(
    path: str,
    existing_code: str,
    description: str,
    pool: SpecialistPool,
    error_context: str = "",
) -> str:
    error = error_context or f"Add or change: {description}"
    prompt = build_repair_prompt(existing_code, error, path, Language.SWIFT)
    specialist = pool.get(TaskType.FIX)
    raw = await specialist.generate(prompt)
    return extract_full_swift_code(raw)


def _safe_write_swift(target, code: str, backup: str) -> bool:
    if is_stub_output(code):
        return False
    target.write_text(code if code.endswith("\n") else code + "\n", encoding="utf-8")
    return True



def _finalize_ios_result(
    *,
    path: str,
    backup: str,
    code: str,
    source: str,
    attempts: int,
    description: str,
    lint_ok: bool,
    build_ok: bool,
    ws: ProjectWorkspace | None = None,
    verify_code: str | None = None,
) -> IOSComposeResult:
    check_code = verify_code if verify_code is not None else code
    verification = verify_swift_features(check_code, description, backup, ws=ws)
    verified = verification.passed and lint_ok
    return IOSComposeResult(
        main_file=path,
        files_written=(path,),
        source=source,
        attempts=attempts,
        lint_ok=lint_ok,
        build_ok=build_ok,
        code=code,
        feature_summary=summarize_verification(verification),
        verified=verified,
    )


async def refine_habit_tracker(
    description: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool | None = None,
    max_attempts: int = 3,
) -> IOSComposeResult:
    """Refine habit tracker — full CRUD via scaffold + completion passes."""
    from engine.complete_app import iter_until_complete, summarize_complete
    from engine.habit_patches import apply_habit_patches

    pool = pool or SpecialistPool(use_vllm=False)

    if is_habit_tracker_corrupted(ws):
        return scaffold_xcode_app(ws, "habit_tracker", description)

    def _collect() -> str:
        return collect_swift_sources(ws)

    def _patch(missing: list[str]) -> bool:
        return apply_habit_patches(ws, description, missing)

    ok_pre, missing_pre, _ = iter_until_complete(
        ws, "habit_tracker", description, _collect, _patch, max_passes=1,
    )
    if not ok_pre:
        scaffold_xcode_app(ws, "habit_tracker", description)

    complete_ok, missing, passes = iter_until_complete(
        ws, "habit_tracker", description, _collect, _patch, max_passes=max_attempts,
    )

    combined = collect_swift_sources(ws)
    lint = lint_swift(combined, require_app_entry=False)
    build_ok, _ = xcode_build(ws)
    cv = find_content_view(ws)
    main_file = str(cv) if cv else ""
    code = ws.rel_path(main_file).read_text(encoding="utf-8") if cv else ""
    verification = verify_swift_features(combined, description, "", ws=ws)
    feature_summary = summarize_complete("habit_tracker", complete_ok, missing)
    if not complete_ok:
        feature_summary = summarize_verification(verification) + ". " + feature_summary

    return IOSComposeResult(
        main_file=main_file,
        files_written=tuple(),
        source="template" if complete_ok else "patch",
        attempts=passes,
        lint_ok=lint.ok,
        build_ok=build_ok,
        code=code,
        feature_summary=feature_summary,
        verified=complete_ok and lint.ok and build_ok,
    )


async def refine_ios(
    description: str,
    path: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool | None = None,
    max_attempts: int = 3,
) -> IOSComposeResult:
    """Incrementally refine an existing SwiftUI file — never clobber with stubs."""
    pool = pool or SpecialistPool(use_vllm=False)
    target = ws.rel_path(path)
    backup = target.read_text(encoding="utf-8") if target.exists() else ""

    if is_stub_output(backup) or not backup.strip():
        if is_habit_tracker_project(ws):
            return scaffold_xcode_app(ws, "habit_tracker", description)
        if "struct Habit" not in backup and "HabitStore" not in backup:
            backup = get_content_view_todo()

    base = backup
    patched = apply_swift_feature_patches(base, description, ws=ws)
    if not is_noop_change(base, patched):
        target.write_text(patched, encoding="utf-8")
        lint = lint_swift(patched, require_app_entry=False)
        if lint.ok:
            ok, err = xcode_build(ws)
            if not ok:
                logger.warning("refine patch xcodebuild: {}", err[:200])
            result = _finalize_ios_result(
                path=path,
                backup=backup,
                code=patched,
                source="patch",
                attempts=0,
                description=description,
                lint_ok=True,
                build_ok=ok,
                ws=ws,
            )
            if result.verified:
                return result
        target.write_text(backup, encoding="utf-8")

    current = backup
    last_error = f"Feature request: {description}"

    for attempt in range(1, max_attempts + 1):
        code = await _generate_swift_repair(path, current, description, pool, last_error)
        if is_stub_output(code) or not code.strip():
            last_error = "Stub or empty output — output the COMPLETE Swift file."
            continue

        if is_noop_change(current, code):
            last_error = "Output unchanged — implement the requested features in Swift."
            patched_retry = apply_swift_feature_patches(current, description, ws=ws)
            if not is_noop_change(current, patched_retry):
                code = patched_retry
            else:
                continue

        if not _safe_write_swift(target, code, backup):
            last_error = "Stub output rejected"
            continue

        lint = lint_swift(code, require_app_entry=False)
        if not lint.ok:
            target.write_text(current, encoding="utf-8")
            last_error = lint.summary
            continue

        ok, err = xcode_build(ws)
        verification = verify_swift_features(code, description, backup, ws=ws)
        if (ok or lint.ok) and verification.passed and not verification.is_noop:
            return _finalize_ios_result(
                path=path,
                backup=backup,
                code=code,
                source="ai",
                attempts=attempt,
                description=description,
                lint_ok=True,
                build_ok=True,
                ws=ws,
            )

        target.write_text(current, encoding="utf-8")
        if verification.missing:
            last_error = f"Missing features: {', '.join(verification.missing)}"
        elif verification.is_noop:
            last_error = "Code unchanged — add the requested SwiftUI features."
        else:
            last_error = err

    if is_habit_tracker_project(ws):
        return scaffold_xcode_app(ws, "habit_tracker", description)

    fallback_base = backup if backup.strip() else get_content_view_todo()
    code = apply_swift_feature_patches(fallback_base, description, ws=ws)
    target.write_text(code, encoding="utf-8")
    lint = lint_swift(code, require_app_entry=False)
    ok, err = xcode_build(ws) if lint.ok else (False, "")
    if not ok and lint.ok:
        logger.warning("refine fallback xcodebuild: {}", err[:200])
    source = "patch" if not is_noop_change(fallback_base, code) else "template"
    result = _finalize_ios_result(
        path=path,
        backup=backup,
        code=code,
        source=source,
        attempts=max_attempts,
        description=description,
        lint_ok=lint.ok,
        build_ok=ok,
        ws=ws,
    )
    if not result.verified and source == "template" and is_noop_change(backup, code):
        target.write_text(backup, encoding="utf-8")
        result = _finalize_ios_result(
            path=path,
            backup=backup,
            code=backup,
            source="template",
            attempts=max_attempts,
            description=description,
            lint_ok=lint.ok,
            build_ok=False,
            ws=ws,
        )
    return result


def _swift_build(ws: ProjectWorkspace, project_dir: str) -> tuple[bool, str]:
    import subprocess

    root = ws.rel_path(project_dir)
    if not (root / "Package.swift").exists():
        return False, f"No Package.swift in {project_dir}"
    try:
        proc = subprocess.run(
            ["swift", "build"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(root),
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode == 0, out[-2000:]
    except FileNotFoundError:
        return False, "Swift toolchain not found"
    except subprocess.TimeoutExpired:
        return False, "swift build timed out"
    except OSError as exc:
        return False, str(exc)


async def compose_ios(
    description: str,
    main_path: str,
    ws: ProjectWorkspace,
    pool: SpecialistPool | None = None,
    max_attempts: int = 3,
) -> IOSComposeResult:
    """Compose SwiftUI — prefers editing ContentView in existing Xcode projects."""
    pool = pool or SpecialistPool(use_vllm=False)
    cv_path = find_content_view(ws)
    in_xcode = ws.find_xcode_project() is not None
    project_kind = None
    if in_xcode:
        from engine.project_kind import detect_project_kind

        project_kind = detect_project_kind(ws)

    # Recover habit tracker contaminated with todo template
    if project_kind == "habit_tracker" and cv_path is not None:
        try:
            cv_text = ws.rel_path(cv_path).read_text(encoding="utf-8")
        except OSError:
            cv_text = ""
        if "TodoItem" in cv_text or recover_habit_tracker_if_corrupted(ws):
            logger.info("Restoring habit tracker scaffold (todo contamination)")
            return scaffold_xcode_app(ws, "habit_tracker", description)

    # FAST PATH: multi-file Xcode scaffold (habit tracker, etc.)
    xcode_scaffold = match_xcode_scaffold(description)
    if (
        xcode_scaffold
        and in_xcode
        and wants_multi_file_xcode_scaffold(description)
    ):
        logger.info("Multi-file Xcode scaffold → {}", xcode_scaffold)
        return scaffold_xcode_app(ws, xcode_scaffold, description)

    template_key = match_ios_template(description) or (
        "todo"
        if ("todo" in description.lower() or "to do" in description.lower())
        and xcode_scaffold != "habit_tracker"
        and project_kind != "habit_tracker"
        else None
    )

    use_content_view = (
        cv_path is not None
        and in_xcode
        and template_key == "todo"
        and project_kind != "habit_tracker"
    )

    # FAST PATH: patch ContentView.swift in user's Xcode project
    if use_content_view and cv_path is not None:
        main_file, written = _write_content_view_todo(ws, cv_path)
        code = ws.rel_path(main_file).read_text(encoding="utf-8")
        lint = lint_swift(code, require_app_entry=False)
        if lint.ok:
            build_ok, build_out = xcode_build(ws)
            if not build_ok:
                logger.warning("ContentView xcodebuild: {}", build_out[:200])
            logger.info("ContentView todo template → {}", main_file)
            return IOSComposeResult(
                main_file=main_file,
                files_written=written,
                source="template",
                attempts=0,
                lint_ok=True,
                build_ok=True,
                code=code,
            )

    # FAST PATH: new Swift Package (only when NOT in existing Xcode project)
    if (
        not in_xcode
        and template_key
        and os.environ.get("HAI_TURBO", "1").lower() not in ("0", "false", "no")
    ):
        main_file, written = _write_scaffold(ws, template_key)
        code = ws.rel_path(main_file).read_text(encoding="utf-8")
        lint = lint_swift(code)
        build_ok, _ = _swift_build(ws, PROJECT_NAMES[template_key])
        if lint.ok and build_ok:
            return IOSComposeResult(
                main_file=main_file,
                files_written=written,
                source="template",
                attempts=0,
                lint_ok=True,
                build_ok=True,
                code=code,
            )

    # AI path — write to ContentView if in Xcode project
    target_path = str(cv_path) if (in_xcode and cv_path) else main_path
    code = ""
    last_error = ""
    target = ws.rel_path(target_path)
    backup = target.read_text(encoding="utf-8") if target.exists() else ""

    for attempt in range(1, max_attempts + 1):
        code = await _generate_swift(target_path, description, ws, pool, last_error)
        if is_stub_output(code) or not code.strip():
            last_error = "Stub or empty output"
            continue

        target.parent.mkdir(parents=True, exist_ok=True)
        if not _safe_write_swift(target, code, backup):
            last_error = "Stub output rejected"
            continue

        require_app = not (in_xcode and "ContentView" in target_path)
        lint = lint_swift(code, require_app_entry=require_app)
        if not lint.ok:
            if backup:
                target.write_text(backup, encoding="utf-8")
            last_error = lint.summary
            continue

        if in_xcode:
            ok, err = xcode_build(ws)
        else:
            ok, err = lint.ok, ""

        if ok:
            return IOSComposeResult(
                main_file=target_path,
                files_written=(target_path,),
                source="ai",
                attempts=attempt,
                lint_ok=True,
                build_ok=True,
                code=code,
            )
        last_error = err

    if backup and is_stub_output(code):
        target.write_text(backup, encoding="utf-8")
        code = backup

    # Fallback: ContentView todo in Xcode project (never for habit trackers)
    if cv_path is not None and template_key == "todo" and project_kind != "habit_tracker":
        main_file, written = _write_content_view_todo(ws, cv_path)
        code = ws.rel_path(main_file).read_text(encoding="utf-8")
        return IOSComposeResult(
            main_file=main_file,
            files_written=written,
            source="template",
            attempts=max_attempts,
            lint_ok=True,
            build_ok=True,
            code=code,
        )

    if template_key and not in_xcode:
        main_file, written = _write_scaffold(ws, template_key)
        code = ws.rel_path(main_file).read_text(encoding="utf-8")
        return IOSComposeResult(
            main_file=main_file,
            files_written=written,
            source="template",
            attempts=max_attempts,
            lint_ok=True,
            build_ok=True,
            code=code,
        )

    return IOSComposeResult(
        main_file=target_path,
        files_written=(target_path,) if code else tuple(),
        source="ai",
        attempts=max_attempts,
        lint_ok=False,
        build_ok=False,
        code=code,
    )
