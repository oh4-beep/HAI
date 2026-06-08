#!/usr/bin/env bash
# Quick demo: conversational HAI in examples/demo
set -euo pipefail
HAI="/Users/Hillel/Coding/AI Stuff/HAI"
DEMO="$HAI/examples/demo"
export HAI_PROJECT="$DEMO"
mkdir -p "$DEMO"
cd "$DEMO"

echo "=== HAI conversational demo ==="
echo "Project: $DEMO"
echo ""

uv run --directory "$HAI" hai "rock paper scissors game against the computer in python"
echo ""
uv run --directory "$HAI" hai "tic tac toe game player versus computer in python"
echo ""
echo "=== Play ==="
echo "  cd $DEMO"
echo '  uv run --directory "'"$HAI"'" hai run rps.py'
echo '  uv run --directory "'"$HAI"'" hai          # interactive chat mode'
