#!/usr/bin/env bash
# Bootstrap rock-paper-scissors example project
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RPS="$ROOT/examples/rps"

echo "==> Setting up HAI environment"
cd "$ROOT"
uv sync --extra mac --extra dev --quiet

export HAI_INFERENCE=mps
export HAI_FIXER_CHECKPOINT="$ROOT/checkpoints/hai-fixer-sft"
export HAI_ROUTER_CHECKPOINT="$ROOT/checkpoints/hai-router"

mkdir -p "$RPS"
cd "$RPS"

echo "==> Opening project folder"
uv run hai open .

echo "==> Creating rock paper scissors game"
uv run hai create rps.py "rock paper scissors game against the computer in python with an interactive play loop, score tracking, and input validation"

echo "==> Project status"
uv run hai status

echo ""
echo "============================================"
echo "  Ready! Play the game:"
echo "  cd $RPS"
echo "  uv run hai run rps.py"
echo "============================================"
