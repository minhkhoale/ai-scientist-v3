"""A research report written before the first experiment and filled in as results arrive."""
import copy
import json
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from . import experiments as exp
from .blocks import block, read_block, replace_block

REPORT, EXPERIMENTS, EVIDENCE = 'REPORT.md', 'experiments.json', 'evidence.json'
PREREG, AMENDMENTS = 'prereg.json', 'amendments.json'
FINISHED = ('DONE', 'FAILED', 'ABANDONED')


def _read(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def _write(path, data):
    _atomic_write(path, (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode())


def _cell(value):
    return ' '.join(str(value).split()).replace('|', '\\|') or '-'


def _table(header, rows):
    lines = ['| ' + ' | '.join(header) + ' |', '|' + '---|' * len(header)]
    return '\n'.join(lines + ['| ' + ' | '.join(_cell(c) for c in row) + ' |' for row in rows])


def _state(out):
    return (_read(out / EXPERIMENTS, []), _read(out / EVIDENCE, []), _read(out / AMENDMENTS, []))


def _status_cell(e):
    text = f"**{e['status']}**" if e['status'] == 'PENDING' else e['status']
    return text + (f" ({e['verdict']})" if e['verdict'] else '')


def _render_experiments(experiments):
    return _table(['ID', 'Claim tested', 'Stages', 'Metric', 'Pass / fail rule', 'Falsifier', 'GPU-h', 'Status', 'Evidence'],
                  [[e['id'], e['claim'], e['stages'], e['metric'], e['threshold'], e['falsifier'], e['cost_gpu_hours'],
                    _status_cell(e), ', '.join(f'[{i}]' for i in e['evidence'])] for e in experiments])


def _render_progress(experiments, evidence):
    counts = {s: sum(e['status'] == s for e in experiments) for s in exp.STATUSES}
    done = counts['DONE']
    line = '; '.join(f'{n} {s.lower()}' for s, n in counts.items() if n)
    pending = [e['id'] for e in experiments if e['status'] == 'PENDING']
    return (f'{done} of {len(experiments)} required experiments are done ({line}). {len(evidence)} evidence entries.'
            + (f' Still **PENDING**: {", ".join(pending)}.' if pending else ' No experiment is pending.'))


def _render_result(e, evidence, narrative=''):
    if e['status'] == 'PENDING':
        return f"**{e['id']} {e['title']}**: **PENDING**. Nothing has been measured."
    entries = [v for v in evidence if v['id'] in e['evidence']]
    lines = [f"**{e['id']} {e['title']}**: {_status_cell(e)}."]
    for v in entries:
        lines.append(f"Evidence [{v['id']}]: job {v['job_id'] or '-'}, commit {v['commit'] or '-'}, recorded {v['recorded']}.")
        if v['metrics']:
            lines += ['', _table(['Metric', 'Value'], [[k, val] for k, val in v['metrics'].items()]), '']
    if narrative:
        lines.append(narrative.strip())
    return '\n'.join(lines)


def _render_evidence(evidence):
    if not evidence:
        return 'No evidence recorded yet.'
    return _table(['ID', 'Experiment', 'Job', 'Commit', 'Files', 'Recorded'],
                  [[v['id'], v['experiment'], v['job_id'], v['commit'], ', '.join(v['files']), v['recorded']] for v in evidence])


def _render_amendments(amendments):
    if not amendments:
        return 'No amendments. All thresholds and falsifiers are as preregistered.'
    return _table(['ID', 'Experiment', 'Field', 'Old', 'New', 'Reason', 'After results'],
                  [[a['id'], a['experiment'], a['field'], a['old'], a['new'], a['reason'], 'yes' if a['after_results'] else 'no']
                   for a in amendments])


def _render_gaps(gaps):
    return '\n'.join(f"- **{g['id']}**: {' '.join(str(g.get('statement', g)).split())}" for g in gaps) or 'No gap record supplied.'


def _render_method(proposals, method_text):
    if method_text:
        return method_text.strip()
    return '\n\n'.join(f"### {r['bundle']['title']} ({r['id']})\n\n{r['bundle']['statement']}\n\n**Mechanism.** {r['bundle']['mechanism']}"
                       for r in proposals)


def init_report(out, *, title, goal, proposals, gaps=(), method_text='', related=(), risks=()):
    """Write the report with every experiment PENDING and freeze the preregistration. Refuses to overwrite."""
    out = Path(out)
    if (out / REPORT).exists():
        raise FileExistsError(f'{out / REPORT} exists; use update commands, not init')
    if not proposals:
        raise ValueError('at least one proposal is required')
    out.mkdir(parents=True, exist_ok=True)
    experiments = [exp.experiment_from_proposal(i, row) for i, row in enumerate(proposals, 1)]
    prereg = {'hash': exp.prereg_hash(experiments), 'frozen_at': exp.now(), 'frozen': exp.frozen_view(experiments)}
    results = '\n\n'.join(block(f"result-{e['id']}", _render_result(e, [])) for e in experiments)
    risk_lines = '\n'.join(f'- {" ".join(str(r).split())}' for r in risks) or 'None recorded.'
    related_lines = '\n'.join(f'- {item}' for item in related) or 'No literature corpus supplied.'
    text = f"""# {title}

## Research objective and progress

{block('progress', _render_progress(experiments, []))}

## 1. What we are solving

{block('objective', goal)}

### Research gaps

{block('gaps', _render_gaps(gaps))}

## 2. Method

{block('method', _render_method(proposals, method_text))}

## 3. Related work

{block('related', related_lines)}

## 4. Required experiments

{block('experiments', _render_experiments(experiments))}

### Preregistration

{block('prereg', f"Thresholds, metrics and falsifiers were frozen at {prereg['frozen_at']}. SHA-256 `{prereg['hash']}`. Later changes are numbered amendments.")}

### Amendments

{block('amendments', _render_amendments([]))}

## 5. Results

{results}

## 6. Risks

{block('risks', risk_lines)}

## Appendix A. Evidence and provenance

{block('evidence', _render_evidence([]))}
"""
    _write(out / EXPERIMENTS, experiments)
    _write(out / EVIDENCE, [])
    _write(out / AMENDMENTS, [])
    _write(out / PREREG, prereg)
    _atomic_write(out / REPORT, text.encode())
    return out / REPORT


def _save(out, experiments, evidence, amendments):
    _write(out / EXPERIMENTS, experiments)
    _write(out / EVIDENCE, evidence)
    _write(out / AMENDMENTS, amendments)
    text = (out / REPORT).read_text()
    text = replace_block(text, 'progress', _render_progress(experiments, evidence))
    text = replace_block(text, 'experiments', _render_experiments(experiments))
    text = replace_block(text, 'amendments', _render_amendments(amendments))
    text = replace_block(text, 'evidence', _render_evidence(evidence))
    return text


def _find(experiments, exp_id):
    for e in experiments:
        if e['id'] == exp_id:
            return e
    raise KeyError(f'unknown experiment {exp_id!r}')


def set_status(out, exp_id, status):
    """Move an experiment to RUNNING (or back to PENDING). Finished states need record_result."""
    out = Path(out)
    if status not in ('PENDING', 'RUNNING'):
        raise ValueError('use record_result for DONE, FAILED or ABANDONED')
    experiments, evidence, amendments = _state(out)
    entry = _find(experiments, exp_id)
    entry['status'], entry['updated'] = status, exp.now()
    text = _save(out, experiments, evidence, amendments)
    _atomic_write(out / REPORT, text.encode())


def record_result(out, exp_id, status, *, metrics=None, job_id='', commit='', files=(), verdict='', narrative=''):
    """Record a finished experiment with its evidence. Numbers in the narrative must come from the evidence."""
    out = Path(out)
    if status not in FINISHED:
        raise ValueError(f'status must be one of {FINISHED}')
    metrics = dict(metrics or {})
    if status == 'DONE' and (not metrics or verdict not in exp.VERDICTS):
        raise ValueError(f'DONE needs metrics and a verdict in {exp.VERDICTS}')
    experiments, evidence, amendments = _state(out)
    entry = _find(experiments, exp_id)
    allowed = [*metrics.values(), entry['threshold'], entry['cost_gpu_hours'], job_id, commit, entry['stages']]
    if narrative:
        exp.check_narrative(narrative, allowed)
    evidence_id = f'E{len(evidence) + 1}'
    evidence.append({'id': evidence_id, 'experiment': exp_id, 'job_id': job_id, 'commit': commit, 'files': list(files),
                     'metrics': metrics, 'recorded': exp.now()})
    entry.update(status=status, verdict=verdict if status == 'DONE' else '', updated=exp.now())
    entry['evidence'] = [*entry['evidence'], evidence_id]
    text = _save(out, experiments, evidence, amendments)
    text = replace_block(text, f'result-{exp_id}', _render_result(entry, evidence, narrative))
    _atomic_write(out / REPORT, text.encode())
    return evidence_id


def amend(out, exp_id, field, new, reason):
    """Change a frozen field as a numbered amendment. Changes after results exist are flagged."""
    out = Path(out)
    if field not in exp.FROZEN:
        raise ValueError(f'only frozen fields can be amended: {exp.FROZEN}')
    if not reason.strip():
        raise ValueError('an amendment needs a reason')
    experiments, evidence, amendments = _state(out)
    entry = _find(experiments, exp_id)
    amendments.append({'id': f'A{len(amendments) + 1}', 'experiment': exp_id, 'field': field, 'old': entry[field],
                       'new': str(new), 'reason': reason.strip(), 'at': exp.now(),
                       'after_results': bool(entry['evidence'])})
    entry[field], entry['updated'] = str(new), exp.now()
    text = _save(out, experiments, evidence, amendments)
    _atomic_write(out / REPORT, text.encode())
    return amendments[-1]['id']


def verify(out):
    """Problems found: frozen fields that differ from the preregistration plus its amendments."""
    out = Path(out)
    experiments, _, amendments = _state(out)
    expected = copy.deepcopy(_read(out / PREREG, {}).get('frozen', []))
    by_id = {row['id']: row for row in expected}
    for a in amendments:
        by_id[a['experiment']][a['field']] = a['new']
    problems = []
    actual = {row['id']: row for row in exp.frozen_view(experiments)}
    for exp_id, row in by_id.items():
        for field in exp.FROZEN:
            if actual.get(exp_id, {}).get(field) != row[field]:
                problems.append(f'{exp_id}.{field} differs from preregistration plus amendments')
    text = (out / REPORT).read_text()
    for e in experiments:
        if e['status'] == 'PENDING' and '**PENDING**' not in read_block(text, f"result-{e['id']}"):
            problems.append(f"{e['id']} is PENDING but its result block lost the marker")
        if e['status'] == 'DONE' and not e['evidence']:
            problems.append(f"{e['id']} is DONE without evidence")
    return problems
