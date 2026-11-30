import json

import pytest

from src.living_report import report
from src.workflow import cli
from src.workflow.results import collect_attempts
from src.workflow.runner import Workflow, load_workflow
from src.workflow.sync import sync_report, verdict_for
from tests.living_report.test_living_report import proposal


def make_investigation(root, attempts):
    """attempts: list of (idea_id, attempt_id, status, [scores per program or None for incorrect])"""
    inv = root / 'inv'
    inv.mkdir(parents=True)
    lines = []
    for idea, attempt, status, programs in attempts:
        exp = inv / 'ideas' / attempt
        for i, score in enumerate(programs, 1):
            prog = exp / f'program_{i}'
            prog.mkdir(parents=True)
            (prog / 'metrics.json').write_text(json.dumps({'combined_score': score or 0.0, 'return_shocked': 9.5}))
            (prog / 'correct.json').write_text(json.dumps({'correct': score is not None}))
        lines.append({'idea_id': idea, 'attempt_id': attempt, 'attempt_status': status, 'experiment_dir': str(exp),
                      'wrapper_output_log': str(exp / 'w.log')})
    (inv / 'attempts_history.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in lines))
    return inv


def test_collect_picks_the_best_correct_program_and_ignores_incorrect_ones(tmp_path):
    inv = make_investigation(tmp_path, [('cand_1', 'a1', 'pass', [30.0, 41.5, None])])
    (attempt,) = collect_attempts(inv)
    assert attempt['best']['program'] == 'program_2' and attempt['best']['score'] == 41.5


def test_verdict_rule_uses_baseline_and_margin():
    assert verdict_for(45, 32, 8) == 'supported' and verdict_for(30, 32, 8) == 'inconclusive' and verdict_for(24, 32, 8) == 'refuted'


def test_sync_records_matched_attempts_once_and_lists_unmatched(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1), proposal(2)])
    inv = make_investigation(tmp_path, [('cand_1', 'a1', 'pass', [41.0]), ('cand_2', 'a2', 'fail', [None]), ('other', 'a3', 'pass', [50.0])])
    recorded, unmatched = sync_report(rep, inv, baseline=32.0, margin=8.0)
    assert recorded == ['X1', 'X2'] and unmatched == ['a3']
    states = {e['id']: (e['status'], e['verdict']) for e in json.loads((rep / report.EXPERIMENTS).read_text())}
    assert states == {'X1': ('DONE', 'supported'), 'X2': ('FAILED', '')}
    assert sync_report(rep, inv, baseline=32.0, margin=8.0)[0] == [] and report.verify(rep) == []


def spec_for(tmp_path, stages):
    return {'name': 'w', 'root': str(tmp_path / 'w'), 'stages': stages}


def fake_runner(calls, fail=()):
    def run(command, cwd, log, env=None):
        calls.append(command[0])
        return 1 if command[0] in fail else 0
    return run


def test_stages_run_in_order_and_done_stages_are_skipped_on_resume(tmp_path):
    spec = spec_for(tmp_path, [{'name': n, 'command': [n]} for n in ('ideate', 'plan', 'run')])
    calls = []
    assert Workflow(spec, runner=fake_runner(calls, fail=('run',))).run() == 1
    assert calls == ['ideate', 'plan', 'run']
    calls.clear()
    assert Workflow(spec, runner=fake_runner(calls)).run() == 0
    assert calls == ['run']


def test_approval_gate_stops_until_approved(tmp_path):
    spec = spec_for(tmp_path, [{'name': 'plan', 'command': ['plan']}, {'name': 'run', 'command': ['run'], 'approval': True}])
    calls = []
    wf = Workflow(spec, runner=fake_runner(calls))
    assert wf.run() == 3 and calls == ['plan'] and dict(wf.status())['run'] == 'waiting_approval'
    wf.approve('run')
    assert wf.run() == 0 and calls == ['plan', 'run']


def test_force_reruns_a_done_stage_and_only_limits_the_run(tmp_path):
    spec = spec_for(tmp_path, [{'name': 'a', 'command': ['a']}, {'name': 'b', 'command': ['b']}])
    calls = []
    wf = Workflow(spec, runner=fake_runner(calls))
    wf.run(only=['a'])
    wf.run(only=['a'], force=['a'])
    assert calls == ['a', 'a']


def test_placeholders_and_validation(tmp_path):
    bad = tmp_path / 's.json'
    bad.write_text(json.dumps({'root': 'r', 'stages': [{'name': 'x', 'command': []}]}))
    with pytest.raises(ValueError):
        load_workflow(bad)
    calls = []
    wf = Workflow(spec_for(tmp_path, [{'name': 'x', 'command': ['{python}', '{root}/a.py']}]), runner=lambda c, cwd, log, env=None: calls.append(c) or 0)
    wf.run()
    assert calls[0][1] == f"{tmp_path / 'w'}/a.py"


def test_cli_sync_and_workflow_end_to_end(tmp_path, capsys):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    inv = make_investigation(tmp_path, [('cand_1', 'a1', 'pass', [20.0])])
    assert cli.main(['sync', str(rep), str(inv), '--baseline', '32', '--margin', '8']) == 0
    assert 'recorded: X1' in capsys.readouterr().out
    spec = tmp_path / 'workflow.json'
    spec.write_text(json.dumps({'root': str(tmp_path / 'w'), 'stages': [{'name': 'hello', 'command': ['true']}]}))
    assert cli.main(['run', str(spec)]) == 0 and cli.main(['status', str(spec)]) == 0
    assert 'hello\tdone' in capsys.readouterr().out


def test_done_if_exists_skips_a_stage_and_env_reaches_the_runner(tmp_path):
    (tmp_path / 'already').write_text('x')
    seen = []
    spec = spec_for(tmp_path, [{'name': 'a', 'command': ['a'], 'done_if_exists': str(tmp_path / 'already')},
                               {'name': 'b', 'command': ['b'], 'env': {'ROOT': '{root}'}}])
    Workflow(spec, runner=lambda c, cwd, log, env=None: seen.append((c[0], env)) or 0).run()
    assert seen == [('b', {'ROOT': str(tmp_path / 'w')})]


def test_sync_finds_the_newest_investigation_under_a_results_root(tmp_path):
    from src.workflow.results import find_investigation
    for run in ('20261101_a', '20261102_b'):
        (tmp_path / 'task' / 'codex' / run / 'investigation').mkdir(parents=True)
        (tmp_path / 'task' / 'codex' / run / 'investigation' / 'attempts_history.jsonl').write_text('')
    assert find_investigation(tmp_path).parent.name == '20261102_b'
    direct = tmp_path / 'task' / 'codex' / '20261101_a' / 'investigation'
    assert find_investigation(direct) == direct
