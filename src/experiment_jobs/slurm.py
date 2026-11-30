"""Thin Slurm client: submit with sbatch, read state with sacct and squeue. The runner is injectable for tests."""
import shlex
import subprocess
from pathlib import Path

from .states import normalize


class SlurmError(RuntimeError):
    pass


def _run(argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise SlurmError(f'{argv[0]} failed: {result.stderr.strip() or result.stdout.strip()}')
    return result.stdout


def sbatch_script(spec, *, job_name, log_path, snapshot_dir, resume):
    """Text of the batch script. The job runs from an immutable snapshot, never from the live branch."""
    lines = ['#!/bin/bash', f'#SBATCH --job-name={job_name}', f'#SBATCH --output={log_path}', '#SBATCH --requeue',
             '#SBATCH --signal=B:USR1@120']
    for flag, key in (('partition', 'partition'), ('account', 'account'), ('qos', 'qos'), ('time', 'time'), ('mem', 'mem'),
                      ('cpus-per-task', 'cpus')):
        if spec.get(key):
            lines.append(f'#SBATCH --{flag}={spec[key]}')
    if spec.get('gres'):
        lines.append(f"#SBATCH --gres={spec['gres']}")
    env = {'AGSCI_RESUME': '1' if resume else '0', 'AGSCI_CKPT_DIR': spec.get('checkpoint_dir', ''),
           'AGSCI_HEARTBEAT': spec.get('heartbeat', ''), **spec.get('env', {})}
    lines += ['set -euo pipefail', f'cd {shlex.quote(str(snapshot_dir))}']
    lines += [f'export {name}={shlex.quote(str(value))}' for name, value in env.items()]
    lines.append('exec ' + ' '.join(shlex.quote(str(part)) for part in spec['command']))
    return '\n'.join(lines) + '\n'


class Slurm:
    def __init__(self, run=_run):
        self._run = run

    def submit(self, script_path):
        out = self._run(['sbatch', '--parsable', str(Path(script_path))]).strip()
        job_id = out.split(';')[0]
        if not job_id.isdigit():
            raise SlurmError(f'unexpected sbatch output: {out!r}')
        return job_id

    def states(self, job_ids):
        """Map slurm job id to (state, exit_code, elapsed). Jobs Slurm no longer knows are omitted."""
        ids = [str(i) for i in job_ids]
        if not ids:
            return {}
        found = {}
        out = self._run(['sacct', '-X', '-n', '-P', '-j', ','.join(ids), '--format=JobID,State,ExitCode,Elapsed'])
        for line in out.splitlines():
            parts = line.split('|')
            if len(parts) >= 4 and parts[0] in ids:
                found[parts[0]] = (normalize(parts[1]), parts[2], parts[3])
        missing = [i for i in ids if i not in found]
        if missing:
            out = self._run(['squeue', '-h', '-j', ','.join(missing), '-o', '%i|%T'])
            for line in out.splitlines():
                parts = line.split('|')
                if len(parts) >= 2 and parts[0] in missing:
                    found[parts[0]] = (normalize(parts[1]), '', '')
        return found

    def cancel(self, job_id):
        self._run(['scancel', str(job_id)])
