"""Run the research workflow stage by stage, resumably, with no model calls of its own."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

STATE = 'workflow_state.json'
DONE, FAILED, WAITING = 'done', 'failed', 'waiting_approval'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def load_workflow(path):
    data = json.loads(Path(path).read_text())
    names = [s['name'] for s in data['stages']]
    if len(set(names)) != len(names):
        raise ValueError('stage names must be unique')
    for stage in data['stages']:
        if not isinstance(stage.get('command'), list) or not stage['command']:
            raise ValueError(f"stage {stage['name']!r} needs a command list")
    return data


def run_command(command, cwd, log_path, env=None):
    environment = None if env is None else {**os.environ, **env}
    with open(log_path, 'ab') as log:
        return subprocess.run(command, cwd=cwd, env=environment, stdout=log, stderr=subprocess.STDOUT).returncode


class Workflow:
    def __init__(self, spec, *, runner=run_command):
        self.spec = spec
        self.root = Path(spec['root'])
        self.runner = runner
        self.state_path = self.root / STATE

    def state(self):
        try:
            return json.loads(self.state_path.read_text())
        except FileNotFoundError:
            return {}

    def _save(self, state):
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, indent=2) + '\n')

    def _format(self, text):
        return text.format(root=str(self.root), python=sys.executable)

    def _command(self, stage):
        return [self._format(part) for part in stage['command']]

    def approve(self, name):
        state = self.state()
        if name not in [s['name'] for s in self.spec['stages']]:
            raise KeyError(f'unknown stage {name!r}')
        state.setdefault(name, {})['approved'] = _now()
        self._save(state)

    def status(self):
        state = self.state()
        return [(s['name'], state.get(s['name'], {}).get('status', 'pending')) for s in self.spec['stages']]

    def run(self, *, only=None, force=(), stop_after=None):
        """Run stages in order. Done stages are skipped; a failure or an unapproved gate stops the run.

        Returns 0 when every selected stage is done, 1 after a failure, 3 when waiting for approval.
        """
        state = self.state()
        for stage in self.spec['stages']:
            name = stage['name']
            if only and name not in only:
                continue
            entry = state.setdefault(name, {})
            if entry.get('status') == DONE and name not in force:
                continue
            marker = stage.get('done_if_exists')
            if marker and Path(self._format(marker)).exists() and name not in force:
                entry.update(status=DONE, finished=_now(), exit_code=0, note=f'{marker} already exists')
                self._save(state)
                continue
            if stage.get('approval') and not entry.get('approved'):
                entry['status'] = WAITING
                self._save(state)
                return 3
            log = self.root / 'logs' / f'{name}.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            entry.update(status='running', started=_now(), log=str(log))
            self._save(state)
            extra = {'env': {k: self._format(v) for k, v in stage['env'].items()}} if stage.get('env') else {}
            code = self.runner(self._command(stage), stage.get('cwd') or str(self.root), log, **extra)
            entry.update(status=DONE if code == 0 else FAILED, finished=_now(), exit_code=code)
            self._save(state)
            if code != 0:
                return 1
            if stop_after == name:
                return 0
        return 0
