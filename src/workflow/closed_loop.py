"""Resumable closed-loop experiment engine: setup -> run -> sync -> report -> diagnose -> fix -> rerun."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from src.living_report import report
from .bootstrap import FIX_BRIEF_FILE, init_task_from_report, inject_fix_brief
from .diagnose import diagnose_round
from .results import find_investigation
from .runner import run_command
from .sync import DEFAULT_REFRESH_SECTIONS, refresh_report_prose, sync_metrics_file, sync_report

LOOP_STATE = 'loop_state.json'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def load_loop_spec(path):
    """Load and validate a closed-loop JSON specification."""
    data = json.loads(Path(path).read_text())
    for required in ('report_dir', 'experiment_id', 'task_dir', 'root', 'baseline'):
        if required not in data:
            raise ValueError(f'loop spec missing required field {required!r}')
    mode = data.get('mode', 'investigation')
    if mode not in ('investigation', 'command'):
        raise ValueError(f'loop mode must be investigation or command; got {mode!r}')
    if mode == 'command' and not data.get('run_command'):
        raise ValueError('mode=command requires a non-empty run_command list')
    max_rounds = int(data.get('max_rounds', 3))
    if max_rounds < 1:
        raise ValueError('max_rounds must be >= 1')
    return data


class ClosedLoop:
    """Autonomous experiment loop tying setup, execution, living report updates, diagnosis, and retries together."""

    def __init__(self, spec, *, runner=run_command, diagnose_fn=diagnose_round, refresh_fn=refresh_report_prose):
        self.spec = spec
        self.root = Path(spec['root']).resolve()
        self.report_dir = Path(spec['report_dir']).resolve()
        self.task_dir = Path(spec['task_dir']).resolve()
        self.experiment_id = str(spec['experiment_id'])
        self.mode = spec.get('mode', 'investigation')
        self.baseline = float(spec['baseline'])
        self.margin = float(spec.get('margin', 8.0))
        self.higher_is_better = bool(spec.get('higher_is_better', True))
        self.max_rounds = int(spec.get('max_rounds', 3))
        self.auto_amend = bool(spec.get('auto_amend', True))
        self.rewrite_report = bool(spec.get('rewrite_report', False))
        self.refresh_sections = tuple(spec.get('refresh_sections') or DEFAULT_REFRESH_SECTIONS)
        self.runner = runner
        self.diagnose_fn = diagnose_fn
        self.refresh_fn = refresh_fn
        self.state_path = self.root / LOOP_STATE

    def state(self):
        try:
            return json.loads(self.state_path.read_text())
        except FileNotFoundError:
            return {'experiment_id': self.experiment_id, 'status': 'pending', 'setup_done': False, 'rounds': []}

    def _save(self, state):
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.state_path, (json.dumps(state, indent=2, ensure_ascii=False) + '\n').encode())

    def _env(self, extra=None):
        env = dict(self.spec.get('env') or {})
        slurm = self.spec.get('slurm') or {}
        if slurm:
            mapping = {
                'launcher': 'AGSCI_EVAL_LAUNCHER',
                'jobid': 'AGSCI_EVAL_SLURM_JOBID',
                'partition': 'AGSCI_EVAL_SLURM_PARTITION',
                'account': 'AGSCI_EVAL_SLURM_ACCOUNT',
                'qos': 'AGSCI_EVAL_SLURM_QOS',
                'gres': 'AGSCI_EVAL_SLURM_GRES',
                'cpus': 'AGSCI_EVAL_SLURM_CPUS',
                'mem': 'AGSCI_EVAL_SLURM_MEM',
                'extra_args': 'AGSCI_EVAL_SLURM_EXTRA_ARGS',
            }
            for key, var in mapping.items():
                val = slurm.get(key)
                if val is not None and str(val) != '':
                    env[var] = str(val)
        if extra:
            env.update(extra)
        return env or None

    def _format_cmd(self, cmd, values):
        return [str(part).format(**values) for part in cmd]

    def _ensure_setup(self, state):
        if state.get('setup_done') and (self.task_dir / 'task.md').exists():
            return 0
        init_task_from_report(
            self.report_dir,
            self.experiment_id,
            self.task_dir,
            codebase_dir=self.spec.get('codebase_dir') or None,
            python_bin=self.spec.get('python_bin') or None,
            setup_command=self.spec.get('setup_command', ''),
            smoke_command=' '.join(self.spec['smoke_command']) if isinstance(self.spec.get('smoke_command'), list)
            else str(self.spec.get('smoke_command', '')),
            extra_notes=self.spec.get('extra_notes', ''),
        )
        setup_script = self.task_dir / 'setup.py'
        if setup_script.is_file():
            log = self.root / 'logs' / 'setup.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            py = str(self.spec.get('python_bin') or sys.executable)
            code = self.runner([py, str(setup_script), '--args', '{}'], str(self.task_dir), log, env=self._env())
            if code != 0:
                state['setup_error'] = f'setup.py exited with code {code} (see {log})'
                self._save(state)
                return code
        state['setup_done'] = True
        state['setup_at'] = _now()
        self._save(state)
        return 0

    def _default_investigation_cmd(self, values):
        cmd = [
            sys.executable, '-m', 'src.agsci.main', 'investigate',
            f"task.dir={self.task_dir}",
            f"results.dir={values['results_dir']}",
            'execution.containerize=false',
        ]
        if self.spec.get('draft_task_if_missing', False):
            cmd.append('execution.draft_task_if_missing=true')
        for override in self.spec.get('investigate_overrides') or []:
            cmd.append(str(override).format(**values))
        return cmd

    def _sync_round(self, round_index, round_dir, results_dir, metrics_path, correct_path, run_code, run_log):
        job_id = f'round_{round_index}'
        if self.mode == 'investigation':
            inv_dir = None
            try:
                inv_dir = find_investigation(results_dir)
            except FileNotFoundError:
                inv_dir = None
            if inv_dir is not None:
                recorded, _ = sync_report(
                    self.report_dir, inv_dir, baseline=self.baseline, margin=self.margin,
                    experiment_id=self.experiment_id, higher_is_better=self.higher_is_better,
                )
                if recorded:
                    return inv_dir
            report.record_result(
                self.report_dir, self.experiment_id, 'FAILED',
                metrics={'run_exit_code': run_code}, job_id=job_id, files=[str(run_log)],
            )
            return inv_dir

        if metrics_path.is_file():
            sync_metrics_file(
                self.report_dir, self.experiment_id, metrics_path, baseline=self.baseline, margin=self.margin,
                job_id=job_id, higher_is_better=self.higher_is_better,
                correct_path=correct_path if correct_path.is_file() else None,
            )
        else:
            report.record_result(
                self.report_dir, self.experiment_id, 'FAILED',
                metrics={'run_exit_code': run_code, 'missing_metrics': 1}, job_id=job_id, files=[str(run_log)],
            )
        return None

    def run(self):
        """Execute rounds until accepted, cleanly refuted, or max_rounds exhausted. Returns 0 on clean stop else 1."""
        state = self.state()
        if state.get('status') in ('accepted', 'refuted'):
            return 0

        setup_code = self._ensure_setup(state)
        if setup_code != 0:
            state['status'] = 'setup_failed'
            self._save(state)
            return 1

        start_round = len(state['rounds']) + 1
        for round_index in range(start_round, self.max_rounds + 1):
            round_dir = self.root / 'rounds' / f'round_{round_index}'
            round_dir.mkdir(parents=True, exist_ok=True)
            results_dir = round_dir / 'results'
            metrics_path = round_dir / 'metrics.json'
            correct_path = round_dir / 'correct.json'
            run_log = round_dir / 'run.log'
            values = {
                'round': round_index,
                'root': str(self.root),
                'round_dir': str(round_dir),
                'results_dir': str(results_dir),
                'task_dir': str(self.task_dir),
                'report_dir': str(self.report_dir),
                'metrics_path': str(metrics_path),
                'correct_path': str(correct_path),
                'fix_brief': str(self.task_dir / FIX_BRIEF_FILE),
                'python': str(self.spec.get('python_bin') or sys.executable),
                'experiment_id': self.experiment_id,
            }

            report.set_status(self.report_dir, self.experiment_id, 'RUNNING')
            env = self._env({'AGSCI_LOOP_ROUND': str(round_index), 'AGSCI_EXPERIMENT_ID': self.experiment_id})

            # Optional fast smoke gate before full run.
            smoke_failed = False
            smoke_cmd = self.spec.get('smoke_command')
            if isinstance(smoke_cmd, list) and smoke_cmd:
                smoke_log = round_dir / 'smoke.log'
                smoke_code = self.runner(self._format_cmd(smoke_cmd, values), str(self.task_dir), smoke_log, env=env)
                if smoke_code != 0:
                    smoke_failed = True
                    run_code = smoke_code
                    run_log = smoke_log
                    report.record_result(
                        self.report_dir, self.experiment_id, 'FAILED',
                        metrics={'smoke_exit_code': smoke_code}, job_id=f'round_{round_index}_smoke',
                        files=[str(smoke_log)],
                    )

            inv_dir = None
            if not smoke_failed:
                cmd = (self._format_cmd(self.spec['run_command'], values)
                       if self.mode == 'command' else self._default_investigation_cmd(values))
                cwd = str(self.spec.get('cwd') or self.task_dir)
                run_code = self.runner(cmd, cwd, run_log, env=env)
                inv_dir = self._sync_round(round_index, round_dir, results_dir, metrics_path, correct_path, run_code, run_log)

            verify_problems = report.verify(self.report_dir)
            refreshed = {}
            if self.rewrite_report:
                refreshed = self.refresh_fn(
                    self.report_dir,
                    sections=self.refresh_sections,
                    agent=self.spec.get('agent', 'codex'),
                    model=self.spec.get('model'),
                    reasoning_effort=self.spec.get('reasoning_effort'),
                    polish=bool(self.spec.get('polish', False)),
                )

            diagnosis = self.diagnose_fn(
                self.report_dir,
                self.experiment_id,
                investigation_dir=inv_dir,
                runner_log=run_log,
                metrics_path=metrics_path if metrics_path.is_file() else None,
                out_dir=round_dir,
                agent=self.spec.get('diagnose_agent'),
                model=self.spec.get('diagnose_model') or self.spec.get('model'),
                reasoning_effort=self.spec.get('reasoning_effort'),
            )

            applied_amendments = []
            if diagnosis['action'] == 'amend_and_rerun' and self.auto_amend:
                for item in diagnosis.get('amendments') or []:
                    aid = report.amend(self.report_dir, self.experiment_id, item['field'], item['new'], item['reason'])
                    applied_amendments.append(aid)

            round_record = {
                'round': round_index,
                'finished': _now(),
                'smoke_failed': smoke_failed,
                'run_exit_code': run_code,
                'run_log': str(run_log),
                'verify_problems': verify_problems,
                'refreshed_sections': refreshed,
                'diagnosis': diagnosis,
                'applied_amendments': applied_amendments,
            }
            state['rounds'].append(round_record)

            action = diagnosis['action']
            if action == 'accept':
                state['status'] = 'accepted'
                self._save(state)
                return 0
            if action == 'stop_refuted':
                state['status'] = 'refuted'
                self._save(state)
                return 0

            # Prepare fix brief for the next round (if another round remains).
            brief_path = inject_fix_brief(self.task_dir, round_index, diagnosis)
            round_record['fix_brief'] = str(brief_path)
            if round_index < self.max_rounds:
                fix_cmd = self.spec.get('fix_command')
                if isinstance(fix_cmd, list) and fix_cmd:
                    fix_log = round_dir / 'fix.log'
                    fix_code = self.runner(self._format_cmd(fix_cmd, values), str(self.task_dir), fix_log, env=env)
                    round_record['fix_exit_code'] = fix_code
                    round_record['fix_log'] = str(fix_log)
            state['status'] = 'retrying' if round_index < self.max_rounds else 'max_rounds_reached'
            self._save(state)

        return 1
