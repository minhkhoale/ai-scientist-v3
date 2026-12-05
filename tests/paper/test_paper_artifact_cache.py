"""Reuse never bypasses current evidence, artifact hashes, or local contracts."""
import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from src.orchestrator import paper_artifact_cache as cache
from src.orchestrator.paper_workflow import freeze_plan, prepare_evidence
from src.orchestrator.paper_data import write_paper_data


@pytest.fixture
def paper(tmp_path):
    (tmp_path / "paper_data.json").write_text(json.dumps({"grounding_sources": {"score": {"value": 0.3}}, "final_evaluation": {"outcome": "not_qualified"}}))
    (tmp_path / "claims_grounding.json").write_text(json.dumps({"claims": [{"claim": "Scoped result", "source_ids": ["score"]}]}))
    (tmp_path / "references.bib").write_text("@article{known,title={Known}}")
    (tmp_path / "references_provenance.json").write_text(json.dumps({"references": [{"id": "ref.test", "citation_key": "known"}]}))
    (tmp_path / "paper.tex").write_text("A scoped manuscript.")
    (tmp_path / "paper_workflow_requirements.md").write_text("Keep failures explicit.")
    (tmp_path / "style_reference_notes.md").write_text("Inspected style exemplar.")
    prepare_evidence(tmp_path, min_refs=1, max_refs=3)
    (tmp_path / "paper_plan.json").write_text(json.dumps({"title": "Scoped result", "sections": [{"id": "results", "title": "Results", "purpose": "Report scope", "source_ids": ["score"], "claim_ids": ["claim_1"], "citation_keys": ["known"]}], "figures": [], "scientific_boundaries": ["No general guarantee"]}))
    freeze_plan(tmp_path)
    cache.configure(tmp_path, {"min_refs": "1", "max_refs": "3", "skills": "write-paper,scientific-evidence"})
    return tmp_path


@pytest.mark.parametrize("stage", ["plan", "references"])
def test_matching_artifacts_are_locally_revalidated_and_reused(paper, stage):
    cache.record(paper, stage)
    assert cache.reuse(paper, stage)
    assert json.loads((paper / f"paper_cache_{stage}_status.json").read_text())["hit"]


@pytest.mark.parametrize("changed", ["paper_data.json", "references.bib", "paper_workflow_requirements.md", "claims_grounding.json", "paper.tex"])
def test_plan_cache_invalidates_changed_science_or_requirements(paper, changed):
    cache.record(paper, "plan")
    path = paper / changed
    path.write_text(path.read_text() + "\n ")
    assert not cache.reuse(paper, "plan")


def test_source_file_changes_invalidate_even_when_registry_is_unchanged(paper, tmp_path):
    source = tmp_path / "external_report.txt"; source.write_text("first observation")
    data = json.loads((paper / "paper_data.json").read_text())
    data["grounding_sources"]["score"]["path"] = str(source)
    (paper / "paper_data.json").write_text(json.dumps(data))
    cache.record(paper, "references")
    source.write_text("corrected observation")
    assert not cache.reuse(paper, "references")


@pytest.mark.parametrize("stage,output", [("references", "references_provenance.json"), ("plan", "paper_plan.json")])
def test_changed_or_missing_outputs_cannot_hit(paper, stage, output):
    cache.record(paper, stage)
    (paper / output).unlink()
    assert not cache.reuse(paper, stage)


def test_new_model_or_instructions_invalidates_reuse(paper):
    cache.record(paper, "references")
    cache.configure(paper, {"model": "different", "min_refs": "1"})
    assert not cache.reuse(paper, "references")


def test_bad_provenance_is_never_recorded(paper):
    (paper / "references_provenance.json").write_text('{"references": []}')
    with pytest.raises(ValueError, match="provenance"):
        cache.record(paper, "references")
    assert not cache.reuse(paper, "references")


def test_symlink_output_is_a_miss_and_does_not_modify_target(paper, tmp_path):
    cache.record(paper, "plan")
    target = tmp_path / "outside"; target.write_text("unchanged")
    (paper / "paper_plan.json").unlink(); (paper / "paper_plan.json").symlink_to(target)
    assert not cache.reuse(paper, "plan")
    assert target.read_text() == "unchanged"


def test_figures_reuse_across_text_repairs_but_not_asset_changes(paper):
    from tests.paper_step_support import diagram_row, write_manifest, write_valid_png
    figures = paper / "figures"; figures.mkdir()
    write_valid_png(figures / "overview.png", width=1600, height=800)
    (figures / "overview.pdf").write_bytes(b"%PDF-1.4\nfixture")
    write_manifest(paper, [diagram_row(min_font_size_pt=9.0, source_ids=["score"], generator="matplotlib")])
    (paper / "paper.tex").write_text(r"\includegraphics{figures/overview.pdf}")
    cache.record(paper, "figures")
    (paper / "paper.tex").write_text(r"New discussion. \includegraphics{figures/overview.pdf}")
    assert cache.reuse(paper, "figures")
    (figures / "overview.pdf").write_bytes(b"%PDF-1.4\naltered")
    assert not cache.reuse(paper, "figures")


def test_figures_require_current_tex_references_to_validate(paper):
    from tests.paper_step_support import diagram_row, write_manifest, write_valid_png
    figures = paper / "figures"; figures.mkdir()
    write_valid_png(figures / "overview.png", width=1600, height=800)
    (figures / "overview.pdf").write_bytes(b"%PDF-1.4\nfixture")
    write_manifest(paper, [diagram_row(min_font_size_pt=9.0, source_ids=["score"], generator="matplotlib")])
    (paper / "paper.tex").write_text(r"\includegraphics{figures/overview.pdf}")
    cache.record(paper, "figures")
    (paper / "paper.tex").write_text(r"\includegraphics{figures/missing.pdf}")
    assert not cache.reuse(paper, "figures")


def test_concept_figure_without_host_provenance_cannot_be_cached(paper):
    from tests.paper_step_support import write_strategy
    write_strategy(paper, [{"figure_id": "overview", "preferred_generator": "generate-concept-figure", "purpose": "Scoped overview"}])
    (paper / "figure_manifest.json").write_text('{"figures": []}')
    with pytest.raises(ValueError, match="host provenance"):
        cache.record(paper, "figures")


def test_shell_reuses_plan_and_replans_when_evidence_changes(paper):
    repo = Path(__file__).resolve().parents[2]
    (paper / "valid_plan.json").write_text((paper / "paper_plan.json").read_text())
    (paper / "instruction.md").write_text("Keep scientific boundaries explicit.")
    (paper / "task_source").mkdir()
    (paper / "task_source/task.md").write_text("A scoped task")
    (paper / "task").symlink_to(paper / "task_source", target_is_directory=True)
    initial = json.loads((paper / "paper_data.json").read_text())
    initial["generated_at"] = "old"
    (paper / "paper_data.json").write_text(json.dumps(initial))
    shell = f'''
set -euo pipefail
source {shlex.quote(str(repo / 'src/scripts/lib/paper_workflow.sh'))}
REPO_ROOT={shlex.quote(str(repo))}
OUTPUT_DIR={shlex.quote(str(paper))}
PYTHON_BIN={shlex.quote(sys.executable)}
CURRENT_PAPER_INSTRUCT_PATH="$OUTPUT_DIR/instruction.md"
CURRENT_SELECTED_PAPER_SKILLS=write-paper,scientific-evidence
TASK_DIR="$OUTPUT_DIR/task_source"
PAPER_WORKFLOW_MODE=compact
PAPER_FORMAT=iclr
PAPER_MIN_REFS=1
PAPER_MAX_REFS=3
AGENT=fake
TIMESTAMP=test
render_prompt() {{ echo stable-requirements; }}
write_agent_prompt_file() {{ printf '%s' "$2" > "$1"; }}
run_prompt_stage_with_feedback() {{
  echo "$1" >> "$OUTPUT_DIR/plan_calls"
  cp "$OUTPUT_DIR/valid_plan.json" "$OUTPUT_DIR/paper_plan.json"
}}
prepare_compact_paper_workflow
"$PYTHON_BIN" -c 'import json,sys; from pathlib import Path; from src.orchestrator.paper_data import write_paper_data; p=Path(sys.argv[1]); d=json.loads(p.read_text()); d["generated_at"]="new-run"; write_paper_data(d,p,preserve_unchanged=True)' "$OUTPUT_DIR/paper_data.json"
prepare_compact_paper_workflow
'''
    first = subprocess.run(["bash", "-c", shell], text=True, capture_output=True)
    assert first.returncode == 0, first.stderr
    assert (paper / "plan_calls").read_text().splitlines() == ["paper_plan"]
    data = json.loads((paper / "paper_data.json").read_text())
    data["grounding_sources"]["score"]["value"] = 0.4
    (paper / "paper_data.json").write_text(json.dumps(data))
    second = subprocess.run(["bash", "-c", shell], text=True, capture_output=True)
    assert second.returncode == 0, second.stderr
    assert (paper / "plan_calls").read_text().splitlines() == ["paper_plan", "paper_plan"]


@pytest.mark.parametrize("script", ["paper.sh", "paper_edit.sh"])
def test_reference_cache_hit_does_not_call_reference_agents(script, tmp_path):
    repo = Path(__file__).resolve().parents[2]
    text = (repo / "src/scripts" / script).read_text()
    start = text.index("initialize_paper_artifact_cache\nif ")
    end = text.index('\nif [ "$TWO_STAGE" -eq 1 ]; then', start)
    shell = '''
set -euo pipefail
initialize_paper_artifact_cache() { :; }
reuse_paper_artifact() { return 0; }
record_paper_artifact() { :; }
paper_gate_start() { :; }
paper_gate_finish() { :; }
RESOLVED_REFERENCE_MODE=refresh
run_prompt_stage_with_feedback() { echo unexpected_agent >&2; exit 99; }
run_reference_retrieval_with_log() { echo unexpected_retrieval >&2; exit 99; }
''' + text[start:end]
    result = subprocess.run(["bash", "-c", shell], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_reused_plan_can_checkpoint_successful_new_manuscript(paper):
    cache.record(paper, "plan")
    (paper / "paper.tex").write_text("Final scoped manuscript after writing.")
    assert not cache.reuse(paper, "plan")
    # Called by the shell only after final validation/review/audit success.
    cache.record(paper, "plan")
    assert cache.reuse(paper, "plan")


def test_declared_task_alias_can_be_cached_but_retargeting_invalidates(paper, tmp_path):
    target = tmp_path / "task_target"; target.mkdir()
    (target / "task.md").write_text("Scoped task")
    (paper / "task").symlink_to(target, target_is_directory=True)
    cache.configure(paper, {"min_refs": "1"}, aliases={"task": str(target)})
    cache.record(paper, "references")
    assert cache.reuse(paper, "references")
    (target / "task.md").write_text("Different scope")
    assert not cache.reuse(paper, "references")
    cache.record(paper, "references")
    other = tmp_path / "other"; other.mkdir()
    (other / "task.md").write_text("Different scope")
    (paper / "task").unlink(); (paper / "task").symlink_to(other, target_is_directory=True)
    assert not cache.reuse(paper, "references")


def test_undeclared_or_nested_symlink_is_not_trusted(paper, tmp_path):
    target = tmp_path / "task_target"; target.mkdir()
    (paper / "task").symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        cache.record(paper, "references")
    cache.configure(paper, {"min_refs": "1"}, aliases={"task": str(target)})
    (target / "nested").symlink_to(paper / "references.bib")
    with pytest.raises(ValueError, match="symlink"):
        cache.record(paper, "references")


def test_timestamp_only_preparation_retains_frozen_bytes_and_cache(paper):
    data = json.loads((paper / "paper_data.json").read_text())
    data["generated_at"] = "2026-12-05T00:00:00Z"
    write_paper_data(data, paper / "paper_data.json", preserve_unchanged=True)
    prepare_evidence(paper)
    freeze_plan(paper)
    cache.record(paper, "plan")
    before = (paper / "paper_data.json").read_bytes()
    data["generated_at"] = "2026-12-05T01:00:00Z"
    write_paper_data(data, paper / "paper_data.json", preserve_unchanged=True)
    assert (paper / "paper_data.json").read_bytes() == before
    assert cache.reuse(paper, "plan")
    data["final_evaluation"]["protocol_generated_at"] = "changed"
    write_paper_data(data, paper / "paper_data.json", preserve_unchanged=True)
    assert not cache.reuse(paper, "plan")


def test_timestamp_preservation_does_not_hide_type_changes(paper):
    data = {"generated_at": "old", "qualified": True}
    write_paper_data(data, paper / "paper_data.json", preserve_unchanged=True)
    write_paper_data({"generated_at": "new", "qualified": 1}, paper / "paper_data.json", preserve_unchanged=True)
    assert json.loads((paper / "paper_data.json").read_text())["generated_at"] == "new"


def test_relative_documentary_file_uses_declared_results_alias(paper, tmp_path):
    results = tmp_path / "results_target"; results.mkdir()
    (results / "report.json").write_text('{"outcome": "failed"}')
    (paper / "results").symlink_to(results, target_is_directory=True)
    data = json.loads((paper / "paper_data.json").read_text())
    data["grounding_sources"]["score"]["path"] = "results/report.json"
    (paper / "paper_data.json").write_text(json.dumps(data))
    cache.configure(paper, {"min_refs": "1"}, aliases={"results": str(results)})
    cache.record(paper, "references")
    assert cache.reuse(paper, "references")
    (results / "report.json").write_text('{"outcome": "passed"}')
    assert not cache.reuse(paper, "references")
