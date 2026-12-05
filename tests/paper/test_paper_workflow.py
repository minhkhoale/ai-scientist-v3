"""Scientific boundaries and stage orchestration for compact paper writing."""
import json
import subprocess
import shlex
import sys
from pathlib import Path

import pytest

from src.orchestrator.paper_workflow import (
    compact_replacements, freeze_plan, prepare_evidence, read_object,
    repair_context, stage_prompt, validate_plan, verify_frozen_plan,
)


@pytest.fixture
def workspace(tmp_path):
    data = {"grounding_sources": {"result.score": {"type": "metric", "value": 0.3}},
            "final_evaluation": {"outcome": "not_qualified", "qualification": {"valid": False, "failure_reason": "unknown"}},
            "downstream_study": {"status": "completed"}}
    (tmp_path / "paper_data.json").write_text(json.dumps(data))
    (tmp_path / "claims_grounding.json").write_text(json.dumps({"claims": [{"claim": "The final evaluation failed qualification.", "source_ids": ["result.score"]}]}))
    (tmp_path / "references.bib").write_text("@article{known,title={Known}}")
    (tmp_path / "style_reference_notes.md").write_text("Published exemplars and inspected limitations.")
    prepare_evidence(tmp_path)
    return tmp_path


def plan():
    return {"title": "A scoped result", "sections": [{"id": "results", "title": "Results", "purpose": "Report findings and qualification failure", "claim_ids": ["claim_1"], "source_ids": ["result.score"], "citation_keys": ["known"]}], "figures": [{"purpose": "Measured score", "source_ids": ["result.score"]}], "scientific_boundaries": ["Failure is not a success; no causal attribution."]}


def test_evidence_retains_failed_qualification_independently(workspace):
    packet = read_object(workspace / "paper_evidence.json")
    statuses = {row["path"]: row["value"] for row in packet["scientific_statuses"]}
    assert statuses["final_evaluation.outcome"] == "not_qualified"
    assert statuses["final_evaluation.qualification.valid"] is False
    assert statuses["downstream_study.status"] == "completed"
    assert packet["claims"][0]["source_ids"] == ["result.score"]


@pytest.mark.parametrize("field,bad", [("claim_ids", ["invented"]), ("source_ids", ["unknown"]), ("citation_keys", ["fabricated"])])
def test_plan_rejects_unknown_evidence_and_citations(workspace, field, bad):
    value = plan(); value["sections"][0][field] = bad
    with pytest.raises(ValueError, match=field):
        validate_plan(workspace, value)


def test_plan_cannot_silently_drop_seeded_failures(workspace):
    value = plan(); value["sections"][0]["claim_ids"] = []
    with pytest.raises(ValueError, match="every seeded claim"):
        validate_plan(workspace, value)


def test_fresh_paper_requires_claims_mapped_to_sources_and_sections(workspace):
    (workspace / "claims_grounding.json").unlink()
    prepare_evidence(workspace)
    value = plan(); value["sections"][0]["claim_ids"] = []
    with pytest.raises(ValueError, match="source-linked proposed claims"):
        validate_plan(workspace, value)
    value["claims"] = [{"claim_id": "new_1", "claim": "A measured score of 0.3.", "source_ids": ["result.score"], "evidence_status": "descriptive"}]
    value["sections"][0]["claim_ids"] = ["new_1"]
    validate_plan(workspace, value)
    value["sections"][0]["source_ids"] = []
    with pytest.raises(ValueError, match="include the evidence"):
        validate_plan(workspace, value)


def test_plan_validates_reference_count_before_drafting(workspace):
    prepare_evidence(workspace, min_refs=1, max_refs=2)
    value = plan(); value["sections"][0]["citation_keys"] = []
    with pytest.raises(ValueError, match="reference limits"):
        validate_plan(workspace, value)


def test_frozen_inputs_detect_mutation(workspace):
    (workspace / "paper_plan.json").write_text(json.dumps(plan()))
    freeze_plan(workspace)
    verify_frozen_plan(workspace)
    (workspace / "references.bib").write_text("@article{fabricated,title={No}}")
    with pytest.raises(ValueError, match="references.bib"):
        stage_prompt(workspace, "draft")


def test_repair_context_selects_only_affected_sections(workspace):
    (workspace / "paper.tex").write_text(r"\section{Introduction}" + "a" * 40000 + r"\section{Results}\label{sec:result}Measured failure." + r"\section{Conclusion}Scoped conclusion.")
    (workspace / "validation_feedback.json").write_text(json.dumps({"hard_errors": ["Incorrect source in sec:result"]}))
    context = repair_context(workspace)
    assert [s["title"] for s in context["selected_sections"]] == ["Results"]
    assert len(json.dumps(context)) < 3000
    assert len(context["section_index"]) == 3


def test_repair_context_contains_only_implicated_sources_and_bounded_feedback(workspace):
    (workspace / "paper_plan.json").write_text(json.dumps({"sections": [
        {"id": "results", "title": "Results", "source_ids": ["result.score"]},
        {"id": "intro", "title": "Introduction", "source_ids": ["unrelated.source"]},
    ]}))
    (workspace / "paper_evidence_sources.json").write_text(json.dumps({
        "result.score": {"value": 0.3}, "unrelated.source": {"value": "x" * 10000},
    }))
    (workspace / "paper.tex").write_text(
        r"\section{Results}\label{sec:result}Measured result." +
        r"\section{Introduction}" + "UNRELATED" * 5000
    )
    (workspace / "validation_feedback.json").write_text(json.dumps({
        "hard_errors": ["Incorrect source in sec:result"], "irrelevant": "x" * 20000,
    }))
    context = repair_context(workspace)
    assert list(context["source_entries"]) == ["result.score"]
    assert "unrelated.source" not in json.dumps(context)
    assert "UNRELATED" not in json.dumps(context)
    assert len(json.dumps(context)) < 12000


def test_repair_prompt_forbids_reloading_full_manuscript_and_evidence(workspace):
    (workspace / "paper_plan.json").write_text(json.dumps(plan()))
    freeze_plan(workspace)
    (workspace / "paper.tex").write_text(r"\section{Results}Scoped result.")
    (workspace / "validation_feedback.json").write_text(json.dumps({"hard_errors": ["Incorrect source"]}))
    prompt = stage_prompt(workspace, "repair")
    assert "Do not reread or include the full paper.tex" in prompt
    assert "Do not load the full evidence packet or source index" in prompt
    assert "repair packet is the complete input" in prompt


@pytest.mark.parametrize("errors,allowed", [
    (["page-limit validation failed: body uses 7 pages"], True),
    (["page-limit validation failed: body uses 9 pages", "invalid claim source"], False),
    (["invalid claim source"], False),
    ([], False),
])
def test_layout_probes_are_bounded_and_only_for_pagination_repairs(workspace, errors, allowed):
    (workspace / "paper_plan.json").write_text(json.dumps(plan()))
    freeze_plan(workspace)
    (workspace / "validation_feedback.json").write_text(json.dumps({"hard_errors": errors}))
    prompt = stage_prompt(workspace, "repair")
    assert ("at most two local layout probes" in prompt) is allowed
    assert "host runs the entire validation batch" in prompt
    if allowed:
        assert "-no-shell-escape" in prompt
        assert "validate_page_budget" in prompt
        assert "PYTHONPATH=" in prompt
        assert "numerical fill ratio" in prompt
        assert "preserve scientific content" in prompt
        assert "finish after one writing pass" not in prompt
    assert "at most two local layout probes" not in stage_prompt(workspace, "draft")


def test_all_sources_remain_indexed_when_preview_is_bounded(workspace):
    data = read_object(workspace / "paper_data.json")
    data["grounding_sources"].update({f"source_{i}": {"value": i} for i in range(200)})
    (workspace / "paper_data.json").write_text(json.dumps(data))
    packet = prepare_evidence(workspace)
    assert len(packet["source_preview"]) == 64
    assert packet["omitted_preview_source_count"] == 137
    assert len(read_object(workspace / packet["source_index"])) == 201


def test_large_optional_context_is_replaced_by_retrieval_pointer():
    extra = compact_replacements({"RESULTS_README": "x" * 100000, "GLOBAL_MEMORY_RECENT_JSON": "y" * 100000, "PAPER_FORMAT": "icml"})
    assert len(json.dumps(extra)) < 500
    assert extra["PAPER_FORMAT"] == "icml"


def test_workflow_writes_do_not_follow_agent_symlinks(workspace, tmp_path):
    target = tmp_path / "untouched.txt"
    target.write_text("keep")
    (workspace / "paper_evidence.json").unlink()
    (workspace / "paper_evidence.json").symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        prepare_evidence(workspace)
    assert target.read_text() == "keep"


def test_shell_planner_rejects_invalid_plan_then_freezes(workspace):
    root = Path(__file__).resolve().parents[2]
    invalid = plan(); invalid["sections"][0]["citation_keys"] = ["fabricated"]
    (workspace / "invalid.json").write_text(json.dumps(invalid))
    (workspace / "valid.json").write_text(json.dumps(plan()))
    shell = f'''
set -euo pipefail
source {shlex.quote(str(root / 'src/scripts/lib/paper_workflow.sh'))}
REPO_ROOT={shlex.quote(str(root))}
OUTPUT_DIR={shlex.quote(str(workspace))}
PYTHON_BIN={shlex.quote(sys.executable)}
PAPER_WORKFLOW_MODE=compact
PAPER_MIN_REFS=1
PAPER_MAX_REFS=2
CURRENT_PAPER_INSTRUCT_PATH=ignored
AGENT=fake
TIMESTAMP=test
render_prompt() {{ echo 'Preserve failed qualification and scope.'; }}
write_agent_prompt_file() {{ printf '%s' "$2" > "$1"; }}
run_prompt_stage_with_feedback() {{
  echo "$1" >> "$OUTPUT_DIR/stages"
  if [ "$1" = paper_plan ]; then
    cp "$OUTPUT_DIR/invalid.json" "$OUTPUT_DIR/paper_plan.json"
  else
    cp "$OUTPUT_DIR/valid.json" "$OUTPUT_DIR/paper_plan.json"
  fi
}}
prepare_compact_paper_workflow
compact_paper_prompt draft > "$OUTPUT_DIR/draft_prompt.md"
'''
    subprocess.run(["bash", "-c", shell], check=True, capture_output=True, text=True)
    assert (workspace / "stages").read_text().splitlines() == ["paper_plan", "paper_plan_repair_round_1"]
    verify_frozen_plan(workspace)
    prompt = (workspace / "draft_prompt.md").read_text()
    assert "citations integrated" in prompt
    assert "Do not repeatedly compile" in prompt


@pytest.mark.parametrize("major,expected", [(False, ["paper"]), (True, ["paper", "paper_repair_round_1"])])
def test_compact_global_review_does_not_force_unneeded_rewrite(tmp_path, major, expected):
    from tests.paper.test_paper_script_contracts import _run_revision_audit_loop
    overrides = '''
PAPER_WORKFLOW_MODE=compact
PAPER_REVIEW_ROUNDS=1
compact_paper_prompt() { echo "$1"; }
verify_compact_paper_inputs() { :; }
paper_workflow_usage() { :; }
reuse_paper_artifact() { return 1; }
paper_local_mechanical_repairs() { :; }
record_paper_artifact() { :; }
checkpoint_validated_paper_artifacts() { :; }
checkpoint_completed_draft() { :; }
run_paper_review_gate() { echo review >> "$OUTPUT_DIR/reviews"; }
save_review_revision_pdf() { :; }
'''
    overrides += f"review_feedback_has_major_comments() {{ return {0 if major else 1}; }}\n"
    result = _run_revision_audit_loop(tmp_path, [0], overrides=overrides)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "stages").read_text().splitlines() == expected
    assert (tmp_path / "reviews").read_text().splitlines() == ["review"]


@pytest.mark.parametrize("script", ["paper.sh", "paper_edit.sh"])
def test_compact_review_contract_exhaustion_fails(script, tmp_path):
    root = Path(__file__).resolve().parents[2]
    text = (root / "src/scripts" / script).read_text()
    start = text.index("run_paper_review_gate() {")
    end = text.index("\n}\n", start) + 3
    shell = f'''
set -eu
{text[start:end]}
OUTPUT_DIR={shlex.quote(str(tmp_path))}
AGENT=fake
TIMESTAMP=test
PAPER_WORKFLOW_MODE=compact
PAPER_REVIEW_INSTRUCT_PATH=review
CURRENT_PAPER_INSTRUCT_PATH=main
REVIEW_JSON_PATH="$OUTPUT_DIR/review.json"
REVIEW_MD_PATH="$OUTPUT_DIR/review.md"
REVIEW_FEEDBACK_JSON_PATH="$OUTPUT_DIR/feedback.json"
REVIEW_FEEDBACK_MD_PATH="$OUTPUT_DIR/feedback.md"
REVIEW_STAGE_FEEDBACK_JSON_PATH="$OUTPUT_DIR/stage.json"
REVIEW_STAGE_FEEDBACK_MD_PATH="$OUTPUT_DIR/stage.md"
REVIEW_LOG_FILE="$OUTPUT_DIR/log"
clear_stale_review_artifacts() {{ :; }}
clear_review_feedback_artifacts() {{ :; }}
build_paper_review_packet() {{ :; }}
render_prompt() {{ echo review; }}
run_prompt_stage_with_feedback() {{ :; }}
finalize_paper_review() {{ echo 'invalid review'; return 1; }}
write_stage_contract_feedback() {{ :; }}
run_paper_review_gate 1
'''
    result = subprocess.run(["bash", "-c", shell], capture_output=True, text=True)
    assert result.returncode == 3, result.stderr
    assert "final global review contract remained invalid" in result.stderr


@pytest.mark.parametrize("script", ["paper.sh", "paper_edit.sh"])
def test_shell_selects_fresh_draft_and_targeted_repair(script):
    root = Path(__file__).resolve().parents[2]
    path = root / "src/scripts" / script
    text = path.read_text()
    subprocess.run(["bash", "-n", str(path)], check=True)
    # Execute the actual stage-selection branch with stubbed launch dependencies.
    start = text.index('  elif [ "$repair_round" -eq 0 ]; then', text.index('prepare_compact_paper_workflow || exit $?'))
    end = text.index('\n  fi', text.index('CURRENT_PAPER_STAGE_NAME="paper_repair_round_', start)) + len('\n  fi')
    branch = 'if false; then :;\n' + text[start:end].lstrip().replace('elif ', 'elif ', 1)
    for round_number, expected in [(0, "draft"), (1, "repair")]:
        stub = 'compact_paper_prompt() { echo "$1"; }; render_prompt() { echo legacy; };\n'
        stub += f'PAPER_WORKFLOW_MODE=compact; repair_round={round_number}; OUTPUT_DIR=/tmp; PAPER_LOG_FILE=/tmp/log; AGENT=codex; TIMESTAMP=0; PAPER_MAX_REPAIR_ROUNDS=3;\n'
        result = subprocess.run(["bash", "-c", stub + branch + '\nprintf "selected=%s" "$PROMPT"'], text=True, capture_output=True, check=True)
        assert f"selected={expected}" in result.stdout
