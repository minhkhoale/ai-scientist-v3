#!/bin/bash
# End-to-end host-native Sputnik Review + Layout/Structure Gate runner with auto-detected Codex model.
# Usage: bash src/scripts/sputnik_loop.sh <paper_dir> [venue=icml] [model=auto]
set -euo pipefail

PAPER_DIR="${1:?Usage: sputnik_loop.sh <paper_dir> [venue=icml] [model=auto]}"
VENUE="${2:-icml}"
MODEL="${3:-auto}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$REPO_ROOT/.venv/bin/python"

# Auto-detect user's configured Codex model from ~/.codex/config.toml when MODEL=auto
if [ "$MODEL" = "auto" ]; then
  MODEL="$("$PY" - <<'PY'
import pathlib, re
cfg = pathlib.Path.home() / ".codex" / "config.toml"
if cfg.is_file():
    m = re.search(r'^\s*model\s*=\s*"([^"]+)"', cfg.read_text(), re.M)
    if m:
        print(m.group(1)); raise SystemExit(0)
print("gpt-5.4")
PY
)"
fi

TEX_FILE="$PAPER_DIR/paper.tex"
[ -f "$TEX_FILE" ] || TEX_FILE="$PAPER_DIR/main.tex"
PDF_FILE="${TEX_FILE%.tex}.pdf"

echo "[sputnik_loop] paper_dir=$PAPER_DIR venue=$VENUE model=$MODEL"
echo "[sputnik_loop] 1/3 Structure & readability lint..."
"$PY" "$REPO_ROOT/src/agents/skills/validate-paper/scripts/validate_structure.py" --tex "$TEX_FILE" --venue "$VENUE" --warn-only

echo "[sputnik_loop] 2/3 Layout, overflow & visual margin gate..."
"$PY" "$REPO_ROOT/src/agents/skills/validate-paper/scripts/validate_layout.py" --pdf "$PDF_FILE" --warn-only

echo "[sputnik_loop] 3/3 Sputnik 4-lens calibrated peer review..."
bash "$REPO_ROOT/src/scripts/sputnik_review.sh" "$PAPER_DIR" "$VENUE" "$MODEL"
