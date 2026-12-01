"""Fill the living report from investigation or runner results, deterministically.

Attempts are matched to experiments either explicitly via `experiment_id` (when a task targets a single
preregistered experiment) or by `idea_id == proposal_id`. The verdict comes from a declared rule:
above `baseline + margin` is `supported`, at or below `baseline - margin` is `refuted`, anything between
is `inconclusive` (flipped when `higher_is_better=False`).
"""
import json
import math
from pathlib import Path

from src.living_report import paper, report
from .results import collect_attempts

DEFAULT_REFRESH_SECTIONS = ('discussion', 'conclusion', 'abstract')


def verdict_for(score, baseline, margin, *, higher_is_better=True):
    if higher_is_better:
        if score > baseline + margin:
            return 'supported'
        if score <= baseline - margin:
            return 'refuted'
        return 'inconclusive'
    if score < baseline - margin:
        return 'supported'
    if score >= baseline + margin:
        return 'refuted'
    return 'inconclusive'


def _numeric_metrics(raw):
    return {k: v for k, v in raw.items()
            if k != 'combined_score' and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}


def sync_report(report_dir, investigation_dir, *, baseline, margin, experiment_id=None, higher_is_better=True, commit=''):
    """Record each finished attempt once. Returns (recorded experiment ids, unmatched attempt ids)."""
    report_dir = Path(report_dir)
    all_exps = json.loads((report_dir / report.EXPERIMENTS).read_text())
    by_proposal = {e['proposal_id']: e for e in all_exps}
    by_id = {e['id']: e for e in all_exps}
    if experiment_id is not None and experiment_id not in by_id:
        raise KeyError(f'unknown experiment {experiment_id!r}')
    evidence = json.loads((report_dir / report.EVIDENCE).read_text())
    seen = {(v['experiment'], v['job_id']) for v in evidence}
    recorded, unmatched = [], []
    attempts = collect_attempts(investigation_dir)
    if experiment_id is not None:
        # When an investigation targets one experiment, pick the best unseen attempt (or latest failed attempt)
        # so the report records the strongest measured outcome for this run rather than overwriting with a worse one.
        unseen = [a for a in attempts if (experiment_id, a['attempt_id']) not in seen]
        if not unseen:
            return [], []
        scored = [a for a in unseen if a['best'] is not None]
        if scored:
            chosen = max(scored, key=lambda a: a['best']['score'] if higher_is_better else -a['best']['score'])
        else:
            chosen = unseen[-1]
        attempts_to_record = [(by_id[experiment_id], chosen)]
    else:
        attempts_to_record = []
        for attempt in attempts:
            entry = by_proposal.get(attempt['idea_id'])
            if entry is None:
                unmatched.append(attempt['attempt_id'])
                continue
            if (entry['id'], attempt['attempt_id']) in seen:
                continue
            attempts_to_record.append((entry, attempt))

    for entry, attempt in attempts_to_record:
        best = attempt['best']
        common = dict(job_id=attempt['attempt_id'], commit=commit)
        if best is None:
            report.record_result(report_dir, entry['id'], 'FAILED', metrics={'attempt_status': attempt['status']},
                                 files=[attempt['wrapper_log']] if attempt['wrapper_log'] else [], **common)
        else:
            metrics = {'combined_score': best['score'], 'baseline': baseline, 'margin': margin,
                       'program': best['program']}
            metrics.update(_numeric_metrics(best['metrics']))
            report.record_result(report_dir, entry['id'], 'DONE', metrics=metrics, files=[best['metrics_path']],
                                 verdict=verdict_for(best['score'], baseline, margin, higher_is_better=higher_is_better),
                                 **common)
        recorded.append(entry['id'])
    return recorded, unmatched


def sync_metrics_file(report_dir, experiment_id, metrics_path, *, baseline, margin, job_id='', commit='',
                      higher_is_better=True, correct_path=None):
    """Record a direct runner's metrics.json (and optional correct.json) into the living report."""
    report_dir = Path(report_dir)
    metrics_path = Path(metrics_path)
    evidence = json.loads((report_dir / report.EVIDENCE).read_text())
    if job_id and any(v['experiment'] == experiment_id and v['job_id'] == job_id for v in evidence):
        return None
    raw = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    correct = True
    if correct_path is not None and Path(correct_path).exists():
        correct = bool(json.loads(Path(correct_path).read_text()).get('correct', False))
    score = raw.get('combined_score')
    valid_score = isinstance(score, (int, float)) and not isinstance(score, bool) and math.isfinite(score)
    if not correct or not valid_score:
        fail_metrics = {'correct': correct}
        if 'error' in raw:
            fail_metrics['error'] = str(raw['error'])[:300]
        return report.record_result(report_dir, experiment_id, 'FAILED', metrics=fail_metrics,
                                    job_id=job_id, commit=commit, files=[str(metrics_path)])
    metrics = {'combined_score': float(score), 'baseline': baseline, 'margin': margin}
    metrics.update(_numeric_metrics(raw))
    verdict = verdict_for(float(score), baseline, margin, higher_is_better=higher_is_better)
    return report.record_result(report_dir, experiment_id, 'DONE', metrics=metrics, job_id=job_id, commit=commit,
                                files=[str(metrics_path)], verdict=verdict)


def refresh_report_prose(report_dir, *, sections=DEFAULT_REFRESH_SECTIONS, agent='codex', model=None,
                         reasoning_effort=None, polish=False, steps=None):
    """Rewrite evidence-dependent paper sections after new results land. No-op for non-paper reports."""
    report_dir = Path(report_dir)
    if not ((report_dir / paper.SPEC_FILE).exists() and (report_dir / paper.CONTEXT).exists()):
        return {}
    if steps is None:
        from src.ideation.role_runner import RoleAgent
        from src.research_discovery.artifacts import Steps
        runner = RoleAgent(agent=agent, model=model, reasoning_effort=reasoning_effort)
        steps = Steps(report_dir / 'steps', runner)
    return paper.write_sections(report_dir, steps, only=list(sections), polish=polish, outline=False)
