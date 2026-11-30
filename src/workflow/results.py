"""Read what `agsci investigate` left behind: one record per attempt, with the scores the harness measured."""
import json
import math
from pathlib import Path


def _json(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _best_program(experiment_dir):
    """The correct program with the highest combined_score in an attempt's idea directory."""
    best = None
    for metrics_path in sorted(Path(experiment_dir).glob('program_*/metrics.json')):
        metrics, correct = _json(metrics_path), _json(metrics_path.parent / 'correct.json')
        score = (metrics or {}).get('combined_score')
        if not metrics or not (correct or {}).get('correct') or not isinstance(score, (int, float)) or not math.isfinite(score):
            continue
        if best is None or score > best['score']:
            best = {'program': metrics_path.parent.name, 'score': float(score), 'metrics': metrics,
                    'metrics_path': str(metrics_path)}
    return best


def collect_attempts(investigation_dir):
    """Attempts in order, each with its best correct program (or None)."""
    path = Path(investigation_dir) / 'attempts_history.jsonl'
    try:
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    except OSError:
        return []
    attempts = []
    for row in rows:
        best = _best_program(row['experiment_dir']) if row.get('experiment_dir') else None
        attempts.append({'idea_id': row.get('idea_id', ''), 'attempt_id': row.get('attempt_id', ''),
                         'status': row.get('attempt_status', ''), 'best': best,
                         'wrapper_log': row.get('wrapper_output_log', '')})
    return attempts


def find_investigation(path):
    """`path` itself when it holds attempts_history.jsonl, else the newest investigation dir below it."""
    path = Path(path)
    if (path / 'attempts_history.jsonl').exists():
        return path
    found = sorted(path.glob('*/*/*/investigation/attempts_history.jsonl'), key=lambda p: p.parent.parent.name)
    if not found:
        raise FileNotFoundError(f'no investigation results under {path}')
    return found[-1].parent
