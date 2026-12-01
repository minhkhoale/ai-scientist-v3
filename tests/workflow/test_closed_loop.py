import json
from pathlib import Path

import pytest

from src.living_report import report
from src.research_discovery.models import ValidationError
from src.workflow import cli
from src.workflow.bootstrap import FIX_BRIEF_FILE, META_FILE, init_task_from_report, inject_fix_brief
from src.workflow.closed_loop import ClosedLoop, load_loop_spec
from src.workflow.diagnose import diagnose_round, validate_diagnosis
from src.workflow.sync import sync_metrics_file, sync_report, verdict_for
from tests.living_report.test_living_report import proposal
from tests.workflow.test_workflow import make_investigation


def test_verdict_supports_lower_is_better():
    assert verdict_for(10.0, 20.0, 5.0, higher_is_better=False) == 'supported'
    assert verdict_for(18.0, 20.0, 5.0, higher_is_better=False) == 'inconclusive'
    assert verdict_for(25.0, 20.0, 5.0, higher_is_better=False) == 'refuted'


def test_sync_with_explicit_experiment_id_picks_best_attempt(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    inv = make_investigation(tmp_path, [('other_a', 'a1', 'pass', [35.0]), ('other_b', 'a2', 'pass', [45.0])])
    recorded, unmatched = sync_report(rep, inv, baseline=32.0, margin=8.0, experiment_id='X1')
    assert recorded == ['X1'] and unmatched == []
    ev = json.loads((rep / report.EVIDENCE).read_text())
    assert len(ev) == 1 and ev[0]['job_id'] == 'a2' and ev[0]['metrics']['combined_score'] == 45.0
    assert report.verify(rep) == []


def test_sync_metrics_file_handles_pass_fail_and_idempotency(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    m_fail = tmp_path / 'm_fail.json'
    c_fail = tmp_path / 'c_fail.json'
    m_fail.write_text(json.dumps({'combined_score': 50.0, 'error': 'nan gradient'}))
    c_fail.write_text(json.dumps({'correct': False}))
    ev1 = sync_metrics_file(rep, 'X1', m_fail, baseline=32.0, margin=8.0, job_id='r1', correct_path=c_fail)
    assert ev1 == 'E1'
    assert json.loads((rep / report.EXPERIMENTS).read_text())[0]['status'] == 'FAILED'
    # Idempotent repeat of same job_id returns None
    assert sync_metrics_file(rep, 'X1', m_fail, baseline=32.0, margin=8.0, job_id='r1', correct_path=c_fail) is None

    m_ok = tmp_path / 'm_ok.json'
    c_ok = tmp_path / 'c_ok.json'
    m_ok.write_text(json.dumps({'combined_score': 44.0, 'grad_snr': 0.8}))
    c_ok.write_text(json.dumps({'correct': True}))
    ev2 = sync_metrics_file(rep, 'X1', m_ok, baseline=32.0, margin=8.0, job_id='r2', correct_path=c_ok)
    assert ev2 == 'E2'
    exp_row = json.loads((rep / report.EXPERIMENTS).read_text())[0]
    assert exp_row['status'] == 'DONE' and exp_row['verdict'] == 'supported'
    assert report.verify(rep) == []


def test_bootstrap_creates_task_scaffold_and_updates_fix_brief(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    fake_venv = tmp_path / 'myvenv' / 'bin'
    fake_venv.mkdir(parents=True)
    fake_py = fake_venv / 'python'
    fake_py.write_text('#!/bin/sh\n')
    task_dir = tmp_path / 'task_x1'
    task_md = init_task_from_report(
        rep, 'X1', task_dir, codebase_dir=tmp_path, python_bin=str(fake_py), setup_command='true',
    )
    assert task_md.exists() and (task_dir / META_FILE).exists() and (task_dir / 'setup.py').exists()
    assert (task_dir / '.venv').is_symlink() and (task_dir / '.venv').resolve() == (tmp_path / 'myvenv').resolve()

    diag = validate_diagnosis({
        'action': 'retry_fix', 'category': 'code_bug', 'root_cause': 'OOM on batch 256',
        'evidence_summary': 'status=FAILED', 'fix_instructions': ['Reduce batch_size to 128'],
        'amendments': [], 'continue_from': 'seed',
    }, status='FAILED')
    inject_fix_brief(task_dir, 1, diag)
    assert 'OOM on batch 256' in (task_dir / FIX_BRIEF_FILE).read_text()
    assert 'OOM on batch 256' in task_md.read_text()

    diag2 = {**diag, 'root_cause': 'Fixed OOM, now tuning lr'}
    inject_fix_brief(task_dir, 2, diag2)
    text = task_md.read_text()
    assert 'Fixed OOM, now tuning lr' in text and 'OOM on batch 256' not in text


def test_validate_diagnosis_rejects_invalid_and_unsafe_decisions():
    with pytest.raises(ValidationError):
        validate_diagnosis({'action': 'accept', 'category': 'clean_pass', 'root_cause': 'ok'}, status='FAILED')
    with pytest.raises(ValidationError):
        validate_diagnosis({'action': 'stop_refuted', 'category': 'hypothesis_falsified', 'root_cause': 'crashed'}, status='FAILED')
    with pytest.raises(ValidationError):
        validate_diagnosis({'action': 'retry_fix', 'category': 'code_bug', 'root_cause': 'broken', 'fix_instructions': []}, status='FAILED')
    with pytest.raises(ValidationError):
        validate_diagnosis({
            'action': 'amend_and_rerun', 'category': 'metric_or_setup_mismatch', 'root_cause': 'bad field',
            'fix_instructions': ['update'], 'amendments': [{'field': 'title', 'new': 'x', 'reason': 'y'}],
        })


def test_diagnose_round_deterministic_and_agent_modes(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    report.record_result(rep, 'X1', 'FAILED', metrics={'run_exit_code': 1}, job_id='r1')
    log = tmp_path / 'run.log'
    log.write_text('Traceback (most recent call last):\nRuntimeError: CUDA error\n')
    out = tmp_path / 'diag1'
    d = diagnose_round(rep, 'X1', runner_log=log, out_dir=out)
    assert d['action'] == 'retry_fix' and d['category'] == 'infra_crash'
    assert (out / 'diagnosis.json').exists() and (out / 'DIAGNOSIS.md').exists()

    # Mocked LLM steps object
    class FakeSteps:
        def run(self, role, step_id, prompt, validator):
            assert 'CUDA error' in prompt
            return validator({
                'action': 'retry_fix', 'category': 'code_bug', 'root_cause': 'Bad kernel shape',
                'evidence_summary': 'FAILED with CUDA error', 'fix_instructions': ['Fix tensor reshape'],
                'amendments': [], 'continue_from': 'seed',
            })

    d_agent = diagnose_round(rep, 'X1', runner_log=log, out_dir=tmp_path / 'diag2', steps=FakeSteps())
    assert d_agent['root_cause'] == 'Bad kernel shape'

    # Clean DONE/supported fast-paths to accept without calling agent
    report.record_result(rep, 'X1', 'DONE', metrics={'combined_score': 50.0}, verdict='supported', job_id='r2')
    d_ok = diagnose_round(rep, 'X1', out_dir=tmp_path / 'diag3')
    assert d_ok['action'] == 'accept' and d_ok['category'] == 'clean_pass'


def test_closed_loop_self_heals_from_round1_crash_to_round2_pass(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    task_dir = tmp_path / 'task_x1'
    loop_root = tmp_path / 'loop_x1'
    bug_fixed = {'fixed': False}
    refreshed_calls = []

    def fake_runner(cmd, cwd, log_path, env=None):
        log_path = Path(log_path)
        if cmd[0] == 'run_exp':
            metrics_path = Path(cmd[1])
            correct_path = Path(cmd[2])
            if not bug_fixed['fixed']:
                log_path.write_text('Traceback (most recent call last):\nValueError: bad reward scale\n')
                metrics_path.write_text(json.dumps({'combined_score': 0.0, 'error': 'ValueError'}))
                correct_path.write_text(json.dumps({'correct': False}))
                return 1
            log_path.write_text('finished cleanly\n')
            metrics_path.write_text(json.dumps({'combined_score': 46.5, 'grad_snr': 0.82}))
            correct_path.write_text(json.dumps({'correct': True}))
            return 0
        if cmd[0] == 'apply_fix':
            assert Path(cmd[1]).exists() and 'bad reward scale' in Path(cmd[1]).read_text() or 'FAILED' in Path(cmd[1]).read_text()
            bug_fixed['fixed'] = True
            log_path.write_text('applied fix\n')
            return 0
        return 0

    def fake_refresh(report_dir, **kwargs):
        refreshed_calls.append(kwargs['sections'])
        return {'discussion': 300, 'conclusion': 120, 'abstract': 180}

    spec = {
        'report_dir': str(rep),
        'experiment_id': 'X1',
        'task_dir': str(task_dir),
        'root': str(loop_root),
        'mode': 'command',
        'baseline': 32.0,
        'margin': 8.0,
        'max_rounds': 3,
        'rewrite_report': True,
        'run_command': ['run_exp', '{metrics_path}', '{correct_path}'],
        'fix_command': ['apply_fix', '{fix_brief}'],
    }
    loop = ClosedLoop(spec, runner=fake_runner, refresh_fn=fake_refresh)
    assert loop.run() == 0
    state = loop.state()
    assert state['status'] == 'accepted' and len(state['rounds']) == 2
    assert state['rounds'][0]['diagnosis']['action'] == 'retry_fix'
    assert state['rounds'][1]['diagnosis']['action'] == 'accept'
    assert len(refreshed_calls) == 2
    exp_row = json.loads((rep / report.EXPERIMENTS).read_text())[0]
    assert exp_row['status'] == 'DONE' and exp_row['verdict'] == 'supported'
    assert report.verify(rep) == []

    # Resuming an accepted loop is a clean no-op
    assert loop.run() == 0 and len(loop.state()['rounds']) == 2


def test_closed_loop_applies_amendments_and_passes_slurm_env(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    seen_envs = []

    def fake_runner(cmd, cwd, log_path, env=None):
        seen_envs.append(env or {})
        results_dir = Path(cmd[cmd.index([c for c in cmd if c.startswith('results.dir=')][0])].split('=', 1)[1])
        inv = make_investigation(results_dir / 'task' / 'codex' / '20261202_r1', [('cand_1', f'a{len(seen_envs)}', 'pass', [35.0 if len(seen_envs) == 1 else 45.0])])
        # Move inv into standard investigation subdir
        target = results_dir / 'task' / 'codex' / '20261202_r1' / 'investigation'
        inv.rename(target)
        Path(log_path).write_text('ok\n')
        return 0

    calls = {'n': 0}

    def fake_diagnose(report_dir, experiment_id, **kwargs):
        calls['n'] += 1
        if calls['n'] == 1:
            return validate_diagnosis({
                'action': 'amend_and_rerun', 'category': 'metric_or_setup_mismatch',
                'root_cause': 'Eval episodes too noisy at 2 episodes',
                'evidence_summary': 'score 35.0 inconclusive',
                'fix_instructions': ['Increase eval episodes to 10'],
                'amendments': [{'field': 'stages', 'new': '10 eval episodes', 'reason': 'reduce eval variance'}],
                'continue_from': 'best_program',
            })
        return validate_diagnosis({
            'action': 'accept', 'category': 'clean_pass', 'root_cause': 'Cleared threshold cleanly',
            'evidence_summary': 'score 45.0 supported', 'fix_instructions': [], 'amendments': [],
            'continue_from': 'best_program',
        })

    spec = {
        'report_dir': str(rep),
        'experiment_id': 'X1',
        'task_dir': str(tmp_path / 'task_x1'),
        'root': str(tmp_path / 'loop_inv'),
        'mode': 'investigation',
        'baseline': 32.0,
        'margin': 8.0,
        'max_rounds': 2,
        'slurm': {'launcher': 'slurm-batch', 'partition': 'gpu-large', 'gres': 'gpu:1'},
    }
    loop = ClosedLoop(spec, runner=fake_runner, diagnose_fn=fake_diagnose)
    assert loop.run() == 0
    assert seen_envs[0]['AGSCI_EVAL_LAUNCHER'] == 'slurm-batch'
    assert seen_envs[0]['AGSCI_EVAL_SLURM_PARTITION'] == 'gpu-large'
    amendments = json.loads((rep / report.AMENDMENTS).read_text())
    assert len(amendments) == 1 and amendments[0]['id'] == 'A1' and amendments[0]['after_results'] is True
    assert report.verify(rep) == []


def test_cli_closed_loop_subcommands_end_to_end(tmp_path, capsys):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1)])
    task_dir = tmp_path / 't1'
    assert cli.main(['task-init', str(rep), 'X1', '--out', str(task_dir)]) == 0
    assert (task_dir / 'task.md').exists()

    m = tmp_path / 'm.json'
    m.write_text(json.dumps({'combined_score': 48.0}))
    assert cli.main(['sync', str(rep), str(m), '--experiment', 'X1', '--baseline', '32', '--margin', '8', '--job-id', 'j1']) == 0
    assert cli.main(['diagnose', str(rep), 'X1', '--out', str(tmp_path / 'd')]) == 0
    assert json.loads((tmp_path / 'd' / 'diagnosis.json').read_text())['action'] == 'accept'

    # Validate load_loop_spec error handling
    bad = tmp_path / 'bad.json'
    bad.write_text(json.dumps({'report_dir': str(rep)}))
    with pytest.raises(ValueError):
        load_loop_spec(bad)
