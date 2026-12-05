import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from src.investigation.paper_stage_skills import skills_for_paper_stage
from src.investigation.skill_scope import PAPER_SKILLS_BY_PROFILE


@pytest.mark.parametrize("stage,expected", [
    ("reference_query_plan", {"retrieve-references", "scientific-evidence"}),
    ("paper_plan", {"scientific-evidence"}),
    ("paper_plan_repair_round_1", {"scientific-evidence"}),
    ("paper", {"write-paper", "scientific-evidence", "generate-concept-figure"}),
    ("paper_repair_round_1", {"write-paper", "scientific-evidence"}),
    ("paper_review", {"review-paper", "scientific-evidence"}),
    ("paper_evidence_audit", {"scientific-evidence"}),
])
def test_known_stages_get_only_relevant_skills(stage, expected):
    assert set(skills_for_paper_stage(stage, PAPER_SKILLS_BY_PROFILE["default"], include_review=True)) == expected


def test_custom_skills_and_standalone_writer_are_preserved():
    selected = (*PAPER_SKILLS_BY_PROFILE["standalone"], "domain-guidance")
    assert set(skills_for_paper_stage("paper_repair_round_1", selected)) == {"write-paper-standalone", "scientific-evidence", "domain-guidance"}
    assert "domain-guidance" in skills_for_paper_stage("paper_review", selected, include_review=True)
    assert skills_for_paper_stage("unknown", selected) == selected


@pytest.mark.parametrize("script", ["paper.sh", "paper_edit.sh"])
def test_actual_staging_removes_previous_stage_skills(script, tmp_path):
    repo = Path(__file__).resolve().parents[2]
    text = (repo / "src/scripts" / script).read_text()
    start = text.index("stage_paper_skills() {")
    end = text.index('\nstage_paper_skills "$CURRENT_SELECTED', start)
    for folder in ("results", "memory", "task"):
        (tmp_path / folder).mkdir()
    (tmp_path / "task/task.md").write_text("# Goal\nA scoped paper\n# Rubrics\nGrounded claims")
    shell = f'''
set -euo pipefail
{text[start:end]}
REPO_ROOT={shlex.quote(str(repo))}
OUTPUT_DIR={shlex.quote(str(tmp_path))}
PYTHON_BIN={shlex.quote(sys.executable)}
FORMATTED_SKILLS_REL_DIR=.codex/skills
RESULTS_DIR="$OUTPUT_DIR/results"
GLOBAL_MEMORY_DIR="$OUTPUT_DIR/memory"
PAPER_MIN_REFS=1
PAPER_MAX_REFS=3
PAPER_FORMAT=iclr
PAPER_REVIEW_ROUNDS=1
VENUE_SOURCE_PATH=
CONTRIBUTIONS_SOURCE_PATH=
export PAPER_WORKFLOW_MODE=compact
stage_venue_file() {{ :; }}
stage_contributions_file() {{ :; }}
stage_author_block_file() {{ :; }}
stage_paper_skills '{','.join(PAPER_SKILLS_BY_PROFILE['default'])}' ignored 1 paper
test -d "$OUTPUT_DIR/.codex/skills/write-paper"
stage_paper_skills '{','.join(PAPER_SKILLS_BY_PROFILE['default'])}' ignored 1 paper_review
test -d "$OUTPUT_DIR/.codex/skills/review-paper"
test ! -d "$OUTPUT_DIR/.codex/skills/write-paper"
test ! -d "$OUTPUT_DIR/.codex/skills/retrieve-references"
test ! -d "$OUTPUT_DIR/.codex/skills/validate-paper"
'''
    result = subprocess.run(["bash", "-c", shell], text=True, capture_output=True, env=os.environ.copy())
    assert result.returncode == 0, result.stderr
