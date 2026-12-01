import json
import re

import pytest

from src.ideation.role_runner import RoleAgent
from src.living_report import create, derive, report
from src.research_discovery.artifacts import Steps
from src.research_discovery.models import ValidationError

PASS = 'import json\nprint(json.dumps({"passed": True, "detail": "ok"}))'
FAIL = 'import json\nprint(json.dumps({"passed": False, "detail": "off by 3"}))'


def claim(cid='T1', status='derived', **kw):
    base = {'id': cid, 'kind': 'proposition', 'statement': f'claim {cid}', 'status': status, 'failure_cases': ['heavy tails'],
            'proof_steps': ['step one', 'step two'] if status == 'derived' else [], 'depends_on': [], 'numeric_check': None}
    base.update(kw)
    return base


def derivation(*claims):
    return {'setting': 'a setting', 'notation': [{'symbol': 'x', 'meaning': 'state'}], 'assumptions': [{'id': 'A1', 'text': 'bounded'}],
            'objective': 'maximise reward', 'claims': list(claims) or [claim()], 'algorithm': ['do a', 'do b'], 'open_questions': ['why']}


def test_validation_demands_proof_steps_failure_cases_and_known_dependencies():
    derive.validate_derivation(derivation())
    with pytest.raises(ValidationError, match='two proof steps'):
        derive.validate_derivation(derivation(claim(proof_steps=['one'])))
    with pytest.raises(ValidationError, match='conjecture must not carry'):
        derive.validate_derivation(derivation(claim(status='conjectured', proof_steps=['x'])))
    with pytest.raises(ValidationError, match='failure case'):
        derive.validate_derivation(derivation(claim(failure_cases=[])))
    with pytest.raises(ValidationError, match='unknown ids'):
        derive.validate_derivation(derivation(claim(depends_on=['T9'])))
    with pytest.raises(ValidationError, match='unique'):
        derive.validate_derivation(derivation(claim('A1')))


def test_numeric_checks_pass_fail_error_timeout_and_forbidden():
    assert derive.run_numeric_check(PASS)['result'] == 'passed'
    assert derive.run_numeric_check(FAIL) == {'result': 'failed', 'detail': 'off by 3'}
    assert derive.run_numeric_check('raise SystemExit(1)')['result'] == 'error'
    assert derive.run_numeric_check('print("no json")')['result'] == 'error'
    assert derive.run_numeric_check('import os\nprint(1)')['result'] == 'rejected'
    assert derive.run_numeric_check('open("x", "w")')['result'] == 'rejected'
    assert derive.run_numeric_check('while True: pass', timeout=1)['result'] == 'error'


def test_status_comes_from_checks_and_review_can_only_lower_it():
    d = derivation(claim('T1', numeric_check={'description': 'd', 'code': PASS}), claim('T2', numeric_check={'description': 'd', 'code': FAIL}),
                   claim('T3'), claim('T4', status='conjectured'), claim('T5', status='assumed'),
                   claim('T6', numeric_check={'description': 'd', 'code': PASS}))
    review = {'issues': [{'claim': 'T6', 'severity': 'major', 'problem': 'p'}, {'claim': 'T1', 'severity': 'minor', 'problem': 'q'}]}
    got = {c['id']: c['final_status'] for c in derive.assess(d, review)['claims']}
    assert got == {'T1': 'verified', 'T2': 'failed_check', 'T3': 'derived_unchecked', 'T4': 'conjecture', 'T5': 'assumed', 'T6': 'disputed'}


def test_a_conjecture_is_never_raised_by_a_passing_check():
    d = derivation(claim('T1', status='conjectured', numeric_check={'description': 'd', 'code': PASS}))
    assert derive.assess(d)['claims'][0]['final_status'] == 'conjecture'


def test_render_puts_a_status_badge_on_every_claim():
    text = derive.render(derive.assess(derivation(claim('T1'), claim('T2', status='conjectured'))))
    assert 'CONJECTURE' in text and 'DERIVED, not checked' in text and 'Failure cases: heavy tails' in text


def test_design_must_cover_every_unproven_claim_and_give_a_numeric_threshold():
    assessed = derive.assess(derivation(claim('T1'), claim('T2', status='conjectured')))

    def exp(claim_id, **kw):
        return {'claim_id': claim_id, 'title': 't', 'question': 'q', 'baseline': 'b', 'stages': 's', 'metric': 'm', 'threshold': 'at least 20% lower',
                'falsifier': 'f', 'analysis': 'a', 'gpu_hours': 0, 'seeds': 3, **kw}
    with pytest.raises(ValidationError, match='no experiment'):
        create.validate_design({'experiments': [exp('T1')]}, assessed['claims'])
    with pytest.raises(ValidationError, match='number'):
        create.validate_design({'experiments': [exp('T1', threshold='better'), exp('T2')]}, assessed['claims'])
    with pytest.raises(ValidationError, match='unknown claim_id'):
        create.validate_design({'experiments': [exp('T9')]}, assessed['claims'])
    experiments, _ = create.validate_design({'experiments': [exp('T1'), exp('T2')], 'risks': ['r']}, assessed['claims'])
    assert len(experiments) == 2


def test_gaps_need_evidence_from_the_corpus():
    ids = {'L1a2b3c4d'}
    good = {'gaps': [{'id': 'G1', 'statement': 's', 'why_open': 'w', 'evidence': ['L1a2b3c4d']}]}
    assert create.validate_gaps(good, ids)
    for bad in ({'gaps': []}, {'gaps': [{**good['gaps'][0], 'evidence': ['Lffffffff']}]}, {'gaps': [{**good['gaps'][0], 'id': 'x'}]}):
        with pytest.raises(ValidationError):
            create.validate_gaps(bad, ids)


def fake_roles(calls):
    def run(name, prompt, **kw):
        calls.append(name)
        if name == 'report_glossary':
            return {'glossary': [{'term': 'policy', 'meaning': 'action generator', 'avoid': ['controller']}]}
        if name == 'report_gaps':
            cid = re.search(r'\[(L[0-9a-f]{8})\]', prompt).group(1)
            return {'gaps': [{'id': 'G1', 'statement': 'no method does X', 'why_open': 'abstracts only', 'evidence': [cid]}]}
        if name == 'report_derive':
            return derivation(claim('T1', numeric_check={'description': 'identity', 'code': PASS}), claim('T2', status='conjectured'))
        if name == 'report_derive_review':
            return {'verdict': 'ok', 'issues': []}
        if name == 'report_design':
            return {'experiments': [{'claim_id': 'T2', 'title': 'Test T2', 'question': 'does it help?', 'baseline': 'static', 'stages': 'smoke then full',
                                     'metric': 'return', 'threshold': 'at least 5 points above baseline', 'falsifier': 'no gain over 3 seeds',
                                     'analysis': 'paired difference', 'gpu_hours': 0, 'seeds': 3}], 'risks': ['noise']}
        if name == 'report_review':
            return {'verdict': 'ok', 'issues': []}
        if name == 'report_outline':
            sids = re.findall(r'^- `([^`]+)`', prompt, re.M)
            return {'story': 'Solve X clearly.', 'sections': {
                sid: [{'paragraph': f'Main point for {sid}', 'key_points': ['Explain the key idea.'],
                       'story_role': 'Advances the paper story.', 'reader_check': 'Needed for clarity.'}]
                for sid in sids}}
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## Rules')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        return {'markdown': ' '.join(['word'] * (words + 5)), 'covers': required}
    return run


def test_create_runs_the_whole_chain_and_resumes_without_new_calls(tmp_path):
    papers = tmp_path / 'papers'
    papers.mkdir()
    (papers / 'one.md').write_text('# Streaming diffusion\n\n## Abstract\nKeeps a window of actions across steps.\n')
    calls = []
    steps = Steps(tmp_path / 'o' / 'steps', RoleAgent('codex'), run_role_fn=fake_roles(calls))
    path = create.create_report(tmp_path / 'o', steps, idea='Reopen the window after a surprise.', title='T', corpus_specs=[f'folder:{papers}'])
    text = path.read_text()
    assert calls[:5] == ['report_glossary', 'report_gaps', 'report_derive', 'report_derive_review', 'report_design']
    assert (tmp_path / 'o' / 'glossary.json').exists()
    assert 'VERIFIED numerically' in text and 'CONJECTURE' in text and 'Appendix A. Derivations and their status' in text
    assert 'this section has not been written yet' not in text and report.verify(tmp_path / 'o' / 'report') == []
    exps = json.loads((tmp_path / 'o' / 'report' / report.EXPERIMENTS).read_text())
    assert [e['status'] for e in exps] == ['PENDING'] and 'at least 5 points' in exps[0]['threshold']
    before = len(calls)
    create.create_report(tmp_path / 'o' / 'again', Steps(tmp_path / 'o' / 'steps', RoleAgent('codex'), run_role_fn=fake_roles(calls)),
                         idea='Reopen the window after a surprise.', title='T', corpus_dir=tmp_path / 'o' / 'literature')
    assert len(calls) == before


def test_review_may_name_an_assumption_and_that_disputes_its_dependents():
    d = derivation(claim('T1', depends_on=['A1']), claim('T2'))
    review = derive.validate_review({'verdict': 'revise', 'issues': [{'claim': 'A1', 'severity': 'major', 'problem': 'too strong'}]}, {'T1', 'T2', 'A1'})
    got = {c['id']: c['final_status'] for c in derive.assess(d, review)['claims']}
    assert got == {'T1': 'disputed', 'T2': 'derived_unchecked'}
    with pytest.raises(ValidationError, match='claim or assumption ids'):
        derive.validate_review({'verdict': 'ok', 'issues': [{'claim': 'ZZ', 'severity': 'minor', 'problem': 'p'}]}, {'T1'})


def test_rejected_model_output_is_retried_once_with_the_reason(tmp_path):
    prompts = []

    def role(name, prompt, **kw):
        prompts.append(prompt)
        return {'gaps': []} if len(prompts) == 1 else {'gaps': [{'id': 'G1', 'statement': 's', 'why_open': 'w', 'evidence': ['L1a2b3c4d']}]}
    steps = Steps(tmp_path / 's', RoleAgent('codex'), run_role_fn=role)
    got = derive.run_checked(steps, 'report_gaps', 'gaps', 'ask', lambda raw: create.validate_gaps(raw, {'L1a2b3c4d'}))
    assert got and len(prompts) == 2 and 'non-empty list' in prompts[1]
    with pytest.raises(ValidationError, match='failed validation after 2 attempts'):
        derive.run_checked(Steps(tmp_path / 't', RoleAgent('codex'), run_role_fn=lambda *a, **k: {'gaps': []}), 'x', 'g', 'p',
                           lambda raw: create.validate_gaps(raw, set()))


def test_derive_refinement_loop_revises_and_stops_early_when_clean(tmp_path):
    calls, revise_prompts = [], []

    def role(name, prompt, **kw):
        calls.append(name)
        if name == 'report_derive':
            if calls.count('report_derive') == 2:
                revise_prompts.append(prompt)
            return derivation(claim('T1', numeric_check={'description': 'ok', 'code': 'print(\'{"passed": true}\')'}))
        if name == 'report_derive_review':
            if calls.count('report_derive_review') == 1:
                return {'verdict': 'revise', 'issues': [{'claim': 'T1', 'severity': 'major', 'problem': 'missing hypothesis'}]}
            return {'verdict': 'ok', 'issues': []}
        raise AssertionError(name)

    steps = Steps(tmp_path / 'steps', RoleAgent('codex'), run_role_fn=role)
    assessed = derive.derive(tmp_path, steps, {'idea': 'Test idea'}, max_rounds=3)
    assert calls == ['report_derive', 'report_derive_review', 'report_derive', 'report_derive_review']
    assert 'missing hypothesis' in revise_prompts[0]
    assert assessed['claims'][0]['final_status'] == 'verified'
    saved = json.loads((tmp_path / 'derivation.json').read_text())
    assert saved['rounds_run'] == 2 and len(saved['history']) == 2

