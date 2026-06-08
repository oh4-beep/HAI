"""Test executor + retry loop for HAI-1.0 verified output."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

from loguru import logger

from data.executor import DEFAULT_TIMEOUT_SECONDS, TestFramework, detect_test_framework, run_tests
from engine.patch import merge_code, patch_or_code_fallback

MAX_ATTEMPTS = 3


@dataclass
class VerifyResult:
    """Result of the verify loop."""

    passed: bool
    attempts: int
    final_code: str
    error_log: str
    patches: list[str] = field(default_factory=list)
    needs_human_review: bool = False


def apply_patch_to_source(original: str, patch_or_code: str) -> str:
    """Apply model output — surgical merge when possible, full file when needed."""
    if patch_or_code.strip().startswith("---") or patch_or_code.strip().startswith("+++"):
        return _apply_unified_diff(original, patch_or_code)
    result = merge_code(original, patch_or_code)
    return result.code


def _apply_unified_diff(original: str, diff_text: str) -> str:
    """Apply a unified diff to original source."""
    try:
        original_lines = original.splitlines(keepends=True)
        patched_lines = list(original_lines)

        hunks = re.split(r"^@@.*@@\s*$", diff_text, flags=re.MULTILINE)
        if len(hunks) <= 1:
            return patch_or_code_fallback(original, diff_text)

        # Simple line-based patch application
        diff_lines = diff_text.splitlines()
        result_lines = original.splitlines()
        output: list[str] = []
        orig_idx = 0

        for line in diff_lines:
            if line.startswith("@@"):
                continue
            if line.startswith("---") or line.startswith("+++"):
                continue
            if line.startswith(" "):
                if orig_idx < len(result_lines):
                    output.append(result_lines[orig_idx])
                    orig_idx += 1
            elif line.startswith("-"):
                orig_idx += 1
            elif line.startswith("+"):
                output.append(line[1:])

        while orig_idx < len(result_lines):
            output.append(result_lines[orig_idx])
            orig_idx += 1

        return "\n".join(output) + ("\n" if original.endswith("\n") else "")
    except (ValueError, IndexError) as exc:
        logger.warning("Diff apply failed: {}", exc)
        return patch_or_code_fallback(original, diff_text)


def persist_verified_file(repo_path: Path, file_rel: str, full_content: str) -> None:
    """Write verified code back to the real repo."""
    target = repo_path / file_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        full_content if full_content.endswith("\n") else full_content + "\n",
        encoding="utf-8",
    )
    logger.info("Persisted verified code → {}", target)


def write_temp_repo(repo_path: Path, file_rel: str, new_content: str) -> Path:
    """Copy repo to temp dir and apply modified file content."""
    temp_dir = Path(tempfile.mkdtemp(prefix="hai_verify_"))
    shutil.copytree(
        repo_path,
        temp_dir,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".git", ".hai_cache", "node_modules", "__pycache__"),
    )
    target = temp_dir / file_rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_content, encoding="utf-8")
    return temp_dir


def apply_code_to_file(repo_path: Path, file_rel: str, code: str) -> str:
    """Apply generated code to a file in the repo, return full file content."""
    file_path = repo_path / file_rel
    if file_path.exists():
        original = file_path.read_text(encoding="utf-8", errors="replace")
        return apply_patch_to_source(original, code)
    return code


async def verify_output(
    generated_code: str,
    repo_path: str | Path,
    file_path: str,
    original_code: str,
    retry_fn: Callable[[str, str, str], Awaitable[str]] | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> VerifyResult:
    """Run verify loop: apply patch, test, retry on failure.

    Never raises — always returns structured VerifyResult.
    """
    repo = Path(repo_path).resolve()
    framework = detect_test_framework(repo)
    patches: list[str] = []
    error_logs: list[str] = []
    current_code = generated_code
    final_file_content = apply_code_to_file(repo, file_path, current_code)

    for attempt in range(1, max_attempts + 1):
        patches.append(current_code)
        temp_repo = write_temp_repo(repo, file_path, final_file_content)

        try:
            result = run_tests(temp_repo, timeout=timeout, framework=framework)
            error_log = result.stderr or result.stdout or ""

            if result.passed:
                logger.info("Verify passed on attempt {}", attempt)
                persist_verified_file(repo, file_path, final_file_content)
                return VerifyResult(
                    passed=True,
                    attempts=attempt,
                    final_code=final_file_content,
                    error_log="",
                    patches=patches,
                )

            error_logs.append(error_log)
            logger.warning("Verify failed attempt {}: exit={}", attempt, result.exit_code)

            if attempt < max_attempts and retry_fn is not None:
                prev_errors = "\n---\n".join(error_logs)
                current_code = await retry_fn(original_code, current_code, prev_errors)
                final_file_content = apply_code_to_file(repo, file_path, current_code)
        except OSError as exc:
            logger.error("Verify loop OS error: {}", exc)
            error_logs.append(str(exc))
        finally:
            shutil.rmtree(temp_repo, ignore_errors=True)

    return VerifyResult(
        passed=False,
        attempts=max_attempts,
        final_code=patches[-1] if patches else generated_code,
        error_log=error_logs[-1] if error_logs else "All attempts failed",
        patches=patches,
        needs_human_review=True,
    )


class VerifyLoop:
    """Stateful verify loop wrapper."""

    def __init__(
        self,
        repo_path: str | Path,
        retry_fn: Callable[[str, str, str], Awaitable[str]] | None = None,
    ) -> None:
        self.repo_path = Path(repo_path)
        self.retry_fn = retry_fn

    async def run(
        self,
        generated_code: str,
        file_path: str,
        original_code: str = "",
    ) -> VerifyResult:
        """Execute verify loop."""
        return await verify_output(
            generated_code=generated_code,
            repo_path=self.repo_path,
            file_path=file_path,
            original_code=original_code,
            retry_fn=self.retry_fn,
        )
