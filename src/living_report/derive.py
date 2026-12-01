"""Derive a method from an idea, and check what can be checked.

A model proposes definitions, assumptions, claims and proofs. Nothing it says is trusted: each claim carries a status that
only checks can raise. A claim with numeric-check code is run in a restricted subprocess; a second model reviews the whole
derivation. The writer sees the status next to every claim and must not state more than it allows.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from src.research_discovery.models import ValidationError

KINDS = ('lemma', 'proposition', 'theorem', 'conjecture', 'definition')
STATUSES = ('derived', 'assumed', 'conjectured')
FINAL = ('verified', 'derived_unchecked', 'conjecture', 'assumed', 'failed_check', 'disputed')
BADGE = {'verified': 'VERIFIED numerically (a check passed; this is not a proof)', 'derived_unchecked': 'DERIVED, not checked',
         'conjecture': 'CONJECTURE', 'assumed': 'ASSUMED', 'failed_check': 'CHECK FAILED', 'disputed': 'DISPUTED by review'}
FORBIDDEN_CODE = re.compile(r'\b(import\s+(os|sys|subprocess|socket|shutil|pathlib|requests|urllib|ctypes)|__import__|eval\s*\(|exec\s*\(|open\s*\()')
CHECK_TIMEOUT_SECONDS = 60
PROMPTS = Path(__file__).parent / 'prompts'


def validate_derivation(raw):
    """Shape and consistency of a proposed derivation. Raises ValidationError with a fixable message."""
    if not isinstance(raw, dict):
        raise ValidationError('derivation must be an object')
    for key in ('setting', 'objective'):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValidationError(f'`{key}` must be a non-empty string')
    for key in ('notation', 'assumptions', 'claims', 'algorithm', 'open_questions'):
        if not isinstance(raw.get(key), list):
            raise ValidationError(f'`{key}` must be a list')
    if not raw['claims']:
        raise ValidationError('at least one claim is required')
    ids = [c.get('id') for c in raw['claims']] + [a.get('id') for a in raw['assumptions']]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        raise ValidationError('claim and assumption ids must be unique non-empty strings')
    for claim in raw['claims']:
        cid = claim['id']
        if claim.get('kind') not in KINDS or claim.get('status') not in STATUSES:
            raise ValidationError(f'{cid}: kind must be one of {KINDS} and status one of {STATUSES}')
        if not isinstance(claim.get('statement'), str) or not claim['statement'].strip():
            raise ValidationError(f'{cid}: statement is required')
        steps = claim.get('proof_steps', [])
        if claim['status'] == 'derived' and len(steps) < 2:
            raise ValidationError(f'{cid}: a derived claim needs at least two proof steps')
        if claim['status'] == 'conjectured' and steps:
            raise ValidationError(f'{cid}: a conjecture must not carry proof steps; mark it derived or drop the steps')
        missing = [d for d in claim.get('depends_on', []) if d not in ids]
        if missing:
            raise ValidationError(f'{cid}: depends_on names unknown ids {missing}')
        check = claim.get('numeric_check')
        if check is not None and (not isinstance(check, dict) or not isinstance(check.get('code'), str)
                                  or not isinstance(check.get('description'), str)):
            raise ValidationError(f'{cid}: numeric_check needs description and code')
        if not claim.get('failure_cases'):
            raise ValidationError(f'{cid}: name at least one failure case')
    return raw


def run_numeric_check(code, python=sys.executable, timeout=CHECK_TIMEOUT_SECONDS):
    """Run a check in a throwaway directory with a clean environment. The last stdout line must be JSON {"passed": bool}."""
    if FORBIDDEN_CODE.search(code):
        return {'result': 'rejected', 'detail': 'code uses a forbidden construct'}
    with tempfile.TemporaryDirectory(prefix='derive-check-') as work:
        try:
            run = subprocess.run([python, '-I', '-c', code], cwd=work, env={'PATH': '/usr/bin:/bin', 'OMP_NUM_THREADS': '1'},
                                 capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {'result': 'error', 'detail': f'timed out after {timeout}s'}
    if run.returncode != 0:
        return {'result': 'error', 'detail': (run.stderr.strip().splitlines() or ['non-zero exit'])[-1][:300]}
    try:
        verdict = json.loads(run.stdout.strip().splitlines()[-1])
        passed = verdict['passed']
    except (ValueError, KeyError, IndexError, TypeError):
        return {'result': 'error', 'detail': 'last stdout line was not JSON with a `passed` field'}
    return {'result': 'passed' if passed is True else 'failed', 'detail': str(verdict.get('detail', ''))[:300]}


def run_checked(steps, name, step, prompt, validate, *, agent=None, attempts=2):
    """A model step that is retried once with the validator's message when its output is rejected."""
    note = ''
    for attempt in range(attempts):
        text = prompt if not note else f'{prompt}\n\n## Your previous attempt was rejected\n{note}\nFix exactly this and keep everything else.\n'
        try:
            return steps.run(name, step if attempt == 0 else f'{step}_retry{attempt}', text, validate, agent=agent)
        except ValidationError as exc:
            note = str(exc)
    raise ValidationError(f'{step} failed validation after {attempts} attempts: {note}')


def assess(derivation, review=None, *, python=sys.executable, runner=run_numeric_check):
    """Final status per claim: checks first, then the independent review can only lower a status."""
    major = {i['claim'] for i in (review or {}).get('issues', []) if i.get('severity') == 'major'}
    # A major issue with an assumption puts every claim that depends on it in doubt.
    disputed = major | {c['id'] for c in derivation['claims'] if major & set(c.get('depends_on', []))}
    out = []
    for claim in derivation['claims']:
        check = None
        if claim.get('numeric_check'):
            check = runner(claim['numeric_check']['code'], python=python)
        if claim['status'] == 'assumed':
            status = 'assumed'
        elif claim['status'] == 'conjectured':
            status = 'conjecture'
        elif check and check['result'] == 'passed':
            status = 'verified'
        elif check and check['result'] in ('failed', 'error', 'rejected'):
            status = 'failed_check'
        else:
            status = 'derived_unchecked'
        if claim['id'] in disputed and status in ('verified', 'derived_unchecked'):
            status = 'disputed'
        out.append({**claim, 'final_status': status, 'check': check})
    return {**derivation, 'claims': out}


_LEADING_NUM = re.compile(r'^\d+\.\s*')


def _escape_cell(value):
    return str(value).replace('\\|', '\\Vert ').replace('|', '\\|')


def _strip_num(value):
    return _LEADING_NUM.sub('', str(value))


def render(assessed):
    """The derivation as Markdown, with a status badge next to every claim."""
    lines = [f"**Setting.** {assessed['setting']}", '']
    if assessed.get('running_example'):
        lines += [f"**Running example.** {assessed['running_example']}", '']
    lines += [f"**Objective.** {assessed['objective']}", '']
    if assessed['notation']:
        def _fmt_sym(sym):
            s = _escape_cell(str(sym).strip())
            return s if (s.startswith('$') and s.endswith('$')) else f'${s}$'
        lines += ['**Notation.**', '', '| Symbol | Meaning |', '|---|---|'] + [
            f"| {_fmt_sym(n.get('symbol', ''))} | {_escape_cell(n.get('meaning', ''))} |"
            for n in assessed['notation']] + ['']
    if assessed['assumptions']:
        lines += ['**Assumptions.**', ''] + [f"- ({a['id']}) {a['text']}" for a in assessed['assumptions']] + ['']
    for claim in assessed['claims']:
        lines += [f"### {claim['id']} ({claim['kind']}) [{BADGE[claim['final_status']]}]", '', claim['statement'], '']
        if claim.get('depends_on'):
            lines += [f"Depends on: {', '.join(claim['depends_on'])}.", '']
        lines += [f"{i}. {_strip_num(step)}" for i, step in enumerate(claim.get('proof_steps', []), 1)] + ['']
        if claim.get('check'):
            lines += [f"Check: {claim['numeric_check']['description']} Result: {claim['check']['result']}. {claim['check']['detail']}", '']
        lines += ['Failure cases: ' + '; '.join(claim['failure_cases']), '']
    if assessed['algorithm']:
        lines += ['**Algorithm.**', ''] + [f"{i}. {_strip_num(s)}" for i, s in enumerate(assessed['algorithm'], 1)] + ['']
    if assessed['open_questions']:
        lines += ['**Open questions.**', ''] + [f'- {q}' for q in assessed['open_questions']]
    return '\n'.join(lines).strip()


def validate_review(raw, known_ids):
    if raw.get('verdict') not in ('ok', 'revise') or not isinstance(raw.get('issues'), list):
        raise ValidationError('review needs verdict ok|revise and an issues list')
    for issue in raw['issues']:
        if issue.get('claim') not in known_ids or issue.get('severity') not in ('major', 'minor') or not issue.get('problem'):
            raise ValidationError(f'each issue needs `claim` set to one of the claim or assumption ids {sorted(known_ids)}, severity major|minor, and a problem')
    return raw


def _needs_revision(assessed, review):
    if review.get('verdict') != 'ok':
        return True
    return any(c['final_status'] in ('disputed', 'failed_check') for c in assessed['claims'])


def _format_review(review):
    issues = review.get('issues') or []
    return '\n'.join(f"- [{i['severity']}] {i['claim']}: {i['problem']}" for i in issues) or 'No issues listed.'


def _format_checks(assessed):
    lines = []
    for c in assessed['claims']:
        chk = c.get('check')
        if chk:
            lines.append(f"- {c['id']} ({c['final_status']}): {chk['result']} — {chk['detail']}")
    return '\n'.join(lines) or 'No numeric checks were run.'


def derive(out, steps, context, *, review_agent=None, python=sys.executable, max_rounds=1):
    """Propose, review, check, and optionally revise a derivation up to `max_rounds` rounds."""
    if max_rounds < 1:
        raise ValueError('max_rounds must be >= 1')
    out = Path(out)
    material = '\n\n'.join(f'### {name}\n{text}' for name, text in context.items() if text)
    history = []
    raw = review = assessed = None
    for round_idx in range(1, max_rounds + 1):
        if round_idx == 1:
            prompt = (PROMPTS / 'derive.md').read_text().format(material=material)
            derive_step, review_step = 'derive', 'derive_review'
        else:
            prompt = (PROMPTS / 'derive_revise.md').read_text().format(
                material=material,
                derivation=json.dumps(raw, indent=1, ensure_ascii=False),
                verdict=review['verdict'],
                review=_format_review(review),
                checks=_format_checks(assessed),
            )
            derive_step, review_step = f'derive_r{round_idx}', f'derive_review_r{round_idx}'
        raw = run_checked(steps, 'report_derive', derive_step, prompt, validate_derivation)
        ids = {c['id'] for c in raw['claims']} | {a['id'] for a in raw['assumptions']}
        review_prompt = (PROMPTS / 'derive_review.md').read_text().format(derivation=json.dumps(raw, indent=1, ensure_ascii=False))
        review = run_checked(steps, 'report_derive_review', review_step, review_prompt, lambda r: validate_review(r, ids), agent=review_agent)
        assessed = assess(raw, review, python=python)
        history.append({
            'round': round_idx,
            'verdict': review['verdict'],
            'issues': review['issues'],
            'statuses': {c['id']: c['final_status'] for c in assessed['claims']},
        })
        if not _needs_revision(assessed, review):
            break
    payload = {'derivation': assessed, 'review': review, 'rounds_run': len(history), 'history': history}
    _atomic_write(out / 'derivation.json', (json.dumps(payload, indent=2, ensure_ascii=False) + '\n').encode())
    _atomic_write(out / 'derivation.md', (render(assessed) + '\n').encode())
    return assessed
