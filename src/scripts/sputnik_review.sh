#!/bin/bash
# Standalone Sputnik-strategy multi-lens peer review for any AI-Scientist-v3 / ICML paper workspace.
# Usage: bash src/scripts/sputnik_review.sh <paper_dir> [venue=icml] [model=gpt-6-luna]
set -euo pipefail

PAPER_DIR="${1:?Usage: sputnik_review.sh <paper_dir> [venue=icml] [model=gpt-6-luna]}"
VENUE="${2:-icml}"
MODEL="${3:-gpt-6-luna}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CALIB="$REPO_ROOT/src/agents/skills/review-paper/references/real_review_calibration.md"
SKILL="$REPO_ROOT/src/agents/skills/review-paper/SKILL.md"
OUT_JSON="$PAPER_DIR/sputnik_review.json"
OUT_MD="$PAPER_DIR/sputnik_review.md"

PROMPT_FILE="$(mktemp)"
trap 'rm -f "$PROMPT_FILE"' EXIT

cat <<EOF > "$PROMPT_FILE"
You are executing the Sputnik-adopted multi-lens peer-review protocol for target venue: ${VENUE^^}.
Read and follow:
1. Review skill & JSON contract: $SKILL
2. Real-review calibration bar: $CALIB
3. Manuscript files in $PAPER_DIR (paper.tex / main.tex, references.bib, references_provenance.json if present, VENUE.md if present).

Perform all 5 Sputnik review checks strictly:
- Rule Zero: Spot-check 5-10 central citations against references.bib / references_provenance.json.
- 4-Lens Panel: Empirical Benchmark Skeptic, Theory & Mechanism Purist, Systems & Reproducibility Realist (including Layout & Visualization Audit: check paper.log / layout_report.json for Overfull hbox > 10pt, table/margin overflow, figure legibility, overlapping labels, and float/page balance using rendered_pages/page-*.png), Field Impact Calibrator (${VENUE^^} main-track bar).
- Measured-vs-Claimed Substantiation Audit: verify every headline number in Abstract/Intro matches tables and artifacts.
- Ambition-Preserving Revision Path: for every major comment, include BOTH the minimum grounding fix AND the stronger "lift-up" path achievable from existing artifacts.
- Review-Claim Self-Audit: every claim must cite exact section/table/figure or provenance; zero invented baselines or citations.

Write TWO files inside $PAPER_DIR:
1. $OUT_JSON — strict raw JSON matching the exact schema in $SKILL (status, summary, strengths, major_comments, minor_comments, questions, score).
2. $OUT_MD — human-readable Sputnik multi-lens peer review with 4-lens notes, measured-vs-claimed audit, ambition-preserving revision path, and calibrated ${VENUE^^} recommendation.

Do NOT edit paper.tex, main.tex, figures, or any manuscript file.
EOF

codex exec --skip-git-repo-check --model "$MODEL" --cd "$PAPER_DIR" --add-dir "$REPO_ROOT" --sandbox workspace-write "$(cat "$PROMPT_FILE")"
echo "Wrote $OUT_JSON and $OUT_MD"
