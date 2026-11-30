import subprocess

import pytest

from src.experiment_jobs.controller import JobController, Policy, snapshot
from src.experiment_jobs.slurm import Slurm, SlurmError, sbatch_script
from src.experiment_jobs.states import classify_failure, normalize


class FakeCluster:
    """Stands in for sbatch, sacct and squeue; tests move jobs through states by hand."""

    def __init__(self):
        self.jobs, self.next_id, self.calls = {}, 100, []

    def __call__(self, argv):
        self.calls.append(argv[0])
        if argv[0] == 'sbatch':
            self.next_id += 1
            self.jobs[str(self.next_id)] = ['PENDING', '0:0', '00:00:00']
            return f'{self.next_id}\n'
        ids = argv[argv.index('-j') + 1].split(',')
        if argv[0] == 'sacct':
            return ''.join(f'{i}|{s}|{e}|{t}\n' for i, (s, e, t) in ((i, self.jobs[i]) for i in ids if i in self.jobs))
        if argv[0] == 'squeue':
            return ''.join(f'{i}|{self.jobs[i][0]}\n' for i in ids if i in self.jobs)
        raise AssertionError(argv)

    def set(self, slurm_id, state, exit_code='0:0'):
        self.jobs[slurm_id] = [state, exit_code, '00:10:00']


@pytest.fixture
def cluster():
    return FakeCluster()


@pytest.fixture
def ctl(tmp_path, cluster):
    return JobController(tmp_path, slurm=Slurm(cluster), policy=Policy(max_running=2),
                         snapshot_fn=lambda repo, commit, dest: (dest.mkdir(parents=True, exist_ok=True), (dest / 'train.py').write_text('x')))


SPEC = {'command': ['python', 'train.py', '--seed', '1'], 'partition': 'gpu', 'gres': 'gpu:1', 'time': '01:00:00', 'resumable': True}


def submit(ctl, stage='smoke', **kw):
    return ctl.submit(SPEC, candidate='c1', commit_id='abc', stage=stage, repo='r', **kw)


def test_states_normalize_slurm_words():
    assert normalize('CANCELLED by 123') == 'cancelled' and normalize('COMPLETED') == 'completed' and normalize('WEIRD') == 'unknown'
    assert normalize('OUT_OF_MEMORY') == 'oom' and normalize('NODE_FAIL') == 'node_fail'


def test_failure_classes_come_from_state_then_log():
    assert classify_failure('node_fail', '') == 'infrastructure' and classify_failure('timeout', '') == 'timeout'
    assert classify_failure('failed', 'ModuleNotFoundError: x') == 'import_error'
    assert classify_failure('failed', 'loss is nan at step 4') == 'numerical'
    assert classify_failure('failed', 'AssertionError') == 'test_failure' and classify_failure('failed', 'boom') == 'unknown_error'


def test_script_runs_from_the_snapshot_with_resume_env_and_quoted_command(tmp_path):
    text = sbatch_script({**SPEC, 'command': ['python', 'a b.py']}, job_name='j', log_path=tmp_path / 'o', snapshot_dir=tmp_path / 's', resume=True)
    assert '#SBATCH --gres=gpu:1' in text and '#SBATCH --requeue' in text and "export AGSCI_RESUME=1" in text
    assert text.rstrip().endswith("exec python 'a b.py'") and f'cd {tmp_path / "s"}' in text


def test_submit_records_the_job_and_enforces_the_running_cap(ctl):
    first = submit(ctl)
    assert ctl.registry.get(first)['slurm_id'] == '101' and ctl.registry.get(first)['state'] == 'submitted'
    submit(ctl, stage='short')
    with pytest.raises(RuntimeError, match='already active'):
        submit(ctl, stage='full')


def test_poll_makes_no_agent_request_until_a_job_finishes(ctl, cluster):
    key = submit(ctl)
    assert ctl.poll() == [] and ctl.registry.get(key)['state'] == 'queued'
    cluster.set('101', 'RUNNING')
    assert ctl.poll() == [] and ctl.registry.get(key)['state'] == 'running'
    cluster.set('101', 'COMPLETED')
    events = ctl.poll()
    assert events == [{'kind': 'finished', 'job': key, 'failure_class': '', 'needs_agent': True}]
    assert ctl.poll() == []


def test_node_failure_is_retried_with_resume_without_the_agent(ctl, cluster):
    key = submit(ctl)
    cluster.set('101', 'NODE_FAIL')
    (event,) = ctl.poll()
    assert event['kind'] == 'retried' and event['needs_agent'] is False
    retry = ctl.registry.get(event['retry'])
    assert retry['attempts'] == 2 and retry['resume'] == 1 and retry['parent_key'] == key and retry['state'] == 'submitted'
    assert retry['spec']['snapshot_dir'] == ctl.registry.get(key)['spec']['snapshot_dir']
    assert ctl.registry.get(key)['notified'] == 1


def test_retries_stop_at_the_attempt_limit_and_then_ask_for_the_agent(ctl, cluster):
    ctl.policy = Policy(max_running=5, max_attempts=2)
    key = submit(ctl)
    cluster.set('101', 'PREEMPTED')
    (first,) = ctl.poll()
    cluster.set(str(ctl.registry.get(first['retry'])['slurm_id']), 'PREEMPTED')
    (second,) = ctl.poll()
    assert first['needs_agent'] is False and second == {'kind': 'failed', 'job': first['retry'], 'failure_class': 'infrastructure', 'needs_agent': True}
    assert key != first['retry']


def test_timeout_resumes_only_when_the_task_says_it_can(ctl, cluster):
    key = ctl.submit({**SPEC, 'resumable': False}, candidate='c', commit_id='a', stage='full', repo='r')
    cluster.set('101', 'TIMEOUT')
    (event,) = ctl.poll()
    assert event['needs_agent'] is True and event['failure_class'] == 'timeout'


def test_code_failure_goes_to_the_agent_with_a_capped_packet(ctl, cluster):
    key = submit(ctl)
    log = ctl.registry.get(key)['log_path']
    open(log, 'w').write('\n'.join(f'line {i}' for i in range(500)) + '\nModuleNotFoundError: no module named foo\n')
    cluster.set('101', 'FAILED', '1:0')
    (event,) = ctl.poll()
    assert event['failure_class'] == 'import_error' and event['needs_agent']
    packet = ctl.packet(key)
    assert packet['log_tail'].count('\n') < 40 and 'ModuleNotFoundError' in packet['log_tail'] and packet['full_log'] == log
    assert ctl.pending_for_agent()[0]['key'] == key
    ctl.acknowledge(key)
    assert ctl.pending_for_agent() == []


def test_jobs_slurm_does_not_know_are_left_alone(ctl, cluster):
    key = submit(ctl)
    del cluster.jobs['101']
    assert ctl.poll() == [] and ctl.registry.get(key)['state'] == 'submitted'


def test_sbatch_garbage_output_is_an_error(tmp_path):
    with pytest.raises(SlurmError):
        Slurm(lambda argv: 'Submitted batch job soon').submit(tmp_path / 'x')


def test_registry_survives_a_new_controller(ctl, cluster, tmp_path):
    key = submit(ctl)
    again = JobController(tmp_path, slurm=Slurm(cluster))
    assert [j['key'] for j in again.registry.active()] == [key]


def test_snapshot_exports_exactly_one_commit(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    run = lambda *a: subprocess.run(['git', '-C', str(repo), *a], check=True, capture_output=True)
    run('init', '-q')
    run('config', 'user.email', 'a@b.c'); run('config', 'user.name', 'n')
    (repo / 'a.py').write_text('one'); run('add', '.'); run('commit', '-qm', 'one')
    commit = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (repo / 'a.py').write_text('two'); run('commit', '-qam', 'two')
    snapshot(repo, commit, tmp_path / 'snap')
    assert (tmp_path / 'snap' / 'a.py').read_text() == 'one'
