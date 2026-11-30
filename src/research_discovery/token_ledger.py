"""Per-stage token estimates for research-discovery role calls.

Agents rarely report usage, so the ledger counts characters: one token per four characters.
It records only calls the run actually made. Steps reused from a checkpoint cost nothing.
"""
import json
import math
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write

CHARS_PER_TOKEN = 4
EVENTS = 'token_usage.jsonl'
SUMMARY = 'token_usage.json'


def estimate_tokens(text):
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def _reported_tokens(directory):
    """Tokens the agent reported in the last usage line of agent.log, or None when it reported none."""
    try:
        lines = (Path(directory) / 'agent.log').read_text(errors='replace').splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if line.startswith('{"usage"'):
            try:
                usage = json.loads(line)['usage']
            except ValueError:
                return None
            total = usage.get('totalTokens') or 0
            return total if usage.get('usageStatus') != 'missing' and total > 0 else None
    return None


def _new_stage():
    return {'calls': 0, 'failed_calls': 0, 'reused_steps': 0, 'prompt_tokens': 0,
            'output_tokens': 0, 'estimated_tokens': 0, 'reported_tokens': 0}


def summarize(events, reused=None):
    """Fold events into per-stage totals. `reused` maps stage to checkpoint hits in this session."""
    stages = {}
    for event in events:
        stage = stages.setdefault(event['stage'], _new_stage())
        stage['calls'] += 1
        stage['failed_calls'] += event['status'] == 'failed'
        stage['prompt_tokens'] += event['prompt_tokens']
        stage['output_tokens'] += event['output_tokens']
        stage['reported_tokens'] += event.get('reported_tokens') or 0
    for name, count in (reused or {}).items():
        stages.setdefault(name, _new_stage())['reused_steps'] = count
    for stage in stages.values():
        stage['estimated_tokens'] = stage['prompt_tokens'] + stage['output_tokens']
    totals = {key: sum(stage[key] for stage in stages.values()) for key in _new_stage()}
    return {'method': f'characters / {CHARS_PER_TOKEN}; output counts the result object, not hidden reasoning or tool reads',
            'stages': stages, 'total': totals}


class TokenLedger:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._lock = threading.Lock()
        self._reused: dict[str, int] = {}
        self._events: list[dict] = []
        try:
            self._events = [json.loads(line) for line in (self.root / EVENTS).read_text().splitlines() if line.strip()]
        except FileNotFoundError:
            pass

    def record(self, stage, step, prompt, raw, directory):
        """Record one real model call. A result that is not an object counts as a failed call."""
        ok = isinstance(raw, dict)
        event = {'at': datetime.now(timezone.utc).isoformat(), 'stage': stage, 'step': step,
                 'status': 'ok' if ok else 'failed', 'prompt_tokens': estimate_tokens(prompt),
                 'output_tokens': estimate_tokens(json.dumps(raw, ensure_ascii=False)) if ok else 0,
                 'reported_tokens': _reported_tokens(directory)}
        with self._lock:
            self._events.append(event)
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / EVENTS).open('a') as stream:
                stream.write(json.dumps(event) + '\n')
            self._write()

    def reuse(self, stage):
        with self._lock:
            self._reused[stage] = self._reused.get(stage, 0) + 1

    def summary(self):
        with self._lock:
            return summarize(self._events, self._reused)

    def _write(self):
        _atomic_write(self.root / SUMMARY, (json.dumps(summarize(self._events, self._reused), indent=2) + '\n').encode())

    def lines(self):
        data = self.summary()
        rows = [f"  {name}: {s['calls']} calls, ~{s['prompt_tokens']:,} prompt + ~{s['output_tokens']:,} result tokens"
                + (f", {s['failed_calls']} failed" if s['failed_calls'] else '')
                + (f", {s['reused_steps']} reused" if s['reused_steps'] else '')
                for name, s in data['stages'].items()]
        total = data['total']
        return [*rows, f"  total: {total['calls']} calls, ~{total['estimated_tokens']:,} tokens (estimate)"]


def main(argv=None):
    """Print the stage totals of a run, also while it is still running: python -m ... <run dir>."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print('usage: python -m src.research_discovery.token_ledger RUN_DIR', file=sys.stderr)
        return 2
    ledger = TokenLedger(Path(args[0]))
    if not ledger._events:
        print('no model calls recorded yet', file=sys.stderr)
        return 1
    print('\n'.join(ledger.lines()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
