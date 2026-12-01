"""Diagnose an experiment round and decide whether to accept, fix-and-rerun, amend, or stop."""
import hashlib
import json
import math
import re
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from src.living_report import experiments as exp
from src.living_report import report
from src.research_discovery.models import ValidationError
from .results import collect_attempts

ACTIONS = ('accept', 'retry_fix', 'amend_and_rerun', 'stop_refuted')
CATEGORIES = (
    'clean_pass',
    'infra_crash',
    'code_bug',
    'hyperparameter_instability',
    'metric_or_setup_mismatch',
    'hypothesis_falsified',
)
CONTINUE_MODES = ('best_program', 'seed')
PROMPTS = Path(__file__).parent / 'prompts'
MAX_LOG_TAIL_CHARS = 4000
_CRASH_PATTERNS = re.compile(
    r'Traceback \(most recent call last\)|OutOfMemoryError|CUDA error|XlaRuntimeError|ModuleNotFoundError|'
    r'FileNotFoundError|AssertionError|Killed|DUE TO TIME LIMIT|srun: error',
    re.I,
)
_NAN_PATTERN = re.compile(r'\b(?:nan|inf|-inf)\b', re.I)


def _tail(path, max_chars=MAX_LOG_TAIL_CHARS):
    p = Path(path)
    if not p.is_file():
        return ''
    text = p.read_text(errors='replace')
    return text[-max_chars:] if len(text) > max_chars else text


def _has_non_finite(mapping):
    for value in (mapping or {}).values():
        if isinstance(value, float) and not math.isfinite(value):
            return True
    return False


def collect_round_context(report_dir, experiment_id, *, investigation_dir=None, runner_log=None, metrics_path=None):
    """Gather deterministic facts, red flags, and log excerpts for one experiment round."""
    report_dir = Path(report_dir)
    experiments = json.loads((report_dir / report.EXPERIMENTS).read_text())
    evidence_all = json.loads((report_dir / report.EVIDENCE).read_text())
    entry = next((e for e in experiments if e['id'] == experiment_id), None)
    if entry is None:
        raise KeyError(f'unknown experiment {experiment_id!r}')
    exp_evidence = [v for v in evidence_all if v['experiment'] == experiment_id]
    latest_ev = exp_evidence[-1] if exp_evidence else None

    attempts = collect_attempts(investigation_dir) if investigation_dir and Path(investigation_dir).exists() else []
    log_excerpts = {}
    if runner_log and Path(runner_log).is_file():
        log_excerpts[str(runner_log)] = _tail(runner_log)
    for att in attempts[-2:]:
        wlog = att.get('wrapper_log')
        if wlog and Path(wlog).is_file():
            log_excerpts[wlog] = _tail(wlog)

    raw_metrics = {}
    if metrics_path and Path(metrics_path).is_file():
        try:
            raw_metrics = json.loads(Path(metrics_path).read_text())
        except ValueError:
            raw_metrics = {}

    red_flags = []
    if entry['status'] == 'FAILED':
        red_flags.append('experiment_status_failed')
    if latest_ev and _has_non_finite(latest_ev.get('metrics')):
        red_flags.append('non_finite_recorded_metrics')
    if raw_metrics and _has_non_finite(raw_metrics):
        red_flags.append('non_finite_runner_metrics')
    if attempts and all(a['best'] is None for a in attempts):
        red_flags.append('all_attempts_incorrect_or_failed')
    for log_name, excerpt in log_excerpts.items():
        if _CRASH_PATTERNS.search(excerpt):
            red_flags.append(f'crash_signature_in_{Path(log_name).name}')
        if _NAN_PATTERN.search(excerpt):
            red_flags.append(f'nan_or_inf_in_{Path(log_name).name}')

    return {
        'experiment': entry,
        'evidence_history': exp_evidence,
        'latest_evidence': latest_ev,
        'attempts': attempts[-5:],
        'raw_metrics': raw_metrics,
        'log_excerpts': log_excerpts,
        'red_flags': sorted(set(red_flags)),
    }


def validate_diagnosis(raw, *, status=''):
    """Validate structured diagnosis output against schema and scientific integrity rules."""
    if not isinstance(raw, dict):
        raise ValidationError('diagnosis must be a JSON object')
    action = raw.get('action')
    if action not in ACTIONS:
        raise ValidationError(f'action must be one of {ACTIONS}; got {action!r}')
    category = raw.get('category')
    if category not in CATEGORIES:
        raise ValidationError(f'category must be one of {CATEGORIES}; got {category!r}')
    if status == 'FAILED' and action in ('accept', 'stop_refuted'):
        raise ValidationError(f'FAILED experiment cannot be resolved with action={action!r}; use retry_fix or amend_and_rerun')
    root_cause = str(raw.get('root_cause', '')).strip()
    if not root_cause:
        raise ValidationError('root_cause must be a non-empty string')
    evidence_summary = str(raw.get('evidence_summary', '')).strip()
    raw_steps = raw.get('fix_instructions') or []
    if not isinstance(raw_steps, list):
        raise ValidationError('fix_instructions must be a list of strings')
    steps = [str(s).strip() for s in raw_steps if str(s).strip()]
    if action in ('retry_fix', 'amend_and_rerun') and not steps:
        raise ValidationError(f'action={action!r} requires at least one concrete fix instruction')
    raw_amendments = raw.get('amendments') or []
    if not isinstance(raw_amendments, list):
        raise ValidationError('amendments must be a list of objects')
    amendments = []
    for idx, item in enumerate(raw_amendments, 1):
        if not isinstance(item, dict):
            raise ValidationError(f'amendment {idx} must be an object')
        field = str(item.get('field', '')).strip()
        new = str(item.get('new', '')).strip()
        reason = str(item.get('reason', '')).strip()
        if field not in exp.FROZEN:
            raise ValidationError(f'amendment {idx} field {field!r} must be one of {exp.FROZEN}')
        if not new or not reason:
            raise ValidationError(f'amendment {idx} needs non-empty new value and reason')
        amendments.append({'field': field, 'new': new, 'reason': reason})
    if action == 'amend_and_rerun' and not amendments:
        raise ValidationError('action=amend_and_rerun requires at least one amendment')
    continue_from = str(raw.get('continue_from', 'best_program')).strip() or 'best_program'
    if continue_from not in CONTINUE_MODES:
        raise ValidationError(f'continue_from must be one of {CONTINUE_MODES}; got {continue_from!r}')
    return {
        'action': action,
        'category': category,
        'root_cause': root_cause,
        'evidence_summary': evidence_summary,
        'fix_instructions': steps,
        'amendments': amendments,
        'continue_from': continue_from,
    }


def _rule_based_diagnosis(ctx):
    """Deterministic fallback diagnosis when no LLM agent is configured or on clean passes."""
    entry = ctx['experiment']
    status = entry['status']
    verdict = entry.get('verdict', '')
    flags = ctx['red_flags']
    latest = ctx['latest_evidence'] or {}
    metrics_str = json.dumps(latest.get('metrics', {}), ensure_ascii=False)

    if status == 'DONE' and verdict == 'supported' and not flags:
        return validate_diagnosis({
            'action': 'accept',
            'category': 'clean_pass',
            'root_cause': 'Experiment completed cleanly and met its preregistered success criterion with no red flags.',
            'evidence_summary': f"{entry['id']} status={status}, verdict={verdict}, metrics={metrics_str}.",
            'fix_instructions': [],
            'amendments': [],
            'continue_from': 'best_program',
        }, status=status)

    if status == 'FAILED' or any(f.startswith('crash_signature') for f in flags):
        cat = 'infra_crash' if any(f.startswith('crash_signature') for f in flags) else 'code_bug'
        return validate_diagnosis({
            'action': 'retry_fix',
            'category': cat,
            'root_cause': f"Round failed with status={status} and red flags: {', '.join(flags) or 'none'}.",
            'evidence_summary': f"{entry['id']} status={status}, latest metrics={metrics_str}.",
            'fix_instructions': [
                'Inspect the latest runner/wrapper log traceback and fix the failing code path or environment setup.',
                'Re-run a fast smoke check to confirm finite metrics and exit code 0 before full evaluation.',
            ],
            'amendments': [],
            'continue_from': 'seed',
        }, status=status)

    if any('nan' in f or 'non_finite' in f for f in flags):
        return validate_diagnosis({
            'action': 'retry_fix',
            'category': 'hyperparameter_instability',
            'root_cause': f"Detected non-finite values during execution ({', '.join(flags)}).",
            'evidence_summary': f"{entry['id']} status={status}, verdict={verdict}, metrics={metrics_str}.",
            'fix_instructions': [
                'Tighten numerical stability guards (gradient/latent clipping, learning rate, or reward scaling).',
                'Verify zero NaN/Inf values on a short smoke check before full run.',
            ],
            'amendments': [],
            'continue_from': 'best_program',
        }, status=status)

    if status == 'DONE' and verdict == 'refuted' and not flags:
        return validate_diagnosis({
            'action': 'stop_refuted',
            'category': 'hypothesis_falsified',
            'root_cause': 'Experiment executed cleanly with no technical red flags and fell below the falsification threshold.',
            'evidence_summary': f"{entry['id']} status={status}, verdict={verdict}, metrics={metrics_str}.",
            'fix_instructions': [],
            'amendments': [],
            'continue_from': 'best_program',
        }, status=status)

    return validate_diagnosis({
        'action': 'retry_fix',
        'category': 'hyperparameter_instability',
        'root_cause': f"Experiment outcome was inconclusive (status={status}, verdict={verdict or 'none'}). "
                      f"Additional tuning or method refinement is needed to clear the threshold.",
        'evidence_summary': f"{entry['id']} status={status}, verdict={verdict}, metrics={metrics_str}.",
        'fix_instructions': [
            'Analyze the gap between measured metrics and the preregistered threshold.',
            'Refine the method implementation or hyperparameters from the current best program and re-evaluate.',
        ],
        'amendments': [],
        'continue_from': 'best_program',
    }, status=status)


def _render_diagnosis_md(experiment_id, diagnosis):
    lines = [
        f"# Diagnosis for {experiment_id}",
        '',
        f"- **Action:** `{diagnosis['action']}`",
        f"- **Category:** `{diagnosis['category']}`",
        f"- **Continue from:** `{diagnosis['continue_from']}`",
        '',
        '## Root Cause',
        diagnosis['root_cause'],
    ]
    if diagnosis['evidence_summary']:
        lines += ['', '## Evidence Summary', diagnosis['evidence_summary']]
    if diagnosis['fix_instructions']:
        lines += ['', '## Fix Instructions'] + [f'{i}. {s}' for i, s in enumerate(diagnosis['fix_instructions'], 1)]
    if diagnosis['amendments']:
        lines += ['', '## Recommended Amendments'] + [
            f"- `{a['field']}` -> `{a['new']}` ({a['reason']})" for a in diagnosis['amendments']
        ]
    return '\n'.join(lines) + '\n'


def diagnose_round(report_dir, experiment_id, *, investigation_dir=None, runner_log=None, metrics_path=None,
                   out_dir=None, steps=None, agent=None, model=None, reasoning_effort=None, force_agent=False):
    """Diagnose an experiment round and persist diagnosis.json + DIAGNOSIS.md if out_dir is given."""
    ctx = collect_round_context(report_dir, experiment_id, investigation_dir=investigation_dir,
                                runner_log=runner_log, metrics_path=metrics_path)
    entry = ctx['experiment']
    clean_pass = entry['status'] == 'DONE' and entry.get('verdict') == 'supported' and not ctx['red_flags']
    if (clean_pass and not force_agent) or (steps is None and not agent):
        result = _rule_based_diagnosis(ctx)
    else:
        if steps is None:
            from src.ideation.role_runner import RoleAgent
            from src.research_discovery.artifacts import Steps
            cache_dir = (Path(out_dir) / 'steps') if out_dir else (Path(report_dir) / 'steps')
            steps = Steps(cache_dir, RoleAgent(agent=agent, model=model, reasoning_effort=reasoning_effort))
        ctx_json = json.dumps(ctx, indent=2, ensure_ascii=False)
        prompt = (PROMPTS / 'diagnose.md').read_text().format(context=ctx_json)
        step_id = f"diagnose_{experiment_id}_{hashlib.sha256(prompt.encode()).hexdigest()[:10]}"
        result = steps.run('experiment_diagnose', step_id, prompt,
                           lambda raw: validate_diagnosis(raw, status=entry['status']))

    if out_dir is not None:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(out_dir / 'diagnosis.json', (json.dumps(result, indent=2, ensure_ascii=False) + '\n').encode())
        _atomic_write(out_dir / 'DIAGNOSIS.md', _render_diagnosis_md(experiment_id, result).encode())
    return result
