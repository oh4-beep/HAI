"""SWE-bench Verified evaluation runner for HAI-1.0."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from loguru import logger


def run_swebench(
    limit: int | None = None,
    output_path: Path | None = None,
) -> dict[str, object]:
    """Run SWE-bench Verified evaluation.

    TODO: Full SWE-bench integration requires dockerized repo environments.
    This scaffold provides the evaluation harness structure.
    """
    logger.info("SWE-bench Verified evaluation — scaffold mode")

    try:
        from datasets import load_dataset

        ds = load_dataset("princeton-nlp/SWE-bench_Verified", split="test")
        instances = list(ds)
    except Exception as exc:
        logger.warning("Could not load SWE-bench: {} — using placeholder", exc)
        instances = [{"instance_id": "placeholder-0"}]

    if limit:
        instances = instances[:limit]

    results: list[dict[str, object]] = []
    for inst in instances:
        instance_id = inst.get("instance_id", "unknown")
        results.append({
            "instance_id": instance_id,
            "resolved": False,
            "status": "TBD",
        })

    summary = {
        "total": len(instances),
        "resolved": 0,
        "resolve_rate": 0.0,
        "status": "TBD — requires dockerized SWE-bench harness",
        "results": results,
    }

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="HAI-1.0 SWE-bench runner")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("eval/swebench_results.json"))
    args = parser.parse_args()
    run_swebench(limit=args.limit, output_path=args.output)


if __name__ == "__main__":
    main()
