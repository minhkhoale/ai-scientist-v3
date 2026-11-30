"""Fill the living report from investigation results, deterministically.

Attempts are matched to experiments by `idea_id == proposal_id`. The verdict comes from a rule you state: a score
above `baseline + margin` is `supported`, at or below `baseline - margin` is `refuted`, anything between is
`inconclusive`. Attempts that match no experiment are listed and left alone.
"""
import json
from pathlib import Path

from src.living_report import report
from .results import collect_attempts


def verdict_for(score, baseline, margin):
    if score > baseline + margin:
        return 'supported'
    if score <= baseline - margin:
        return 'refuted'
    return 'inconclusive'


def sync_report(report_dir, investigation_dir, *, baseline, margin):
    """Record each finished attempt once. Returns (recorded experiment ids, unmatched attempt ids)."""
    report_dir = Path(report_dir)
    experiments = {e['proposal_id']: e for e in json.loads((report_dir / report.EXPERIMENTS).read_text())}
    evidence = json.loads((report_dir / report.EVIDENCE).read_text())
    seen = {(v['experiment'], v['job_id']) for v in evidence}
    recorded, unmatched = [], []
    for attempt in collect_attempts(investigation_dir):
        entry = experiments.get(attempt['idea_id'])
        if entry is None:
            unmatched.append(attempt['attempt_id'])
            continue
        if (entry['id'], attempt['attempt_id']) in seen:
            continue
        best = attempt['best']
        common = dict(job_id=attempt['attempt_id'], commit='')
        if best is None:
            report.record_result(report_dir, entry['id'], 'FAILED', metrics={'attempt_status': attempt['status']},
                                 files=[attempt['wrapper_log']] if attempt['wrapper_log'] else [], **common)
        else:
            metrics = {'combined_score': best['score'], 'baseline': baseline, 'margin': margin,
                       'program': best['program']}
            metrics.update({k: v for k, v in best['metrics'].items() if k != 'combined_score' and isinstance(v, (int, float))})
            report.record_result(report_dir, entry['id'], 'DONE', metrics=metrics, files=[best['metrics_path']],
                                 verdict=verdict_for(best['score'], baseline, margin), **common)
        recorded.append(entry['id'])
    return recorded, unmatched
