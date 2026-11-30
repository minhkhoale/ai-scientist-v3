# Living research report

`agsci report` writes a report before the first experiment and fills it in as results arrive. It is
modelled on a paper draft: objective, gaps, method, related work, required experiments, results, risks,
and an evidence appendix. A result that does not exist yet stays **PENDING**.

```bash
# 1. Create it from a finished `agsci propose` run (selected.jsonl if present, else all proposals).
agsci report init results/proposals/<run> --out report --title "My study" [--ids cand_a cand_b] [--method-file method.md]

# 2. Mark work and record evidence.
agsci report running report X1
agsci report result report X1 DONE --metrics m.json --verdict supported --job-id 123 --commit abc --files out/x.json \
  [--narrative-file note.md]
agsci report result report X2 FAILED --job-id 124 --metrics fail.json

# 3. Change a preregistered rule only as a numbered amendment.
agsci report amend report X1 threshold "at least 20% lower MSE" --reason "interim data"

agsci report status report     # one line per experiment
agsci report verify report     # exits 1 if the report and its preregistration disagree
```

## Files

| File | Purpose |
|---|---|
| `REPORT.md` | The report. Sections are `<!-- block:id -->` blocks; updates replace one block and never rewrite the file. |
| `experiments.json` | One record per required experiment: claim, stages, metric, pass/fail rule, falsifier, GPU-hours, status, verdict, evidence ids. |
| `prereg.json` | SHA-256 and a copy of the frozen fields at init time. |
| `amendments.json` | Numbered changes (A1, A2) with reason and whether results already existed. |
| `evidence.json` | Entries E1, E2: experiment, job id, commit, files, metrics, time. |

## Rules the code enforces

- `init` refuses to overwrite an existing report.
- Claim, stages, metric, pass/fail rule, falsifier and cost are frozen. They change only through
  `amend`, which needs a reason and flags changes made after results exist. `verify` detects silent edits.
- `DONE` needs metrics and a verdict (`supported`, `refuted`, `inconclusive`).
- A narrative may only contain numbers that appear in the recorded metrics, the rule, the cost, the stage
  text, the job id or the commit. Otherwise nothing is written.
- A pending experiment keeps its marker until it has evidence.

The report text itself needs no model call. Only the optional per-result narrative is written by a model.

## Paper-like reports (`--paper`, `agsci report write`)

`init` without `--paper` gives a plan with tables. With `--paper` it lays out a full paper skeleton and `write` generates its prose.

```bash
agsci report init <propose run> --out report --title "..." --paper \
  [--method-file method.md] [--task-notes notes.md] [--spec outline.json] [--corpus-dir DIR]
agsci report write report [--only introduction method] --agent codex --model <m> [--review --review-agent <other>]
```

**Outline.** `spec.json` (copied into the report dir; start from `src/living_report/spec.py`) lists sections. A `generated` section has
`id, title, min_words, purpose, required[], inputs[]`; a `block` section is filled by code (`progress, experiments, prereg, amendments,
results, risks, evidence`). Edit it to change depth, order or required content. Inputs a section may read: `goal, gaps, proposals,
method_text, task_notes, corpus, experiments, evidence, previous`.

**Control.**
- Your material comes first: `--method-file` text is the only source for preliminaries and derivations. Without it the writer must write
  `**PENDING (derivation)**`, not invent mathematics.
- One bounded model call per generated section, then validation: at least 70% of `min_words`, no `#`/`##` headings, citations only
  corpus ids, every number present in the section's inputs (corpus ids, gap/experiment ids, counting numbers 0 to 10 and years are exempt),
  and `covers` must list every required element. A rejected section is retried once with the reason; two failures stop the run and leave
  the report unchanged.
- Steps are cached by input hash, so rerunning writes only sections whose inputs changed. `--only` rewrites chosen sections.
- `--review` runs one review of the whole draft against the outline and writes `REVIEW.md` and `review.json` (verdict plus issues). Use
  `--review-agent` for a different model family than the writer. Reviews are advisory; nothing is rewritten automatically.
- Results still update through `agsci report result` / `workflow sync`; those touch only result blocks, never the written prose.

Limits: `covers` is self-reported, so the review pass and your reading are the real check on depth. Section prose is not re-generated when
results arrive, so rerun `write --only discussion conclusion` after major results.

## Creating a report from an idea (`agsci report create`)

```bash
agsci report create --idea "..." (or --idea-file f.md) --out DIR --title "..." \
  [--source folder:/papers --source 'arxiv:diffusion policy|max=20' | --corpus-dir CORPUS] [--lit-review review.md] \
  [--method-file my_method.md] [--task-notes notes.md] [--gaps gaps.json] \
  --agent codex --model <m> [--review-agent <other family>] [--no-write]
```

Chain (each model step is cached, so a failed run resumes): literature corpus → gaps (each must cite corpus ids) → **derivation**
(setting, notation, assumptions, claims with proofs, algorithm) → independent derivation review → numeric checks → **experiment
design** (every unproven claim needs an experiment with a numeric threshold, a falsifier, seeds and GPU-hours) → preregistered report
→ written sections → review. Output: `DIR/report/REPORT.md` plus `derivation.json`, `derivation.md`, `REVIEW.md`.

How derivations are kept honest:
- Each claim is `derived` (at least two proof steps), `assumed`, or `conjectured` (no proof steps), and names a failure case.
- A claim may carry numpy-only check code that prints `{"passed": bool}`. It runs in a throwaway directory with a clean environment and a
  60 s limit; code that imports os, sys, subprocess, socket, opens files or uses eval/exec is rejected.
- Final status: `verified` (a check passed; not a proof), `derived_unchecked`, `conjecture`, `assumed`, `failed_check`, or `disputed`
  (the independent review marked it major). Checks and the review can only lower a status; a conjecture is never raised.
- The status badge is printed beside every claim, in the report's Appendix A, and the writer is told to call a claim proved only if
  its badge allows it.
- Your own `--method-file` goes into the derivation stage as material, so it is structured and checked too. The design stage must give
  an experiment for every claim that is not verified or assumed.

Limits: a passing numeric check on a small instance is evidence, not a proof, and the reviewer is another model. Treat `derived_unchecked`
and `verified` claims as proposals until a human has read the proof.
