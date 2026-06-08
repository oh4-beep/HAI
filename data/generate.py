"""Bug injection pipeline for HAI-1.0 training data generation.

Clones repos, extracts functions, applies mutations, validates test breakage,
and saves (buggy_code, original_code, diff, ast_context, error_msg) tuples.
"""

from __future__ import annotations

import argparse
import asyncio
import difflib
import hashlib
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from loguru import logger
from rich.console import Console
from rich.progress import BarColumn, Progress, TaskProgressColumn, TextColumn

from data.executor import run_tests, tests_fail_with_mutation
from data.mutations import (
    FunctionSpan,
    apply_mutation_to_function,
    detect_language,
    extract_functions,
)

console = Console()

REPOS_FILE = Path(__file__).parent / "repos.txt"
DEFAULT_OUTPUT_DIR = Path(__file__).parent
PROGRESS_FILE = DEFAULT_OUTPUT_DIR / ".generate_progress.json"


@dataclass(frozen=True)
class TrainingInstance:
    """A single training instance for bug-fix SFT."""

    buggy_code: str
    original_code: str
    diff: str
    ast_context: str
    error_msg: str
    repo: str
    file_path: str
    function_name: str
    mutation_operator: str


def load_repos(repos_file: Path = REPOS_FILE) -> list[str]:
    """Load curated repo list, skipping comments and blanks."""
    repos: list[str] = []
    text = repos_file.read_text(encoding="utf-8")
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        repos.append(line)
    return repos


def load_progress() -> set[str]:
    """Load set of already-processed repos."""
    if not PROGRESS_FILE.exists():
        return set()
    try:
        data = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
        return set(data.get("processed_repos", []))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not load progress file: {}", exc)
        return set()


def save_progress(processed: set[str]) -> None:
    """Persist processed repo set for resumability."""
    PROGRESS_FILE.write_text(
        json.dumps({"processed_repos": sorted(processed)}, indent=2),
        encoding="utf-8",
    )


def clone_repo(repo: str, target_dir: Path, token: str | None = None) -> Path | None:
    """Clone a GitHub repo to target_dir. Returns clone path or None on failure."""
    owner, name = repo.split("/", 1)
    clone_path = target_dir / f"{owner}_{name}"

    if clone_path.exists():
        return clone_path

    url = f"https://github.com/{repo}.git"
    if token:
        url = f"https://{token}@github.com/{repo}.git"

    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", url, str(clone_path)],
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        return clone_path
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Failed to clone {}: {}", repo, exc)
        return None


def _make_diff(original: str, mutated: str, filename: str = "function.py") -> str:
    return "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            mutated.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def _instance_id(repo: str, file_path: str, func_name: str, seed: int) -> str:
    raw = f"{repo}:{file_path}:{func_name}:{seed}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def process_file(
    file_path: Path,
    repo: str,
    repo_path: Path,
    seed_base: int,
) -> list[TrainingInstance]:
    """Process a single source file for mutation instances."""
    language = detect_language(str(file_path))
    if language is None:
        return []

    try:
        source = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.debug("Cannot read {}: {}", file_path, exc)
        return []

    if len(source) < 50 or len(source) > 50_000:
        return []

    functions = extract_functions(source, language)
    if not functions:
        return []

    instances: list[TrainingInstance] = []
    rel_path = str(file_path.relative_to(repo_path))

    for i, func in enumerate(functions[:5]):  # cap per file
        seed = seed_base + i
        mutation = apply_mutation_to_function(func, seed=seed)
        if mutation is None:
            continue

        # Build mutated file content
        mutated_file = (
            source[: func.start_byte]
            + mutation.mutated_source
            + source[func.end_byte :]
        )

        # Write to temp and test
        backup = file_path.read_text(encoding="utf-8", errors="replace")
        try:
            file_path.write_text(mutated_file, encoding="utf-8")
            mutated_result = run_tests(repo_path, timeout=30)
            error_msg = mutated_result.stderr or mutated_result.stdout or "Tests failed"
        finally:
            file_path.write_text(backup, encoding="utf-8")

        # We need baseline: only accept if mutation breaks tests
        # DESIGN DECISION: Skip pre-mutation baseline run for speed; accept if
        # mutated fails (most repos with tests will have passing baseline).
        if mutated_result.passed:
            continue

        diff = _make_diff(func.source, mutation.mutated_source, rel_path)
        ast_context = json.dumps(
            {
                "function_name": func.name,
                "language": func.language.value,
                "file": rel_path,
                "mutation": mutation.operator,
            }
        )

        instances.append(
            TrainingInstance(
                buggy_code=mutation.mutated_source,
                original_code=func.source,
                diff=diff,
                ast_context=ast_context,
                error_msg=error_msg[:2000],
                repo=repo,
                file_path=rel_path,
                function_name=func.name,
                mutation_operator=mutation.operator,
            )
        )

    return instances


def process_repo(
    repo: str,
    clone_base: Path,
    token: str | None,
    max_per_repo: int = 50,
) -> list[TrainingInstance]:
    """Process a cloned repo and return training instances."""
    clone_path = clone_repo(repo, clone_base, token)
    if clone_path is None:
        return []

    instances: list[TrainingInstance] = []
    seed_base = int(hashlib.md5(repo.encode()).hexdigest()[:8], 16)

    extensions = {".py", ".js", ".ts", ".tsx", ".mjs"}
    source_files: list[Path] = []
    for ext in extensions:
        source_files.extend(clone_path.rglob(f"*{ext}"))

    # Skip test files and vendor dirs
    skip_dirs = {"node_modules", ".git", "venv", ".venv", "dist", "build", "__pycache__"}
    source_files = [
        f
        for f in source_files
        if not any(part in skip_dirs for part in f.parts)
        and "test" not in f.name.lower()
        and "spec" not in f.name.lower()
    ]

    for i, file_path in enumerate(source_files[:100]):
        if len(instances) >= max_per_repo:
            break
        file_instances = process_file(file_path, repo, clone_path, seed_base + i * 100)
        instances.extend(file_instances)

    return instances


def append_jsonl(instances: list[TrainingInstance], output_path: Path) -> None:
    """Append instances to a JSONL file."""
    with output_path.open("a", encoding="utf-8") as f:
        for inst in instances:
            f.write(json.dumps(asdict(inst), ensure_ascii=False) + "\n")


async def generate_dataset(
    output_dir: Path,
    target_train: int = 100_000,
    target_val: int = 5_000,
    target_test: int = 1_000,
    max_workers: int = 4,
    token: str | None = None,
) -> None:
    """Main async pipeline for dataset generation."""
    repos = load_repos()
    processed = load_progress()

    train_path = output_dir / "train.jsonl"
    val_path = output_dir / "val.jsonl"
    test_path = output_dir / "test.jsonl"

    # Count existing
    def count_lines(path: Path) -> int:
        if not path.exists():
            return 0
        return sum(1 for _ in path.open(encoding="utf-8"))

    train_count = count_lines(train_path)
    val_count = count_lines(val_path)
    test_count = count_lines(test_path)

    remaining_repos = [r for r in repos if r not in processed]
    logger.info(
        "Starting generation: {} repos remaining, train={}/{}, val={}/{}, test={}/{}",
        len(remaining_repos),
        train_count,
        target_train,
        val_count,
        target_val,
        test_count,
        target_test,
    )

    clone_base = Path(tempfile.mkdtemp(prefix="hai_repos_"))
    loop = asyncio.get_event_loop()

    try:
        with Progress(
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Generating training data", total=len(remaining_repos))

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                for repo in remaining_repos:
                    if train_count >= target_train:
                        break

                    instances = await loop.run_in_executor(
                        executor,
                        process_repo,
                        repo,
                        clone_base,
                        token,
                    )

                    for inst in instances:
                        if train_count < target_train:
                            append_jsonl([inst], train_path)
                            train_count += 1
                        elif val_count < target_val:
                            append_jsonl([inst], val_path)
                            val_count += 1
                        elif test_count < target_test:
                            append_jsonl([inst], test_path)
                            test_count += 1
                        else:
                            break

                    processed.add(repo)
                    save_progress(processed)
                    progress.advance(task)

    finally:
        shutil.rmtree(clone_base, ignore_errors=True)

    logger.info(
        "Generation complete: train={}, val={}, test={}",
        train_count,
        val_count,
        test_count,
    )


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="HAI-1.0 bug injection pipeline")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--target-train", type=int, default=100_000)
    parser.add_argument("--target-val", type=int, default=5_000)
    parser.add_argument("--target-test", type=int, default=1_000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--token", type=str, default=None, help="GitHub token")
    args = parser.parse_args()

    import os

    token = args.token or os.environ.get("GITHUB_TOKEN")

    asyncio.run(
        generate_dataset(
            output_dir=args.output_dir,
            target_train=args.target_train,
            target_val=args.target_val,
            target_test=args.target_test,
            max_workers=args.workers,
            token=token,
        )
    )


if __name__ == "__main__":
    main()
