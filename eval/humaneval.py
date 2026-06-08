"""HumanEval evaluation harness for HAI-1.0."""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

from loguru import logger

from engine.orchestrator import HAIOrchestrator


def load_humaneval(path: Path | None = None) -> list[dict[str, str]]:
    """Load HumanEval problems from local file or HuggingFace."""
    if path and path.exists():
        problems: list[dict[str, str]] = []
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    problems.append(json.loads(line))
        return problems

    try:
        from datasets import load_dataset

        ds = load_dataset("openai/openai_humaneval", split="test")
        return [dict(row) for row in ds]  # type: ignore[arg-type]
    except Exception as exc:
        logger.warning("Could not load HumanEval: {}", exc)
        return _sample_problems()


def _sample_problems() -> list[dict[str, str]]:
    """Minimal sample problems for scaffold testing."""
    return [
        {
            "task_id": "sample/0",
            "prompt": "def add(a, b):\n    \"\"\"Add two numbers.\"\"\"\n",
            "canonical_solution": "    return a + b\n",
            "test": "def check(candidate):\n    assert candidate(1, 2) == 3\n",
        }
    ]


def run_humaneval(
    limit: int | None = None,
    use_vllm: bool = False,
    output_path: Path | None = None,
) -> dict[str, object]:
    """Run HumanEval evaluation."""
    problems = load_humaneval()
    if limit:
        problems = problems[:limit]

    results: list[dict[str, object]] = []
    passed = 0

    for problem in problems:
        task_id = problem.get("task_id", "unknown")
        prompt = problem.get("prompt", "")

        with tempfile.TemporaryDirectory(prefix="hai_he_") as tmp:
            repo = Path(tmp)
            (repo / "solution.py").write_text(prompt, encoding="utf-8")
            test_code = problem.get("test", "")
            (repo / "test_solution.py").write_text(
                f"from solution import *\n\n{test_code}\n",
                encoding="utf-8",
            )

            orchestrator = HAIOrchestrator(repo, use_vllm=use_vllm)
            start = time.perf_counter()

            try:
                import asyncio

                result = asyncio.run(
                    orchestrator.run(f"complete the function in solution.py")
                )
                elapsed = time.perf_counter() - start
                ok = result.verified
                if ok:
                    passed += 1
                results.append({
                    "task_id": task_id,
                    "passed": ok,
                    "latency_s": elapsed,
                    "attempts": result.attempts,
                })
            except Exception as exc:
                logger.error("Failed {}: {}", task_id, exc)
                results.append({"task_id": task_id, "passed": False, "error": str(exc)})

    total = len(problems)
    pass_rate = passed / total if total else 0.0
    summary = {
        "total": total,
        "passed": passed,
        "pass_rate": pass_rate,
        "results": results,
    }

    logger.info("HumanEval: {}/{} passed ({:.1%})", passed, total, pass_rate)

    if output_path:
        output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="HAI-1.0 HumanEval runner")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--vllm", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("eval/humaneval_results.json"))
    args = parser.parse_args()
    run_humaneval(limit=args.limit, use_vllm=args.vllm, output_path=args.output)


if __name__ == "__main__":
    main()
