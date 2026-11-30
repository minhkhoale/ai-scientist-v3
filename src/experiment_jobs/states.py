"""Slurm states mapped to the few states the controller reasons about."""
import re

TERMINAL = ('completed', 'failed', 'timeout', 'oom', 'cancelled', 'node_fail', 'preempted')
ACTIVE = ('submitted', 'queued', 'running')
INFRASTRUCTURE = ('node_fail', 'preempted')

_MAP = {'PENDING': 'queued', 'CONFIGURING': 'queued', 'REQUEUED': 'queued', 'RESIZING': 'queued', 'SUSPENDED': 'queued',
        'RUNNING': 'running', 'COMPLETING': 'running', 'COMPLETED': 'completed', 'FAILED': 'failed',
        'TIMEOUT': 'timeout', 'DEADLINE': 'timeout', 'OUT_OF_MEMORY': 'oom', 'CANCELLED': 'cancelled',
        'NODE_FAIL': 'node_fail', 'BOOT_FAIL': 'node_fail', 'PREEMPTED': 'preempted'}

_FAILURES = (
    ('import_error', re.compile(r'ModuleNotFoundError|ImportError|SyntaxError|IndentationError')),
    ('oom', re.compile(r'CUDA out of memory|OutOfMemoryError|MemoryError|RESOURCE_EXHAUSTED.*memory|Killed')),
    ('numerical', re.compile(r'\bnan\b|\bNaN\b|inf loss|diverg', re.I)),
    ('test_failure', re.compile(r'AssertionError|\d+ failed|FAILED tests?/')),
    ('environment', re.compile(r'No such file or directory|command not found|CUDA error|no CUDA|libcudnn|GLIBC')))


def normalize(slurm_state):
    """`CANCELLED by 123` and `FAILED+` style states reduce to their first word."""
    word = re.split(r'[\s+]', slurm_state.strip().upper(), maxsplit=1)[0]
    return _MAP.get(word, 'unknown')


def classify_failure(state, log_tail):
    """Why a finished job did not succeed. Infrastructure classes never need the agent."""
    if state in INFRASTRUCTURE:
        return 'infrastructure'
    if state == 'oom':
        return 'oom'
    if state == 'timeout':
        return 'timeout'
    if state == 'cancelled':
        return 'cancelled'
    for name, pattern in _FAILURES:
        if pattern.search(log_tail):
            return name
    return 'unknown_error'
