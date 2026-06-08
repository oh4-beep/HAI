#!/usr/bin/env bash
# Full HAI-1.0 Mac pipeline — MPS Qwen coder + optional MLX fast path
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Installing Mac dependencies"
uv sync --extra mac --extra dev

echo "==> Running tests"
HAI_INFERENCE=stub uv run pytest tests/ -q

echo "==> Generating mutation-based training data"
uv run python scripts/bootstrap_training_data.py

echo "==> Training HAI-Router"
uv run python data/generate_routing.py --no-api --per-class 100
uv run python train/router_train.py

echo "==> Training HAI-Fixer LoRA on Qwen2.5-Coder-1.5B (MPS)"
uv run python train/sft_mac.py --max-steps 150

echo "==> Optional: MLX fast-path LoRA (Phi-3.5-mini)"
uv run python train/mlx_lora.py --iters 150 --batch-size 2 || echo "MLX training skipped"

echo "==> Live inference demo"
export HAI_ROUTER_CHECKPOINT=checkpoints/hai-router
export HAI_FIXER_CHECKPOINT=checkpoints/hai-fixer-sft
export HAI_INFERENCE=mps
uv run python engine/orchestrator.py

echo ""
echo "Done. Add to ~/.zshrc:"
echo '  export HAI_FIXER_CHECKPOINT="'"$(pwd)"'/checkpoints/hai-fixer-sft"'
echo '  export HAI_ROUTER_CHECKPOINT="'"$(pwd)"'/checkpoints/hai-router"'
echo '  export HAI_INFERENCE=mps   # or mlx for faster, phi-based inference'
