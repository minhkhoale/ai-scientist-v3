# Compact paper workflow

Legacy-mode native Codex evidence audits use an explicit `read-only` command sandbox and return
their contract through stdout. Set `PAPER_NATIVE_CODEX_BIN` to the real Codex CLI if
the writing executable is wrapped with different sandbox options. Prompt integrity,
managed audit copies, input hashes, and audit output validation still apply. Other
agent backends continue to require container mode for this audit. Documentary source
registries are inspected through their registered paths and frozen/scored payloads;
missing campaign fields alone do not determine whether those results exist.

When recording a post-review draft checkpoint, pass
`--completed-review-log <log-in-output-directory>` to
`python -m src.orchestrator.paper_draft_checkpoint record` alongside `--root`
and `--log`. The checkpoint verifies completion of that native review turn and
hashes its log and JSON/feedback artifacts. Resume restores one completed global
review instead of starting it again. This records execution state, not approval:
the original `revise` status and findings remain unchanged, and required repairs
and final host validation still apply. Legacy mode also retains its evidence audit.

`paper.sh` and `paper_edit.sh` use `--paper-workflow compact` by default. The same default applies when an investigation or pipeline invokes these scripts. Use `--paper-workflow legacy` (or `PAPER_WORKFLOW_MODE=legacy`) to retain the former writing and post-draft reference-enrichment flow. External-review revision mode retains its existing isolated revision contract and uses legacy mode.

## Stages

1. **Prepare evidence locally.** `paper_evidence.json` contains seeded claim IDs, source previews, citation keys, and explicit scientific status fields. `paper_evidence_sources.json` preserves every source entry; `paper_evidence_statuses.json` preserves all discovered qualification/status fields. Preview omissions are explicit. Full evidence remains available for targeted reads; the packet is an index, not an independent scientific authority or automatic approval of claims. Invalid seeded claim/source links fail before a writing call.
2. **Plan, expand, and technically review the outline.** The planning agent writes `paper_plan.json`, `style_reference_notes.md`, and `paper_expanded_outline.json`. The expanded outline breaks each section into paragraph bullets with a key point, evidence note, claim IDs, evidence source IDs, and citation keys. A technical reviewer checks support, scientific qualification, citation fit, and scope against the evidence before drafting. Findings are repaired in the outline and reviewed again, up to two outline repairs. The host validates section order, IDs, supporting sources, and planned claim/citation coverage before freezing.
3. **Freeze and draft once.** `paper_plan_frozen.json` records hashes of the plan, expanded outline, passing technical outline review, evidence packet/indexes, data, bibliography/provenance, style notes, venue, and selected/custom writing requirements. Drafting expands the approved outline paragraph by paragraph using a short stage-specific writer contract. Compact mode skips the automatic post-draft gap/retrieval/citation-weaving session. Writers generate planned figures and required evidence/claim/scope artifacts, then return control without running their own compile loops.
4. **Run host validation.** The host still checks figures, compilation, citations, grounding artifacts, page limits, and scope. These mechanical output checks remain mandatory after drafting. When every hard validation error is a page-limit failure, a repair may use at most two local LaTeX layout probes with shell escape disabled.
5. **Repair validated output issues.** Formatting, compilation, citation-integrity, page-budget, and other deterministic host checks still run after drafting. Manuscript repair prompts contain only relevant findings, excerpts, outline bullets, and evidence. Compact mode allows at most two manuscript repair rounds. Scientific claim/evidence disagreements belong in the pre-draft outline review and are not delegated to the final editorial reviewer.
6. **Editorial review.** Compact mode runs one final editorial review by default. It checks grammar, clarity, flow, terminology consistency, captions, and visible formatting only; its packet excludes technical evidence and validation details. It does not run a separate post-draft agentic evidence audit. Legacy mode retains its manuscript evidence audit.

The workflow preserves the selected paper profile, template, author policy, venue rules, scientific evidence requirements, and custom instructions. Planning and drafting agents have complete input artifacts available on demand. Repair guidance is scoped to the repair packet, but it is prompt-level: it does not technically revoke the agent's file access.

## Stage-specific skills

Compact mode restages the active skill directory before each agent invocation. Reference work gets retrieval and evidence skills; planning and technical outline review get evidence guidance; drafting gets a concise stage-specific version of the selected writer skill plus evidence and concept-figure skills; outline repairs get evidence guidance; manuscript repairs get concise writer guidance; figure-quality repairs get only figure-specific writer guidance. The final editorial reviewer does not load a paper-writing or scientific peer-review skill. Compilation and memory-log skills are absent because the host owns those gates. Explicit custom/domain skills remain active. Unknown stages and legacy mode keep the full configured selection. This changes loaded guidance, not the underlying tool permissions.

## Safe local repairs

Before host validation, `paper_mechanical.py` recovers missing canonical `figures/<stem>.png` previews from matching existing PDFs with a bounded local `pdftoppm` invocation. Existing previews are skipped, unsafe paths/symlinks are rejected, and incomplete or corrupt renderer output is never published. The helper writes `paper_mechanical_repairs.json` with attempted, successful, failed and skipped actions and whether compilation is needed. It does not edit manuscript text, numbers, citations, bibliography, frozen inputs, provenance attestations, or validator results. Normal compilation and scientific gates still run. The helper never executes a figure's source script.

## Validated artifact reuse

The workflow records local `paper_cache_references.json`, `paper_cache_plan.json`, and `paper_cache_figures.json` checkpoints. Reuse requires matching generation settings, selected instructions/skill contracts and pipeline code, scientific input files, actual documentary source bytes, artifact bytes, and a fresh local contract/provenance/figure validation. Changed or missing inputs/outputs and malformed checkpoints cause a cache miss. `paper_cache_<stage>_status.json` records the hit/miss reason. Receipts are checkpoints rather than scientific evidence.

Reference hits skip query-planning and retrieval agents. Plan hits skip the planning agent and reuse its frozen evidence/claim/citation plan. Figure hits skip figure preparation across text-only repairs when scientific inputs, figure files/sources, and host concept-figure provenance still match; current LaTeX graphic references are validated again. Explicit reference/figure refresh requests bypass their cache. Final compilation, review, and scientific auditing are never skipped by these checkpoints. Successful runs update plan checkpoints with the final manuscript/claim hashes. Edit seeding can carry existing receipts and plan artifacts into the new workspace, but every reused item is checked against that workspace's current inputs. Cache setup failure runs the normal stages. Host-declared `task`, `aggregated`, `extra_tasks`, and `results` directory aliases are supported only while their resolved targets match the script configuration; nested symlinks remain ineligible. Hashing those task/enrichment dependencies is bounded. In compact mode, preparation retains existing `paper_data.json` bytes when only its top-level `generated_at` string changes. Every scientific field and nested protocol timestamp still invalidates reuse when changed; raw frozen-plan hashes remain authoritative.

## Usage reports

After each recorded agent stage, the scripts write:

- `metrics/paper_stage_usage.json`
- `metrics/paper_stage_usage.md`

Reports live under `AGENTIC_COST_ROOT`, which defaults to the paper output directory. If the parent campaign supplies a shared accounting root, reports aggregate paper-phase events there. Rebuild a report offline with:

```bash
python -m src.investigation.paper_usage --root /path/to/accounting/root
```

Each stage reports uncached input, cached input, cache creation, output, reasoning output (a subset of output), invocation count, observed provider/model calls, completed tool calls, repair rounds, and missing usage/log fields. Native Codex aggregate turn usage cannot reveal how many model requests occurred: provider/model calls remain null rather than treating one agent invocation as one model request. Tool counts count completed items once, excluding started duplicates. Tokens come from the reconciled cost ledger, not from summing native and normalized log records again. Cost-only events do not create false missing-usage warnings.

Historic ledgers are supported. These reports describe observed usage, not a token cap or a demonstrated savings percentage. Compare workflows on the same frozen evidence and check scientific/validation quality alongside token counts. No live-model savings benchmark is part of the implementation tests.
