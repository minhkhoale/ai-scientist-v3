import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from src.orchestrator.paper_draft_checkpoint import record, verify
from src.orchestrator.paper_workflow import freeze_plan, prepare_evidence
from tests.paper.test_paper_workflow import plan


@pytest.fixture
def draft(tmp_path):
    workspace = tmp_path
    (workspace / "paper_data.json").write_text(json.dumps({"grounding_sources": {"result.score": {"value": 0.3}}}))
    (workspace / "claims_grounding.json").write_text(json.dumps({"claims": [{"claim": "Scoped result", "source_ids": ["result.score"]}]}))
    (workspace / "references.bib").write_text("@article{known,title={Known}}")
    (workspace / "style_reference_notes.md").write_text("Inspected exemplar")
    prepare_evidence(workspace)
    (workspace / "paper_plan.json").write_text(json.dumps(plan()))
    freeze_plan(workspace)
    (workspace / "paper.tex").write_text("Grounded draft")
    (workspace / "method_scope_audit.json").write_text("{}")
    (workspace / "method_scope_audit.md").write_text("Scoped method")
    (workspace / "figure_manifest.json").write_text('{"figures": []}')
    (workspace / "figures").mkdir()
    (workspace / "writer.log").write_text(json.dumps({"type": "turn.completed", "usage": {"output_tokens": 12}}))
    return workspace


def test_completed_draft_can_resume_after_verifying_all_inputs(draft):
    record(draft, draft / "writer.log")
    verify(draft)


def test_resume_preserves_completed_review_without_claiming_approval(draft):
    review_log = draft / "review.log"
    review_log.write_text(json.dumps({"type": "turn.completed"}))
    (draft / "paper_review.json").write_text(json.dumps({"status": "revise"}))
    (draft / "paper_review_feedback.json").write_text(json.dumps({"major_comment_count": 1}))
    record(draft, draft / "writer.log", completed_review_log=review_log)
    verify(draft)
    state = json.loads((draft / "paper_draft_checkpoint.json").read_text())
    assert state["completed_review"]["log"] == "review.log"
    assert json.loads((draft / "paper_review.json").read_text())["status"] == "revise"
    (draft / "paper_review_feedback.json").write_text('{}')
    with pytest.raises(ValueError, match="review"):
        verify(draft)


def test_incomplete_review_cannot_be_reused(draft):
    log = draft / "review.log"
    log.write_text(json.dumps({"type": "turn.failed"}))
    with pytest.raises(ValueError, match="no completed"):
        record(draft, draft / "writer.log", completed_review_log=log)


@pytest.mark.parametrize("completed_review", [False, True])
def test_resume_initializes_review_counter_from_verified_checkpoint(draft, completed_review):
    log = None
    if completed_review:
        log = draft / "review.log"
        log.write_text(json.dumps({"type": "turn.completed"}))
        (draft / "paper_review.json").write_text(json.dumps({"status": "revise"}))
        (draft / "paper_review_feedback.json").write_text('{}')
    record(draft, draft / "writer.log", completed_review_log=log)
    repo = Path(__file__).resolve().parents[2]
    script = (repo / "src/scripts/paper_edit.sh").read_text()
    start = script.index("\nreview_round=0\n")
    end = script.index("\nfigure_quality_repair_attempted=0", start)
    shell = (
        "set -euo pipefail\nRESUME_AFTER_DRAFT=1\n"
        f"REPO_ROOT={shlex.quote(str(repo))}\nOUTPUT_DIR={shlex.quote(str(draft))}\n"
        f"PYTHON_BIN={shlex.quote(sys.executable)}\n"
        + script[start:end]
        + f'\ntest "$review_round" -eq {int(completed_review)}\n'
    )
    result = subprocess.run(["bash", "-c", shell], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["paper.tex", "claims_grounding.json", "method_scope_audit.md", "writer.log", "paper_plan.json"])
def test_modified_artifacts_or_log_cannot_resume(draft, name):
    record(draft, draft / "writer.log")
    path = draft / name
    path.write_text(path.read_text() + "\nchanged")
    with pytest.raises(ValueError):
        verify(draft)


def test_failed_turn_is_not_a_completed_draft(draft):
    (draft / "writer.log").write_text(json.dumps({"type": "turn.failed"}))
    with pytest.raises(ValueError, match="no completed"):
        record(draft, draft / "writer.log")


def test_missing_required_artifact_cannot_checkpoint(draft):
    (draft / "method_scope_audit.json").unlink()
    with pytest.raises(ValueError, match="missing cache output"):
        record(draft, draft / "writer.log")


def test_resume_branch_reuses_completed_draft_without_launching_model():
    repo = Path(__file__).resolve().parents[2]
    text = (repo / "src/scripts/paper_edit.sh").read_text()
    start = text.index('  if [ "${RESUME_AFTER_DRAFT:-0}" -eq 1 ] && [ "$repair_round" -eq 0 ]; then')
    end = text.index('  if [ "$draft_stage_rc" -eq 0 ]; then', start)
    shell = '''set -euo pipefail
RESUME_AFTER_DRAFT=1
repair_round=0
run_prompt_stage_with_feedback() { echo unexpected_model_call; exit 99; }
''' + text[start:end] + '\ntest "$RESUME_AFTER_DRAFT" -eq 0\ntest "$draft_stage_rc" -eq 0\n'
    result = subprocess.run(["bash", "-c", shell], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "unexpected_model_call" not in result.stdout
