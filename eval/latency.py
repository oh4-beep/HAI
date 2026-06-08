"""Latency benchmark for HAI-1.0 pipeline components."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import tempfile
import time
from pathlib import Path

from loguru import logger

from engine.ast_context import ASTContextEngine
from engine.orchestrator import HAIOrchestrator
from engine.router import HAIRouter


def benchmark_router(requests: list[str], iterations: int = 100) -> dict[str, float]:
    """Benchmark router classification latency."""
    router = HAIRouter()
    latencies: list[float] = []

    for _ in range(iterations):
        for req in requests:
            start = time.perf_counter()
            router.classify(req)
            latencies.append((time.perf_counter() - start) * 1000)

    return {
        "p50_ms": statistics.median(latencies),
        "p95_ms": sorted(latencies)[int(len(latencies) * 0.95)],
        "p99_ms": sorted(latencies)[int(len(latencies) * 0.99)],
        "mean_ms": statistics.mean(latencies),
        "target_ms": 30,
    }


def benchmark_ast_extraction(repo_path: Path, symbol: str, iterations: int = 50) -> dict[str, float]:
    """Benchmark AST context extraction latency."""
    engine = ASTContextEngine(repo_path)
    latencies: list[float] = []

    for _ in range(iterations):
        start = time.perf_counter()
        engine.extract(symbol)
        latencies.append((time.perf_counter() - start) * 1000)

    return {
        "p50_ms": statistics.median(latencies),
        "p95_ms": sorted(latencies)[int(len(latencies) * 0.95)],
        "mean_ms": statistics.mean(latencies),
        "target_ms": 100,
    }


async def benchmark_e2e(repo_path: Path, request: str, iterations: int = 5) -> dict[str, float]:
    """Benchmark end-to-end pipeline latency."""
    orchestrator = HAIOrchestrator(repo_path, use_vllm=False)
    latencies: list[float] = []

    for _ in range(iterations):
        start = time.perf_counter()
        await orchestrator.run(request)
        latencies.append((time.perf_counter() - start) * 1000)

    return {
        "p50_ms": statistics.median(latencies),
        "p95_ms": sorted(latencies)[int(len(latencies) * 0.95)] if len(latencies) > 1 else latencies[0],
        "mean_ms": statistics.mean(latencies),
        "target_ms": 40_000,
    }


def run_benchmark(output_path: Path | None = None) -> dict[str, object]:
    """Run full latency benchmark suite."""
    sample_requests = [
        "fix the bug in calculate_tax()",
        "add rate limiting to the API",
        "refactor the auth module",
        "review this code for security issues",
        "add docstrings to utils.py",
        "explain how caching works",
    ]

    with tempfile.TemporaryDirectory(prefix="hai_bench_") as tmp:
        repo = Path(tmp)
        code = (
            "def calculate_tax(amount):\n"
            "    if amount is None:\n"
            "        return 0\n"
            "    return amount * 0.1\n\n"
            "def format_currency(val):\n"
            "    return f'${val:.2f}'\n"
        )
        (repo / "main.py").write_text(code, encoding="utf-8")
        (repo / "test_main.py").write_text(
            "from main import calculate_tax\n"
            "def test_tax():\n"
            "    assert calculate_tax(100) == 10\n",
            encoding="utf-8",
        )

        results: dict[str, object] = {
            "router": benchmark_router(sample_requests),
            "ast_extraction": benchmark_ast_extraction(repo, "calculate_tax"),
            "e2e": asyncio.run(benchmark_e2e(repo, "fix calculate_tax()", iterations=3)),
        }

    logger.info("Latency benchmark complete")
    for component, metrics in results.items():
        if isinstance(metrics, dict):
            p50 = metrics.get("p50_ms", "N/A")
            target = metrics.get("target_ms", "N/A")
            logger.info("  {}: p50={}ms (target={}ms)", component, p50, target)

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="HAI-1.0 latency benchmark")
    parser.add_argument("--output", type=Path, default=Path("eval/latency_results.json"))
    args = parser.parse_args()
    run_benchmark(args.output)


if __name__ == "__main__":
    main()
