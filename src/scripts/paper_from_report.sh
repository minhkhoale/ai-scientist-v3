#!/bin/bash
# End-to-end host-native paper generator from an external agsci report directory (e.g., SLURM experiments).
# Automates staging, auto-detecting Codex model from ~/.codex/config.toml, drafting via paper.sh,
# stripping missing draftwatermark if absent on host TeX, running structure+layout gates, and Sputnik review.
#
# Usage: bash src/scripts/paper_from_report.sh --report-dir <dir> --task-dir <dir> --out-dir <dir> [--venue icml] [--model auto] [--bib-file <path>]
set -euo pipefail

REPORT_DIR=""
TASK_DIR=""
OUT_DIR=""
VENUE="icml"
MODEL="auto"
BIB_FILE=""
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="$REPO_ROOT/.venv/bin/python"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --report-dir) REPORT_DIR="$2"; shift 2 ;;
    --task-dir)   TASK_DIR="$2"; shift 2 ;;
    --out-dir)    OUT_DIR="$2"; shift 2 ;;
    --venue)      VENUE="$2"; shift 2 ;;
    --model)      MODEL="$2"; shift 2 ;;
    --bib-file)   BIB_FILE="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [ -z "$REPORT_DIR" ] || [ -z "$TASK_DIR" ] || [ -z "$OUT_DIR" ]; then
  echo "Usage: bash src/scripts/paper_from_report.sh --report-dir <dir> --task-dir <dir> --out-dir <dir> [--venue icml] [--model auto] [--bib-file <path>]" >&2
  exit 2
fi

# Auto-detect Codex model from ~/.codex/config.toml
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

# Stage minimal grounding directory compatible with paper.sh
STAGE_DIR="${OUT_DIR%/}_inputs"
mkdir -p "$STAGE_DIR/ideas/01_report_summary/1_attempt/program_1"
for f in REPORT.md experiments.json evidence.json amendments.json prereg.json; do
  [ -f "$REPORT_DIR/$f" ] && ln -sfn "$REPORT_DIR/$f" "$STAGE_DIR/$f"
done
[ -n "$BIB_FILE" ] && [ -f "$BIB_FILE" ] && ln -sfn "$BIB_FILE" "$STAGE_DIR/references.bib"

"$PY" - "$REPORT_DIR" "$STAGE_DIR/ideas/01_report_summary/1_attempt/program_1" <<'PY'
import json, pathlib, sys
rdir, pdir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
score = 1.0
exps = rdir / "experiments.json"
if exps.is_file():
    data = json.loads(exps.read_text())
    done = sum(1 for e in data if e.get("status") == "DONE")
    score = round(done / max(1, len(data)), 4)
(pdir / "metrics.json").write_text(json.dumps({"combined_score": score, "source": str(rdir)}, indent=2) + "\n")
(pdir / "correct.json").write_text(json.dumps({"correct": True, "error": None}, indent=2) + "\n")
PY

INSTRUCT_FILE="$STAGE_DIR/from_report_instruct.md"
cat <<EOF > "$INSTRUCT_FILE"
Draft a complete, publication-ready ${VENUE^^} paper grounded strictly in $STAGE_DIR/REPORT.md, $STAGE_DIR/experiments.json, $STAGE_DIR/evidence.json, and $STAGE_DIR/amendments.json.
Follow $REPO_ROOT/src/templates/paper_venues/${VENUE}.md strictly (7-beat Abstract, explicit Introduction contribution bullets, plain-English problem statement, ruled Algorithm box, dedicated Related Work, Appendix A/B/C split, zero internal jargon in main text, zero Overfull hbox > 10pt).
EOF

echo "[paper_from_report] venue=$VENUE model=$MODEL out=$OUT_DIR"
bash "$REPO_ROOT/src/scripts/paper.sh" \
  --agent codex --agent-model "$MODEL" --reasoning-effort medium \
  --paper-format "$VENUE" \
  --skills write-paper,validate-paper,memory-log \
  --instruct "$INSTRUCT_FILE" \
  --paper-min-refs 20 --paper-max-refs 45 \
  --paper-max-repair-rounds 4 \
  --paper-review-rounds 1 \
  --no-final-evaluation \
  --final-outcome-policy allow_not_qualified \
  --task-dir "$TASK_DIR" \
  --results-dir "$STAGE_DIR" \
  --output-dir "$OUT_DIR" || true

# Strip draftwatermark if not installed in host TeX
if [ -f "$OUT_DIR/paper.tex" ] && ! kpsewhich draftwatermark.sty >/dev/null 2>&1; then
  "$PY" - "$OUT_DIR/paper.tex" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
p.write_text(re.sub(r"% --- watermark \(auto-inserted\) ---.*?% --- end watermark ---\n?", "", p.read_text(), flags=re.S))
PY
  (cd "$OUT_DIR" && pdflatex -interaction=nonstopmode paper.tex >/dev/null && bibtex paper >/dev/null && pdflatex -interaction=nonstopmode paper.tex >/dev/null && pdflatex -interaction=nonstopmode paper.tex >/dev/null)
fi

bash "$REPO_ROOT/src/scripts/sputnik_loop.sh" "$OUT_DIR" "$VENUE" "$MODEL"
