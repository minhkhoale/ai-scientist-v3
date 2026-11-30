You are designing the experiments for a derived method. Each experiment tests a claim and must be able to fail.

## Idea
{idea}

## Gaps
{gaps}

## Derivation (each claim shows how far it is established)
{derivation}

## Task notes (baseline, metric, budget; may be None)
{task_notes}

## Rules
- Every claim that is a conjecture, failed a check, is disputed, or is derived but unchecked needs at least one experiment, named by `claim_id`.
- For each experiment give: the question, the baseline it is compared to, the stages in order from cheapest to most expensive, the metric,
  a pass/fail threshold that contains a number and says what counts as supported, a falsifier (the result that would refute the claim),
  the analysis to run (including seeds and how uncertainty is reported), GPU-hours and the number of seeds.
- A wide interval or too few seeds is inconclusive, not a refutation. Say so in the analysis.
- Name the main confounds and risks. Do not promise results.

Return one JSON object: {{"experiments": [{{"claim_id": str, "title": str, "question": str, "baseline": str, "stages": str, "metric": str,
 "threshold": str, "falsifier": str, "analysis": str, "gpu_hours": number, "seeds": int, "confounds": [str]}}], "risks": [str]}}
