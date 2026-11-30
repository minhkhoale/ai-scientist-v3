"""Keep the living report in step with jobs, with no model call.

A job joins an experiment by carrying `experiment_id` in its spec. A finished job may write the JSON file named
by `result_path`: `{"metrics": {...}, "verdict": "supported|refuted|inconclusive"}`. Without a verdict the
experiment stays RUNNING and the agent is asked for one; the sink never guesses a verdict from free text.
"""
import json
from pathlib import Path

from . import report
from .experiments import VERDICTS


class ReportSink:
    def __init__(self, report_dir):
        self.dir = Path(report_dir)

    def on_submit(self, job):
        exp_id = job['spec'].get('experiment_id')
        if exp_id:
            report.set_status(self.dir, exp_id, 'RUNNING')

    def on_event(self, event, job):
        """Returns True when the report changed, so callers can log it."""
        exp_id = job['spec'].get('experiment_id')
        if not exp_id or event['kind'] == 'retried':
            return False
        common = dict(job_id=job['slurm_id'], commit=job['commit_id'])
        if event['kind'] == 'failed':
            metrics = {'state': job['state'], 'failure_class': event['failure_class'], 'exit_code': job['exit_code']}
            report.record_result(self.dir, exp_id, 'FAILED', metrics=metrics, files=[job['log_path']], **common)
            return True
        data = self._result(job)
        verdict = data.get('verdict', '')
        if verdict not in VERDICTS or not data.get('metrics'):
            return False
        report.record_result(self.dir, exp_id, 'DONE', metrics=data['metrics'], verdict=verdict,
                             files=[job['result_path'], job['log_path']], **common)
        return True

    @staticmethod
    def _result(job):
        try:
            data = json.loads(Path(job['result_path']).read_text())
        except (OSError, ValueError, TypeError):
            return {}
        return data if isinstance(data, dict) and isinstance(data.get('metrics', {}), dict) else {}
