"""agsci workflow: ideate, plan the report, run experiments, sync results, and close the fix-rerun loop."""
import argparse
import json
import sys
from pathlib import Path

from src.living_report import report
from .bootstrap import init_task_from_report
from .closed_loop import ClosedLoop, load_loop_spec
from .diagnose import diagnose_round
from .results import find_investigation
from .runner import Workflow, load_workflow
from .sync import DEFAULT_REFRESH_SECTIONS, refresh_report_prose, sync_metrics_file, sync_report


def build_parser():
    parser = argparse.ArgumentParser(prog='agsci workflow')
    subs = parser.add_subparsers(dest='command', required=True)
    for name in ('run', 'status', 'approve'):
        sub = subs.add_parser(name)
        sub.add_argument('spec', type=Path, help='workflow.json')
        if name == 'run':
            sub.add_argument('--only', nargs='*')
            sub.add_argument('--force', nargs='*', default=[])
            sub.add_argument('--stop-after')
        if name == 'approve':
            sub.add_argument('stage')

    sync = subs.add_parser('sync', help='Fill the living report from investigation or runner results')
    sync.add_argument('report_dir', type=Path)
    sync.add_argument('investigation_dir', type=Path, help='investigation directory or standalone metrics.json')
    sync.add_argument('--baseline', type=float, required=True)
    sync.add_argument('--margin', type=float, default=8.0)
    sync.add_argument('--experiment', help='target experiment id (e.g. X1) instead of matching by proposal_id')
    sync.add_argument('--lower-is-better', action='store_true')
    sync.add_argument('--job-id', default='')
    sync.add_argument('--correct-file', type=Path)
    sync.add_argument('--rewrite', action='store_true', help='rewrite evidence-dependent report sections after syncing')
    sync.add_argument('--sections', nargs='*', default=list(DEFAULT_REFRESH_SECTIONS))
    sync.add_argument('--agent', default='codex')
    sync.add_argument('--model')
    sync.add_argument('--reasoning-effort')

    tinit = subs.add_parser('task-init', help='Generate a task scaffold (task.md, setup.py, .venv link) from a report')
    tinit.add_argument('report_dir', type=Path)
    tinit.add_argument('experiment', help='experiment id (e.g. X1)')
    tinit.add_argument('--out', type=Path, required=True, help='task directory to create')
    tinit.add_argument('--codebase', type=Path)
    tinit.add_argument('--python', dest='python_bin')
    tinit.add_argument('--setup-command', default='')
    tinit.add_argument('--smoke-command', default='')
    tinit.add_argument('--notes', default='')
    tinit.add_argument('--overwrite', action='store_true')

    diag = subs.add_parser('diagnose', help='Diagnose an experiment round and recommend accept/retry_fix/amend/stop')
    diag.add_argument('report_dir', type=Path)
    diag.add_argument('experiment', help='experiment id (e.g. X1)')
    diag.add_argument('--investigation', type=Path)
    diag.add_argument('--runner-log', type=Path)
    diag.add_argument('--metrics', type=Path)
    diag.add_argument('--out', type=Path, help='directory to write diagnosis.json and DIAGNOSIS.md')
    diag.add_argument('--agent', help='optional LLM agent for root-cause diagnosis (omit for deterministic rules)')
    diag.add_argument('--model')
    diag.add_argument('--reasoning-effort')

    loop = subs.add_parser('loop', help='Run the closed-loop experiment engine (setup -> run -> sync -> diagnose -> fix)')
    loop.add_argument('spec', type=Path, help='loop_spec.json')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == 'sync':
            higher = not args.lower_is_better
            if args.investigation_dir.is_file():
                if not args.experiment:
                    raise ValueError('--experiment is required when syncing a standalone metrics.json file')
                ev_id = sync_metrics_file(
                    args.report_dir, args.experiment, args.investigation_dir,
                    baseline=args.baseline, margin=args.margin, job_id=args.job_id,
                    higher_is_better=higher, correct_path=args.correct_file,
                )
                print(f"recorded: {args.experiment} ({ev_id})" if ev_id else 'recorded: none (already synced)')
            else:
                recorded, unmatched = sync_report(
                    args.report_dir, find_investigation(args.investigation_dir),
                    baseline=args.baseline, margin=args.margin,
                    experiment_id=args.experiment, higher_is_better=higher,
                )
                print(f"recorded: {', '.join(recorded) or 'none'}; unmatched attempts: {len(unmatched)}")
            if args.rewrite:
                counts = refresh_report_prose(
                    args.report_dir, sections=args.sections, agent=args.agent,
                    model=args.model, reasoning_effort=args.reasoning_effort,
                )
                print('rewrote: ' + (', '.join(f'{k}({v}w)' for k, v in counts.items()) or 'none'))
            problems = report.verify(args.report_dir)
            print('\n'.join(problems) or 'report verify: ok')
            return 1 if problems else 0

        if args.command == 'task-init':
            path = init_task_from_report(
                args.report_dir, args.experiment, args.out,
                codebase_dir=args.codebase, python_bin=args.python_bin,
                setup_command=args.setup_command, smoke_command=args.smoke_command,
                extra_notes=args.notes, overwrite=args.overwrite,
            )
            print(path)
            return 0

        if args.command == 'diagnose':
            inv = find_investigation(args.investigation) if args.investigation else None
            result = diagnose_round(
                args.report_dir, args.experiment, investigation_dir=inv,
                runner_log=args.runner_log, metrics_path=args.metrics,
                out_dir=args.out, agent=args.agent, model=args.model,
                reasoning_effort=args.reasoning_effort,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0

        if args.command == 'loop':
            loop = ClosedLoop(load_loop_spec(args.spec))
            code = loop.run()
            state = loop.state()
            print(f"loop {state['experiment_id']}: {state['status']} ({len(state['rounds'])} round(s))")
            return code

        workflow = Workflow(load_workflow(args.spec))
        if args.command == 'status':
            for name, status in workflow.status():
                print(f'{name}\t{status}')
            return 0
        if args.command == 'approve':
            workflow.approve(args.stage)
            return 0
        code = workflow.run(only=args.only, force=args.force, stop_after=args.stop_after)
        for name, status in workflow.status():
            print(f'{name}\t{status}')
        return code
    except (ValueError, KeyError, OSError) as exc:
        print(f'agsci workflow: {exc}', file=sys.stderr)
        return 2
