"""agsci workflow: ideate, plan the report, run experiments, and sync results, resumably."""
import argparse
import json
import sys
from pathlib import Path

from src.living_report import report
from .results import find_investigation
from .runner import Workflow, load_workflow
from .sync import sync_report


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
    sync = subs.add_parser('sync', help='Fill the living report from investigation results')
    sync.add_argument('report_dir', type=Path)
    sync.add_argument('investigation_dir', type=Path)
    sync.add_argument('--baseline', type=float, required=True)
    sync.add_argument('--margin', type=float, default=8.0)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == 'sync':
            recorded, unmatched = sync_report(args.report_dir, find_investigation(args.investigation_dir), baseline=args.baseline, margin=args.margin)
            print(f"recorded: {', '.join(recorded) or 'none'}; unmatched attempts: {len(unmatched)}")
            problems = report.verify(args.report_dir)
            print('\n'.join(problems) or 'report verify: ok')
            return 1 if problems else 0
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
