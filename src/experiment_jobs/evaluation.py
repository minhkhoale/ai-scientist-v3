"""Run one harness evaluation as a batch job: submit, wait without a model, retry, reattach after a restart."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .controller import JobController, Policy
from .states import ACTIVE

_SECRET = re.compile(r'KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH', re.I)
POLL_SECONDS_DEFAULT = 30.0


@dataclass
class BatchRun:
    """The three fields the harness reads from a finished evaluation."""
    returncode: int | None
    timed_out: bool = False
    signum: int | None = None


def _hms(seconds):
    seconds = int(seconds)
    return f'{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}'


def _exit_code(text):
    head = (text or '').split(':')[0]
    return int(head) if head.isdigit() and int(head) else 1


def evaluation_spec(command, settings, environment, timeout_seconds):
    """Batch spec for an evaluator command. Secret-looking variables are never written to the script."""
    env = {k: v for k, v in environment.items()
           if os.environ.get(k) != v and not _SECRET.search(k) and not k.startswith('SLURM_')}
    return {'command': list(command), 'partition': settings.partition, 'account': settings.account, 'qos': settings.qos,
            'gres': settings.gres, 'cpus': settings.cpus, 'mem': settings.mem, 'time': _hms(timeout_seconds + 300),
            'resumable': False, 'env': env}


def run_batch_evaluation(command, *, cwd, settings, environment, timeout_seconds, jobs_root, candidate, stage,
                         commit_id, stdout_path, controller=None, poll_seconds=POLL_SECONDS_DEFAULT):
    """Reattach to a running evaluation job or submit one, and wait. Output is copied to `stdout_path`."""
    controller = controller or JobController(jobs_root, policy=Policy(max_running=64))
    existing = controller.find(candidate, stage)
    reattach = existing is not None and existing['state'] in ACTIVE
    key = existing['key'] if reattach else controller.submit(
        evaluation_spec(command, settings, environment, timeout_seconds), candidate=candidate, commit_id=commit_id,
        stage=stage, snapshot_dir=Path(cwd), attempts=(existing['attempts'] + 1) if existing else 1)
    try:
        job = controller.wait(key, timeout_seconds=timeout_seconds, poll_seconds=poll_seconds)
    except TimeoutError:
        _copy_log(controller.registry.get(key), stdout_path)
        return BatchRun(None, timed_out=True)
    _copy_log(job, stdout_path)
    if job['state'] == 'completed':
        return BatchRun(0)
    if job['state'] == 'timeout':
        return BatchRun(None, timed_out=True)
    if job['state'] == 'cancelled':
        return BatchRun(None, signum=15)
    return BatchRun(_exit_code(job['exit_code']))


def _copy_log(job, stdout_path):
    """Write the job log into the harness log without following a link planted in an agent-writable directory."""
    try:
        data = Path(job['log_path']).read_bytes()
    except OSError:
        data = f"no job log was produced at {job['log_path']}\n".encode()
    fd = os.open(stdout_path, os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
