"""Experiment records, the frozen preregistration, and amendments."""
import hashlib
import json
import re
from datetime import datetime, timezone

STATUSES = ('PENDING', 'RUNNING', 'DONE', 'FAILED', 'ABANDONED')
VERDICTS = ('supported', 'refuted', 'inconclusive')
FROZEN = ('claim', 'stages', 'metric', 'threshold', 'falsifier', 'cost_gpu_hours')
_NUMBER = re.compile(r'(?<![\w.])-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def experiment_from_proposal(index, row):
    """One required experiment per proposal, taken from its first experiment and falsifier."""
    bundle = row['bundle']
    first, falsifier = bundle['first_experiment'], bundle['falsifier']
    return {
        'id': f'X{index}', 'proposal_id': row['id'], 'gap_id': bundle.get('gap_id', ''), 'title': bundle['title'],
        'claim': bundle['statement'], 'stages': first.get('scale', ''), 'metric': falsifier.get('measurement', ''),
        'threshold': first.get('success_criterion', ''), 'falsifier': falsifier.get('description', ''),
        'cost_gpu_hours': str(first.get('compute_estimate_gpu_hours', '')),
        'status': 'PENDING', 'verdict': '', 'evidence': [], 'updated': now()}


def frozen_view(experiments):
    return [{'id': e['id'], **{k: e[k] for k in FROZEN}} for e in experiments]


def prereg_hash(experiments):
    data = json.dumps(frozen_view(experiments), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def numbers(text):
    """Every number written in a text, as floats, so 0.50 and .5 match."""
    values = set()
    for token in _NUMBER.findall(text.replace(',', '')):
        try:
            values.add(float(token))
        except ValueError:
            pass
    return values


def check_narrative(narrative, allowed_texts):
    """A narrative may only contain numbers that appear in the recorded evidence."""
    allowed = set()
    for text in allowed_texts:
        allowed |= numbers(str(text))
    extra = sorted(numbers(narrative) - allowed)
    if extra:
        raise ValueError('narrative has numbers absent from the evidence: ' + ', '.join(f'{x:g}' for x in extra))
