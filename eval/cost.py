"""Cost-per-task calculator for HAI-1.0."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from loguru import logger


@dataclass(frozen=True)
class CostEstimate:
    """Estimated cost for a single HAI task."""

    task_type: str
    router_cost_usd: float
    specialist_cost_usd: float
    verify_cost_usd: float
    total_cost_usd: float
    tokens_input: int
    tokens_output: int


# Cost assumptions (USD per 1M tokens, self-hosted ≈ $0)
CLOUD_COST_PER_1M_INPUT = 0.10
CLOUD_COST_PER_1M_OUTPUT = 0.30
SELF_HOSTED_COST = 0.0

# Token estimates per component
ROUTER_TOKENS = 256
SPECIALIST_INPUT_TOKENS = 500  # surgical AST context
SPECIALIST_OUTPUT_TOKENS = 500
VERIFY_COMPUTE_SECONDS = 5


def estimate_task_cost(
    task_type: str = "fix",
    self_hosted: bool = True,
    attempts: int = 1,
) -> CostEstimate:
    """Estimate cost for a single HAI task."""
    input_cost_rate = SELF_HOSTED_COST if self_hosted else CLOUD_COST_PER_1M_INPUT
    output_cost_rate = SELF_HOSTED_COST if self_hosted else CLOUD_COST_PER_1M_OUTPUT

    router_cost = (ROUTER_TOKENS / 1_000_000) * input_cost_rate
    specialist_input = SPECIALIST_INPUT_TOKENS * attempts
    specialist_output = SPECIALIST_OUTPUT_TOKENS * attempts
    specialist_cost = (
        (specialist_input / 1_000_000) * input_cost_rate
        + (specialist_output / 1_000_000) * output_cost_rate
    )
    verify_cost = 0.0 if self_hosted else (VERIFY_COMPUTE_SECONDS / 3600) * 0.05

    total = router_cost + specialist_cost + verify_cost

    return CostEstimate(
        task_type=task_type,
        router_cost_usd=router_cost,
        specialist_cost_usd=specialist_cost,
        verify_cost_usd=verify_cost,
        total_cost_usd=total,
        tokens_input=ROUTER_TOKENS + specialist_input,
        tokens_output=specialist_output,
    )


def compare_vs_baseline(self_hosted: bool = True) -> dict[str, object]:
    """Compare HAI-1.0 cost vs 70B generalist baseline."""
    hai = estimate_task_cost(self_hosted=self_hosted)
    baseline_input = 80_000  # full repo context
    baseline_output = 2_000
    rate_in = SELF_HOSTED_COST if self_hosted else CLOUD_COST_PER_1M_INPUT
    rate_out = SELF_HOSTED_COST if self_hosted else CLOUD_COST_PER_1M_OUTPUT
    baseline_cost = (
        (baseline_input / 1_000_000) * rate_in
        + (baseline_output / 1_000_000) * rate_out
    )

    return {
        "hai_cost_usd": hai.total_cost_usd,
        "baseline_70b_cost_usd": baseline_cost,
        "savings_ratio": baseline_cost / hai.total_cost_usd if hai.total_cost_usd > 0 else float("inf"),
        "hai_tokens": hai.tokens_input + hai.tokens_output,
        "baseline_tokens": baseline_input + baseline_output,
        "self_hosted": self_hosted,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="HAI-1.0 cost calculator")
    parser.add_argument("--cloud", action="store_true", help="Use cloud pricing")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    comparison = compare_vs_baseline(self_hosted=not args.cloud)
    logger.info("HAI cost: ${:.6f}/task", comparison["hai_cost_usd"])
    logger.info("70B baseline: ${:.4f}/task", comparison["baseline_70b_cost_usd"])
    logger.info("Token reduction: {}x", comparison["baseline_tokens"] // max(comparison["hai_tokens"], 1))

    if args.output:
        args.output.write_text(json.dumps(comparison, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
