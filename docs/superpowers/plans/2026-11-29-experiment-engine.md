# Experiment engine upgrade: large codebases, git lineage, Slurm jobs, unattended long runs

Status: in progress. Done so far (uncommitted, offline tests only): Phase 0.5 living report (`src/living_report`, `agsci report`, `docs/living_report.md`) and the core of Phase 3 (`src/experiment_jobs`: registry, sbatch client, poller, retry, failure classes, capped packets, `docs/experiment_jobs.md`). Also done: `slurm-batch` evaluator launcher (`harness_eval` -> `experiment_jobs.evaluation`) and `living_report.sink.ReportSink`. Also done: `agsci workflow` runner and `workflow sync` (`src/workflow`, `docs/workflow.md`); fork-shock task for the Commit to Noise project. Not started: lineage, staged evaluation, wiring the controller into the campaign loop and agent wake-up, resume contract, debug cycle, campaign report. Assumptions marked **[verify]** come from
a skim of the code and must be confirmed in Phase 0.

## Goal

Let `agsci investigate` / `agsci run` do research on a real, multi-file codebase (for example the
Commit to Noise bundle) and:

1. test several ideas against the same codebase, tracked with git;
2. submit work to Slurm, track the jobs, and read results when they finish, without being reminded;
3. survive runs that take hours or days (checkpoint, resume, requeue);
4. debug failures on its own, within a budget;
5. write a report whose numbers trace to recorded jobs and commits.

## What exists today (skimmed)

- Candidates are directories `program_N`, cloned from the previous one (`program_clone.py`); the
  layout is described by `program_spec.toml` (code root, entrypoint, copy rules).
- The evaluator is one fixed run per candidate (`evaluate.py`, `capture.py`). The harness can
  evaluate in a sealed way (`harness_eval.py`, `harness_incumbent.py`).
- Slurm support is in `evaluator_launcher.py`: one blocking `srun` per evaluation (`slurm-job`,
  `slurm-alloc`, `auto`). There is no `sbatch`, no job registry, no polling.
- Limits: `run_timeout_seconds` 21600, `harness_evaluation_timeout_seconds` 7200, and a 2 hour cap
  on one agent shell command (`run.sh`). The agent process cannot wait for a day-long job.
- `checkpoint_git.py` is a private git store for run checkpoints, not for candidate lineage.
- GPU leases and runtime journals exist (`gpu_lease_*`, `gpu_runtime_*`).
- This host has `sbatch`, `squeue`, `sacct`, `scontrol`; partitions `gpu` (A100) and `gpu-large`
  (H100/H200). Two interactive jobs are running under this user; do not disturb them.

## Gaps

| Need | Gap |
|---|---|
| Large codebase | Each candidate is a full copy; no diff, no parent, no merge or revert. The editable surface is all of `src/`. |
| Many ideas, one codebase | No shared base commit, no per-idea branch, no lineage record. |
| Slurm | Evaluation blocks the harness for its whole duration; no async submit, no tracking, no recovery after the harness restarts. |
| No reminders | Nothing wakes the agent when a job finishes; it must wait inside a turn. |
| Long runs | No checkpoint/resume contract, no heartbeat, no partial score, no requeue. |
| Debugging | No failure classification; infrastructure failures and code bugs look the same. |
| Report | Reports are paper-oriented; no deterministic campaign report from job and commit records. |

## Phase 0 findings (checked in code, 2026-11-29)

- The campaign is a cycle loop in `campaign_loop.run_cycles_and_finalize`: per cycle, idea generation,
  then `run_single_attempt_fn` (the agent works, up to `max_program_evals_per_attempt` evaluations),
  then harness evaluation. Everything is injected as callables, so a controller can be added without
  rewriting the loop.
- `planned_launch` has exactly one caller, `harness_eval._run_direct_evaluation`, and it blocks until the
  evaluation ends or times out. This is the only place that needs an async variant.
- `run_checkpoint.py` snapshots the run directory into a sidecar git repo. It is non-gating and
  explicitly does not restore or branch. It is a backup, not candidate lineage, so lineage must be new.
- Not yet read: `program_clone.py` internals, `evaluate_program.py` (agent-triggered evaluation), and
  how `run.sh` ends an attempt. These decide the Phase 1 and Phase 4 details.

## Token budget rules

The agent is the expensive part, so the engine is deterministic Python wherever possible.

1. Polling, state mapping, retry of infrastructure failures, and report assembly make **no model calls**.
2. An agent turn starts only at a decision point: a stage result, a code failure, or a debug request.
3. Result packets are capped (log tail lines, diff size, metric table rows); full logs stay on disk.
4. Cheap stages run first, so most bad candidates cost one short turn, not a full run.
5. The report narrative is one bounded call over the registry summary, not a re-read of the run.
6. Per-campaign token and GPU-hour ceilings are enforced by the controller, with a hard stop.
7. The existing `token_usage` ledger (research discovery) is reused to record estimates per stage.

## Design

### A. Git lineage (new `src/investigation/lineage/`)

- A task repo (`<results>/repo`, a normal git repo) is seeded from the task's base program.
- One **idea = one branch** `idea/<idea_id>` from the baseline commit. One **candidate = one commit**
  on that branch. Candidates still materialize as `program_N` directories (export of the commit) so
  existing evaluators and `program_spec.toml` keep working.
- `lineage.jsonl` records per candidate: commit, parent, idea id, patch stats, files touched,
  stage reached, score, job ids. This is the single source for reports and for parent-aware prompts.
- Operations the harness exposes to agents: `diff-vs-parent`, `revert <commit>`, `merge <a> <b>`
  (only when the file sets are disjoint, otherwise report the conflict), `tag-incumbent`.
- Edit scope is enforced by the harness (allowed paths from the task contract), not by the prompt.
  Frozen files and an interface-test list are checked before any job is submitted.

### B. Staged evaluation (extend the evaluator contract)

`evaluate.py` may declare stages, each with a cost estimate and a cutoff:
`static` (lint, import) → `unit` → `smoke` (seconds-minutes) → `short` (a truncated run) → `full`.
The harness stops at the first failed stage and records the stage reached. Only candidates that pass a
stage pay for the next. Existing single-stage tasks are a one-stage ladder (no behavior change).

### C. Slurm job manager (new `src/investigation/jobs/`)

- `JobRegistry` (SQLite under the results dir): job id, candidate commit, stage, partition,
  resources, submit time, state, attempts, log paths, result path. Survives harness restarts.
- `submit`: snapshot the candidate commit into an immutable directory, write an `sbatch` script
  (environment, resources, `--requeue`, `--signal` for preemption warning, output paths) and submit.
  Later edits to the branch cannot change a running job.
- `poll`: `squeue`/`sacct`/`scontrol` mapped to states
  `queued, running, completed, failed, timeout, oom, cancelled, node_fail, preempted`.
- Dependency chains for stages (`--dependency=afterok`), concurrency and GPU caps, and a deny-list
  so jobs that must not be disturbed (the user's interactive jobs) are never touched.
- Keep the existing `evaluator_launcher` modes as `blocking` mode; `async` is the new default for
  stages marked long.
- A fake `sbatch`/`squeue`/`sacct` shim in tests so everything is verified offline.

### D. Unattended operation (controller loop)

The agent turn ends after submitting jobs. A persistent controller (in the campaign loop) polls the
registry. When a job finishes it starts a new agent turn with a **result packet**: parent diff, metric
deltas against the parent, log tails, `sacct` summary, and the stage reached. The agent decides the
next step (promote, debug, revise, stop). No human reminder is needed. Optional notification hook
(file, command, or email) fires on campaign completion or on a stop condition. The controller state is
on disk, so restarting `agsci` resumes watching existing jobs.

### E. Long runs

- Task contract gains a runtime block: `checkpoint_dir` and `AGSCI_RESUME=1` convention, a heartbeat
  file with step count and the latest metric, and a requested walltime per stage.
- On timeout, preemption, or node failure the controller requeues from the last checkpoint, up to a
  retry limit; infrastructure failures are retried without an agent turn.
- Partial-curve scoring: a stage can be scored from a heartbeat metric so a poor run is stopped early
  (kill rule declared in the task, not invented by the agent).

### F. Failure triage and debugging

- Classifier: import/syntax error, test failure, NaN/divergence, OOM, timeout, node failure, wrong
  environment, evaluator error. Infrastructure classes auto-retry; code classes go to a **debug cycle**.
- Debug cycle is bounded (default 3 attempts per candidate): the agent gets the failing stage's logs,
  the diff vs parent, and the last passing stage; it must reproduce on the cheapest stage (`smoke`)
  before a larger job is resubmitted. Each debug attempt is its own lineage commit with a link to the
  failed job.
- A candidate that exhausts its debug budget is marked `abandoned` with the reason, and the report
  keeps it.

### G. Report

- Deterministic campaign report built from `lineage.jsonl` and the job registry: idea tree, per-candidate
  table (commit, stage reached, score, GPU-hours, job ids), failures by class, debug history, and the
  incumbent with its provenance.
- An agent-written narrative is checked against the registry: every number must match a recorded
  value or the report fails validation (reuse the existing claim-grounding approach in the paper
  skills).
- Report states the evaluation independence and scope honestly (single seed, pilot, proxy metric).

### I. Living research report (written before the first job, updated as results arrive)

Model: `project/diffusion_policy_girsanov/commit-to-noise.md`. That file has an abstract, a
"research objective and progress" section, method, experiments, a conclusion, derivation appendices,
an evidence appendix with source ids, and **PENDING** markers where a result does not exist yet.

- **Created before any experiment** (`agsci report init`) from the selected proposal, the gap record,
  the literature corpus, and the codebase scan. Sections: problem and gaps; method (from the
  proposal, with the user's own derivations pasted in when supplied); related work (corpus ids only);
  **required experiments** as a table (id, claim tested, stage ladder, metric, pass/fail threshold,
  falsifier, cost estimate, status); analysis plan; risks; evidence appendix.
- **Preregistration is part of it.** Thresholds and falsifiers are frozen at init and hashed. Later
  changes are numbered **Amendments** (A1, A2) with a reason, never silent edits. This reuses the
  existing `require_preregistration` setting.
- **Filled in over time** (`agsci report update`, called by the controller when a job or stage ends):
  - Deterministic part, no model call: the experiment table (status `PENDING → RUNNING → DONE /
    FAILED / ABANDONED`), numbers, job ids, commits, GPU-hours, and the evidence appendix entries
    (`[E1]`, `[E2]`, each pointing to a job record, commit and result file).
  - Narrative part, one bounded model call per finished experiment: a short "result and
    interpretation" paragraph written from the registry record. Every number in it must match the
    registry or the update is rejected.
  - Anything not yet measured stays **PENDING**; a claim cannot lose its marker without an evidence id.
- **Structure for safe updates:** each section and table sits between markers
  (`<!-- block:exp-E3 -->`), so updates replace one block and never rewrite the whole file. Every
  update is a commit in the task repo, so the report has its own history.
- **Human control:** the method section and thresholds are human-approved at init (one review point);
  after that the report updates without reminders.
- **Token cost:** init is one call per section at most (method, related work, experiment plan);
  updates are one short call per finished experiment; the table and evidence appendix cost nothing.

### H. Environment pinning

Task contract records a lockfile or image digest and the hardware class. The harness verifies it before
submit and stores it in the job record. A candidate that changes dependencies gets its own recorded
environment.

## Phases

| Phase | Work | Done when |
|---|---|---|
| 0 | Read `campaign_loop.py`, `program_clone.py`, `harness_eval.py`, `evaluator_launcher.py`, `run_checkpoint.py`; confirm every **[verify]** item; write the final spec. | Spec merged; assumptions list closed. |
| 1 | Lineage repo, idea branches, `program_N` export, `lineage.jsonl`, edit-scope enforcement. | Two ideas on one base produce two branches; diff, revert, merge work; tests pass. |
| 2 | Staged evaluator contract and stage records. | A single-stage task is unchanged; a three-stage task stops at the failed stage. |
| 3 | Job registry, `sbatch` submit, polling, fake Slurm shim, caps and deny-list. | Offline tests cover every state; one real tiny job runs on `gpu`. |
| 4 | Controller loop and result packets; restart recovery. | A campaign survives killing and restarting `agsci` while a job runs, and an agent turn starts when the job ends. |
| 5 | Checkpoint/resume contract, requeue, partial scoring. | A job killed mid-run resumes and finishes; an early-stop rule fires. |
| 6 | Failure classifier and debug cycle. | An injected OOM and an injected import bug are each handled by the intended path. |
| 0.5 | Living report: `report init` from a proposal run, block markers, preregistration hash, amendments; `report update` for the experiment table (deterministic part first). Can start now, before Slurm work. | Init produces a report with every required experiment `PENDING`; a fake result flips one row and adds an evidence entry. |
| 7 | Campaign report and grounding check. | Report numbers all match the registry; a tampered number fails. |
| 8 | Pilot on the Commit to Noise CPU toy task (fork shock comparison), then one JAX smoke stage. | Two ideas run end to end unattended with a report. |

Phases 1–2 are the highest value per change. Phases 3–5 are the largest. Phase 8 is the acceptance test.

## Risks and open questions

- Agent CLIs (Claude, Codex, Antigravity) have usage limits; the controller must tolerate a refused
  turn and retry later, not mark the candidate failed. This session hit those limits repeatedly.
- Result packets must not grow without bound; cap log tails and diffs.
- Merging two ideas that touch the same module will conflict; the harness reports it, the agent does
  not resolve it silently.
- Preemption and walltime policy differ by partition; defaults need confirming with the cluster rules.
- Cost control: GPU-hour and agent-token budgets per campaign, with a hard stop.
- Open: which results directory holds the task repo, and whether candidates should be pushed to a
  remote for backup.
- Open: how much of this applies to container mode versus native mode; the plan targets native Slurm
  first because that is what the host provides.
