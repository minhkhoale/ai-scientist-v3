"""Submit jobs, watch them without a model, retry infrastructure failures, and say when the agent is needed."""
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .registry import JobRegistry
from .slurm import Slurm, sbatch_script
from .states import ACTIVE, INFRASTRUCTURE, TERMINAL, classify_failure


@dataclass(frozen=True)
class Policy:
    max_running: int = 4
    max_attempts: int = 3
    tail_lines: int = 40
    tail_chars: int = 4000
    result_chars: int = 4000


def snapshot(repo, commit_id, dest):
    """Export one commit into dest so later edits to the branch cannot change a running job."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(['git', '-C', str(repo), 'archive', commit_id], capture_output=True, check=True)
    subprocess.run(['tar', '-x', '-C', str(dest)], input=archive.stdout, check=True)


class JobController:
    def __init__(self, root, *, slurm=None, policy=Policy(), snapshot_fn=snapshot, on_submit=None, on_event=None):
        self.root = Path(root)
        self.registry = JobRegistry(self.root / 'jobs.sqlite')
        self.slurm = slurm or Slurm()
        self.policy = policy
        self._snapshot = snapshot_fn
        self._on_submit = on_submit or (lambda job: None)
        self._on_event = on_event or (lambda event, job: None)

    def submit(self, spec, *, candidate, commit_id, stage, repo=None, snapshot_dir=None, attempts=1, resume=False, parent_key=None):
        if len(self.registry.active()) >= self.policy.max_running:
            raise RuntimeError(f'{self.policy.max_running} jobs already active')
        name = f'{candidate}-{stage}-a{attempts}'
        work = self.root / 'jobs' / name
        work.mkdir(parents=True, exist_ok=True)
        if snapshot_dir is None:
            snapshot_dir = work / 'code'
            self._snapshot(repo, commit_id, snapshot_dir)
        log_path = work / 'slurm.out'
        spec = {**spec, 'snapshot_dir': str(snapshot_dir)}
        script = work / 'job.sbatch'
        script.write_text(sbatch_script(spec, job_name=name, log_path=log_path, snapshot_dir=snapshot_dir, resume=resume))
        slurm_id = self.slurm.submit(script)
        key = self.registry.add(slurm_id=slurm_id, candidate=candidate, commit_id=commit_id, stage=stage, spec=spec,
                                log_path=log_path, attempts=attempts, resume=resume, parent_key=parent_key,
                                result_path=spec.get('result_path', ''))
        self._on_submit(self.registry.get(key))
        return key

    def poll(self, keys=None):
        """One pass over active jobs (only `keys` when given). Returns events; `needs_agent` marks the only
        ones worth a model turn."""
        active = [j for j in self.registry.active() if keys is None or j['key'] in keys]
        states = self.slurm.states([j['slurm_id'] for j in active])
        events = []
        for job in active:
            seen = states.get(job['slurm_id'])
            if seen is None:
                continue
            state, exit_code, elapsed = seen
            if state == 'unknown':
                continue
            if state == job['state']:
                self.registry.update(job['key'], exit_code=exit_code, elapsed=elapsed)
                continue
            self.registry.update(job['key'], state=state, exit_code=exit_code, elapsed=elapsed)
            if state in TERMINAL:
                event = self._finish(self.registry.get(job['key']))
                events.append(event)
                self._on_event(event, self.registry.get(job['key']))
        return events

    def _tail(self, job):
        try:
            lines = Path(job['log_path']).read_text(errors='replace').splitlines()[-self.policy.tail_lines:]
        except OSError:
            return ''
        return '\n'.join(lines)[-self.policy.tail_chars:]

    def _finish(self, job):
        failure = '' if job['state'] == 'completed' else classify_failure(job['state'], self._tail(job))
        self.registry.update(job['key'], failure_class=failure)
        resumable = job['state'] in INFRASTRUCTURE or (job['state'] == 'timeout' and job['spec'].get('resumable'))
        if resumable and job['attempts'] < self.policy.max_attempts:
            retry = self.submit(job['spec'], candidate=job['candidate'], commit_id=job['commit_id'], stage=job['stage'],
                                snapshot_dir=job['spec']['snapshot_dir'], attempts=job['attempts'] + 1, resume=True,
                                parent_key=job['key'])
            self.registry.update(job['key'], notified=1)
            return {'kind': 'retried', 'job': job['key'], 'retry': retry, 'failure_class': failure, 'needs_agent': False}
        return {'kind': 'finished' if not failure else 'failed', 'job': job['key'], 'failure_class': failure,
                'needs_agent': True}

    def packet(self, key):
        """What the agent sees for one finished job: capped, with full logs left on disk."""
        job = self.registry.get(key)
        result = ''
        if job['result_path']:
            try:
                result = Path(job['result_path']).read_text(errors='replace')[:self.policy.result_chars]
            except OSError:
                result = ''
        return {'job': key, 'candidate': job['candidate'], 'commit': job['commit_id'], 'stage': job['stage'],
                'state': job['state'], 'failure_class': job['failure_class'], 'exit_code': job['exit_code'],
                'elapsed': job['elapsed'], 'attempts': job['attempts'], 'log_tail': self._tail(job),
                'result': result, 'full_log': job['log_path']}

    def acknowledge(self, key):
        self.registry.update(key, notified=1)

    def pending_for_agent(self):
        return [j for j in self.registry.unnotified_finished()]

    def find(self, candidate, stage):
        """The newest job chain head for a candidate and stage, so a restarted harness reattaches, not resubmits."""
        matches = [j for j in self.registry.all() if j['candidate'] == candidate and j['stage'] == stage]
        return matches[-1] if matches else None

    def wait(self, key, *, timeout_seconds, poll_seconds=30.0, sleep=time.sleep, clock=time.monotonic):
        """Block, with no model call, until the job and any automatic retries end. Cancels on timeout.

        Returns the last job record. Raises TimeoutError after cancelling the job.
        """
        deadline = clock() + timeout_seconds
        current = key
        while True:
            for event in self.poll(keys={current}):
                if event['job'] == current and event['kind'] == 'retried':
                    current = event['retry']
            job = self.registry.get(current)
            if job['state'] not in ACTIVE:
                return job
            if clock() >= deadline:
                self.slurm.cancel(job['slurm_id'])
                self.registry.update(current, state='cancelled', failure_class='timeout')
                raise TimeoutError(f'job {current} exceeded {timeout_seconds:.0f}s')
            sleep(poll_seconds)
