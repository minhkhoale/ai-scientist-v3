import os

import pytest

from src.experiment_jobs.controller import JobController, Policy
from src.experiment_jobs.evaluation import evaluation_spec, run_batch_evaluation
from src.experiment_jobs.slurm import Slurm
from src.investigation.evaluator_launcher import LauncherError, planned_launch, settings_from_environment
from tests.experiment_jobs.test_controller import FakeCluster


@pytest.fixture
def cluster():
    return FakeCluster()


def controller(tmp_path, cluster):
    return JobController(tmp_path / 'jobs', slurm=Slurm(cluster), policy=Policy(max_running=8))


def run(tmp_path, cluster, ctl, *, timeout=100, sleep_steps=(), clock=None):
    log = tmp_path / 'stdout.log'
    log.touch()
    settings = settings_from_environment({'AGSCI_EVAL_LAUNCHER': 'slurm-batch', 'AGSCI_EVAL_SLURM_GRES': ''})
    return run_batch_evaluation(['python', 'evaluate.py'], cwd=tmp_path, settings=settings, environment={'A': '1'},
                                timeout_seconds=timeout, jobs_root=tmp_path / 'jobs', candidate='att-program_1', stage='eval',
                                commit_id='att', stdout_path=log, controller=ctl, poll_seconds=0), log


def drive(cluster, states):
    """Make the fake cluster move the newest job through states each time the controller sleeps."""
    steps = iter(states)

    def sleep(_):
        slurm_id, state, exit_code = next(steps)
        cluster.set(slurm_id, state, exit_code)
    return sleep


def test_slurm_batch_is_a_launcher_mode_but_not_a_planned_launch():
    settings = settings_from_environment({'AGSCI_EVAL_LAUNCHER': 'slurm-batch'})
    assert settings.mode == 'slurm-batch'
    with pytest.raises(LauncherError):
        with planned_launch(['x'], settings=settings, timeout_seconds=5):
            pass


def test_spec_never_writes_secret_looking_variables_into_the_script(tmp_path):
    settings = settings_from_environment({'AGSCI_EVAL_SLURM_GRES': ''})
    spec = evaluation_spec(['python', 'e.py'], settings, {'OMP_NUM_THREADS': '1', 'OPENAI_API_KEY': 's', 'SLURM_JOB_ID': '9'}, 60)
    assert spec['env'] == {'OMP_NUM_THREADS': '1'} and spec['gres'] is None and spec['time'] == '00:06:00'


def test_successful_evaluation_returns_zero_and_copies_the_log(tmp_path, cluster):
    ctl = controller(tmp_path, cluster)
    ctl.slurm._run = cluster
    original_wait = ctl.wait
    ctl.wait = lambda key, **kw: original_wait(key, **kw, sleep=drive(cluster, [('101', 'RUNNING', '0:0'), ('101', 'COMPLETED', '0:0')]))
    # job log appears when the job runs
    job_log = tmp_path / 'jobs' / 'jobs' / 'att-program_1-eval-a1' / 'slurm.out'
    job_log.parent.mkdir(parents=True)
    job_log.write_text('score 1.0\n')
    result, log = run(tmp_path, cluster, ctl)
    assert result.returncode == 0 and not result.timed_out and log.read_text() == 'score 1.0\n'


def test_failed_evaluation_returns_the_exit_code(tmp_path, cluster):
    ctl = controller(tmp_path, cluster)
    original = ctl.wait
    ctl.wait = lambda key, **kw: original(key, **kw, sleep=drive(cluster, [('101', 'FAILED', '3:0')]))
    result, log = run(tmp_path, cluster, ctl)
    assert result.returncode == 3 and 'no job log' in log.read_text()


def test_node_failure_is_retried_inside_the_wait(tmp_path, cluster):
    ctl = controller(tmp_path, cluster)
    original = ctl.wait
    ctl.wait = lambda key, **kw: original(key, **kw, sleep=drive(cluster, [('101', 'NODE_FAIL', '1:0'), ('102', 'COMPLETED', '0:0')]))
    result, _ = run(tmp_path, cluster, ctl)
    assert result.returncode == 0 and [j['attempts'] for j in ctl.registry.all()] == [1, 2]


def test_wait_timeout_cancels_the_job_and_reports_a_timeout(tmp_path, cluster):
    ctl = controller(tmp_path, cluster)
    cancelled = []
    ctl.slurm.cancel = cancelled.append
    ticks = iter(range(0, 1000, 60))
    original = ctl.wait
    ctl.wait = lambda key, **kw: original(key, **kw, clock=lambda: next(ticks), sleep=lambda _: None)
    result, _ = run(tmp_path, cluster, ctl, timeout=100)
    assert result.timed_out and cancelled == ['101'] and ctl.registry.get(1)['state'] == 'cancelled'


def test_restart_reattaches_to_the_running_job_instead_of_submitting_again(tmp_path, cluster):
    first = controller(tmp_path, cluster)
    key = first.submit(evaluation_spec(['python', 'e.py'], settings_from_environment({}), {}, 60), candidate='att-program_1',
                       commit_id='att', stage='eval', snapshot_dir=tmp_path)
    cluster.set('101', 'RUNNING')
    again = controller(tmp_path, cluster)
    original = again.wait
    again.wait = lambda k, **kw: original(k, **kw, sleep=drive(cluster, [('101', 'COMPLETED', '0:0')]))
    result, _ = run(tmp_path, cluster, again)
    assert result.returncode == 0 and len(again.registry.all()) == 1 and again.registry.all()[0]['key'] == key
    assert cluster.calls.count('sbatch') == 1


def test_log_is_not_written_through_a_planted_link(tmp_path, cluster):
    ctl = controller(tmp_path, cluster)
    original = ctl.wait
    ctl.wait = lambda key, **kw: original(key, **kw, sleep=drive(cluster, [('101', 'COMPLETED', '0:0')]))
    target = tmp_path / 'secret.txt'
    target.write_text('keep')
    log = tmp_path / 'stdout.log'
    os.symlink(target, log)
    settings = settings_from_environment({'AGSCI_EVAL_SLURM_GRES': ''})
    with pytest.raises(OSError):
        run_batch_evaluation(['x'], cwd=tmp_path, settings=settings, environment={}, timeout_seconds=100,
                             jobs_root=tmp_path / 'jobs', candidate='c', stage='eval', commit_id='c', stdout_path=log,
                             controller=ctl, poll_seconds=0)
    assert target.read_text() == 'keep'


def test_qos_reaches_the_batch_script(tmp_path):
    from src.experiment_jobs.slurm import sbatch_script
    settings = settings_from_environment({'AGSCI_EVAL_SLURM_QOS': 'batch-short', 'AGSCI_EVAL_SLURM_GRES': ''})
    spec = evaluation_spec(['python', 'e.py'], settings, {}, 60)
    assert spec['qos'] == 'batch-short'
    assert '#SBATCH --qos=batch-short' in sbatch_script(spec, job_name='j', log_path=tmp_path / 'o', snapshot_dir=tmp_path, resume=False)
