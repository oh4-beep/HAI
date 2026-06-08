#!/usr/bin/env bash
# Install `hai` globally so it works from any folder (no --directory needed).
set -euo pipefail

HAI_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$HAI_ROOT"

echo "→ Syncing HAI dependencies (mac extras)…"
uv sync --extra mac

echo "→ Installing hai CLI globally (uv tool)…"
uv tool install --editable "$HAI_ROOT"

echo ""
echo "✓ Done. Add to ~/.zshrc if needed:"
echo '  export PATH="$HOME/.local/bin:$PATH"'
echo ""
echo "Usage from ANY folder:"
echo '  cd "/path/to/your/project"'
echo '  hai "ios todo app in swiftui"'
echo ""
echo "Or use the wrapper without global install:"
echo "  /path/to/HAI/scripts/hai"
