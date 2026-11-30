# Research workflow runner

`agsci workflow` chains the stages of a study and resumes after any stop. It makes no model calls itself; each stage is a command.

```bash
agsci workflow run workflow.json [--only stage ...] [--force stage ...] [--stop-after stage]
agsci workflow status workflow.json
agsci workflow approve workflow.json <stage>
agsci workflow sync <report dir> <results root or investigation dir> --baseline 32.2 [--margin 8]
```

`workflow.json`: `{"name", "root", "stages": [{"name", "command": [...], "cwd", "env", "approval", "done_if_exists"}]}`.
`{root}` and `{python}` are replaced in commands and env values. State is in `<root>/workflow_state.json`, logs in `<root>/logs/`.

- A stage whose `done_if_exists` path exists is marked done without running (so an earlier run is reused).
- A stage with `"approval": true` stops the run (exit 3) until `agsci workflow approve`. Use it for the one human review of the
  method and thresholds, and again before spending agent or cluster budget.
- A failed stage stops the run (exit 1); the next `run` retries from that stage.

## Typical stages
`ideate` (`agsci propose run`) → `report` (`agsci report init`) → `baseline` (task check) → `approve-plan` → `investigate`
(`agsci run <task>`, with `AGSCI_EVAL_LAUNCHER=slurm-batch`) → `sync`.

## Sync rule
`sync` matches each attempt to a report experiment by `idea_id == proposal_id`, reads the best correct program's `metrics.json`, and records
DONE with evidence. The verdict is a stated rule: above `baseline + margin` is `supported`, at or below `baseline - margin` is `refuted`,
otherwise `inconclusive`. A failed attempt is recorded as FAILED. Attempts that match no experiment are counted and left alone.
Each attempt is recorded once.
