# Experiment jobs (Slurm)

`src/experiment_jobs` submits, tracks and recovers batch jobs without a model. Only a finished job that
needs a decision produces an agent request.

- `JobController.submit(spec, candidate=, commit_id=, stage=, repo=)` exports the commit to an immutable
  snapshot, writes an `sbatch` script (requeue, USR1 warning, `AGSCI_RESUME`, `AGSCI_CKPT_DIR`,
  `AGSCI_HEARTBEAT`), submits it and records it in `jobs.sqlite`. At most `Policy.max_running` jobs are active.
- `poll()` reads `sacct` then `squeue` for the registered jobs only, so no other job of the user is touched.
  It returns events. `needs_agent` is false for an automatic retry.
- Node failure and preemption are retried from the same snapshot with `AGSCI_RESUME=1` up to
  `Policy.max_attempts`. A timeout is retried the same way only when the spec has `resumable: true`.
- Everything else (success, code failure, exhausted retries) returns `needs_agent: true`. `packet(key)`
  gives a capped view: log tail, result excerpt, state, failure class, exit code, and the full log path.
- Failure classes: `infrastructure`, `oom`, `timeout`, `cancelled`, `import_error`, `numerical`,
  `test_failure`, `environment`, `unknown_error`.
- Tests use a fake `sbatch`/`sacct`/`squeue` runner; no cluster is needed.

## Wired into the harness

`AGSCI_EVAL_LAUNCHER=slurm-batch` makes `harness_eval` run each evaluation through `JobController`
(`experiment_jobs/evaluation.py`): submit with `sbatch`, poll without a model, retry node failures and
preemptions, cancel on timeout, copy the job log to `harness_evaluate_stdout.log`, and map the outcome to
the usual exit codes. If the harness restarts while the job runs, it reattaches to the job. Secret-looking
environment variables are never written into the batch script.

## Cluster notes (checked on the real cluster, 2026-11-29)

- Tested with two tiny CPU jobs on partition `gpu`: one succeeded (exit 0, log copied), one failed with
  exit 3 (reported as return code 3). `sbatch --parsable`, `sacct -X -P` and `squeue` parsing worked.
- The default QOS here is `interactive`, capped at 10 CPUs and 2 GPUs per user. With two interactive jobs
  running, a new job on that QOS stays pending (`QOSMaxCpuPerUserLimit`). Set `AGSCI_EVAL_SLURM_QOS=batch-short`
  (or `batch-long`) for batch evaluations.
- The jobs directory must be on a filesystem the compute nodes see. A job log under `/tmp` is written on the
  compute node and never reaches the login node; the harness then records "no job log was produced".

## Keeping the living report in step

`living_report.sink.ReportSink` can be passed to `JobController(on_submit=..., on_event=...)`. A job with
`experiment_id` in its spec sets that experiment RUNNING on submit. When the chain ends, a failed job is
recorded as FAILED evidence. A completed job is recorded as DONE only if its `result_path` JSON has
`metrics` and a `verdict` (`supported`, `refuted`, `inconclusive`); otherwise it stays RUNNING for the agent.

Not yet wired: the campaign loop does not submit its own multi-stage jobs, and no agent turn is started from
an event.
