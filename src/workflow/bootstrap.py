"""Bootstrap runnable task directories from a living report and inject round-to-round fix briefs."""
import json
import os
import re
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from src.living_report import paper, report

META_FILE = 'task_meta.json'
FIX_BRIEF_FILE = 'fix_brief.md'
_DIAG_START = '<!-- agsci:diagnosis -->'
_DIAG_END = '<!-- /agsci:diagnosis -->'
_DIAG_BLOCK = re.compile(r'<!-- agsci:diagnosis -->.*?<!-- /agsci:diagnosis -->', re.S)


def _find_experiment(report_dir, experiment_id):
    experiments = json.loads((Path(report_dir) / report.EXPERIMENTS).read_text())
    for entry in experiments:
        if entry['id'] == experiment_id:
            return entry
    raise KeyError(f'unknown experiment {experiment_id!r} in {report_dir}')


def _find_proposal(context, proposal_id):
    for p in context.get('proposals') or []:
        if p.get('id') == proposal_id:
            return p
    return {}


def _render_task_md(entry, context, *, codebase_dir=None, python_bin=None, smoke_command='', extra_notes=''):
    proposal = _find_proposal(context, entry.get('proposal_id', ''))
    method_excerpt = (context.get('method_text') or context.get('derivation') or '')[:4000].strip()
    task_notes = (context.get('task_notes') or '').strip()
    first = proposal.get('first_experiment') or {}
    lines = [
        f"# Task: {entry['id']} — {entry['title']}",
        '',
        '## Goal',
        f"Test preregistered claim **{entry['id']}**: {entry['claim']}",
        '',
        '## Experiment Specification (Preregistered)',
        f"- **Experiment ID**: `{entry['id']}` (proposal `{entry.get('proposal_id', '')}`, gap `{entry.get('gap_id', '')}`)",
        f"- **Primary Metric**: {entry['metric']}",
        f"- **Success Threshold**: {entry['threshold']}",
        f"- **Falsifier**: {entry['falsifier']}",
        f"- **Scale / Stages**: {entry['stages'] or 'see task notes'}",
        f"- **Compute Budget (GPU-h)**: {entry['cost_gpu_hours'] or 'unspecified'}",
    ]
    if proposal.get('mechanism'):
        lines += ['', '## Proposed Mechanism', proposal['mechanism'].strip()]
    if first.get('description'):
        lines += ['', '## First Experiment Plan', first['description'].strip()]
    if method_excerpt:
        lines += ['', '## Method Context', method_excerpt]
    if task_notes:
        lines += ['', '## Task Notes', task_notes]
    if codebase_dir or python_bin or smoke_command:
        lines += ['', '## Codebase & Runtime']
        if codebase_dir:
            lines.append(f'- **Codebase directory**: `{Path(codebase_dir).resolve()}`')
        if python_bin:
            lines.append(f'- **Python interpreter**: `{python_bin}`')
        if smoke_command:
            lines.append(f'- **Fast smoke command**: `{smoke_command}`')
    if extra_notes:
        lines += ['', '## Additional Guidance', extra_notes.strip()]
    lines += [
        '',
        '## Rubrics',
        '- Report `combined_score` (finite float) and task-specific diagnostic metrics in `metrics.json`.',
        '- Set `correct: true` in `correct.json` only when all integrity checks pass and all logged metrics are finite.',
        '- Never fabricate metrics, skip negative controls, or leak held-out evaluation data.',
        '',
        '## Prior Round Diagnostics',
        _DIAG_START,
        'No prior rounds recorded yet.',
        _DIAG_END,
        '',
    ]
    return '\n'.join(lines)


def _write_setup_py(task_dir, setup_command):
    script = f"""#!/usr/bin/env python3
\"\"\"Auto-generated idempotent task setup script.\"\"\"
import argparse
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--args', default='{{}}')
    parser.parse_args()
    cmd = {setup_command!r}
    print(f'[setup.py] running: {{cmd}}', flush=True)
    proc = subprocess.run(cmd, shell=True)
    return proc.returncode


if __name__ == '__main__':
    sys.exit(main())
"""
    path = Path(task_dir) / 'setup.py'
    _atomic_write(path, script.encode())
    return path


def init_task_from_report(report_dir, experiment_id, task_dir, *, codebase_dir=None, python_bin=None,
                          setup_command='', smoke_command='', extra_notes='', overwrite=False):
    """Create a task scaffold (task.md, task_meta.json, optional .venv link and setup.py) from a living report."""
    report_dir = Path(report_dir).resolve()
    task_dir = Path(task_dir).resolve()
    task_dir.mkdir(parents=True, exist_ok=True)
    entry = _find_experiment(report_dir, experiment_id)
    ctx_path = report_dir / paper.CONTEXT
    context = json.loads(ctx_path.read_text()) if ctx_path.exists() else {}

    task_md = task_dir / 'task.md'
    if overwrite or not task_md.exists():
        content = _render_task_md(entry, context, codebase_dir=codebase_dir, python_bin=python_bin,
                                  smoke_command=smoke_command, extra_notes=extra_notes)
        _atomic_write(task_md, content.encode())

    if setup_command and (overwrite or not (task_dir / 'setup.py').exists()):
        _write_setup_py(task_dir, setup_command)

    if python_bin:
        py_path = Path(python_bin)
        venv_root = py_path.parent.parent if py_path.parent.name == 'bin' else None
        venv_link = task_dir / '.venv'
        if venv_root and venv_root.is_dir() and not venv_link.exists() and not venv_link.is_symlink():
            os.symlink(str(venv_root), str(venv_link))

    meta = {
        'report_dir': str(report_dir),
        'experiment_id': experiment_id,
        'proposal_id': entry.get('proposal_id', ''),
        'codebase_dir': str(Path(codebase_dir).resolve()) if codebase_dir else '',
        'python_bin': str(python_bin) if python_bin else '',
        'smoke_command': smoke_command,
    }
    _atomic_write(task_dir / META_FILE, (json.dumps(meta, indent=2) + '\n').encode())
    return task_md


def format_fix_brief(round_index, diagnosis):
    """Render a structured markdown fix brief from a validated diagnosis dict."""
    lines = [
        f'### Round {round_index} Diagnosis (`{diagnosis["action"]}` / `{diagnosis["category"]}`)',
        '',
        f'**Root cause:** {diagnosis["root_cause"]}',
    ]
    if diagnosis.get('evidence_summary'):
        lines += ['', f'**Observed evidence:** {diagnosis["evidence_summary"]}']
    steps = diagnosis.get('fix_instructions') or []
    if steps:
        lines += ['', '**Required fixes for the next round:**']
        lines += [f'{i}. {step}' for i, step in enumerate(steps, 1)]
    amendments = diagnosis.get('amendments') or []
    if amendments:
        lines += ['', '**Preregistration amendments applied:**']
        lines += [f"- `{a['field']}` -> `{a['new']}` ({a['reason']})" for a in amendments]
    lines += ['', f'**Starting point for next round:** `{diagnosis.get("continue_from", "best_program")}`']
    return '\n'.join(lines)


def inject_fix_brief(task_dir, round_index, diagnosis):
    """Persist fix_brief.md and update the Prior Round Diagnostics section in task.md."""
    task_dir = Path(task_dir)
    brief = format_fix_brief(round_index, diagnosis)
    brief_path = task_dir / FIX_BRIEF_FILE
    _atomic_write(brief_path, (brief + '\n').encode())

    task_md = task_dir / 'task.md'
    if task_md.exists():
        text = task_md.read_text()
        replacement = f'{_DIAG_START}\n{brief}\n{_DIAG_END}'
        if _DIAG_BLOCK.search(text):
            updated = _DIAG_BLOCK.sub(lambda _: replacement, text, count=1)
        else:
            updated = text.rstrip() + f'\n\n## Prior Round Diagnostics\n{replacement}\n'
        _atomic_write(task_md, updated.encode())
    return brief_path
