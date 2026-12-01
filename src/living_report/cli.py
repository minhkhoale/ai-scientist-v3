"""agsci report: create the living report before experiments and update it as results arrive."""
import argparse
import json
import sys
from pathlib import Path

from . import report


def _rows(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def build_parser():
    parser = argparse.ArgumentParser(prog='agsci report')
    subs = parser.add_subparsers(dest='command', required=True)
    init = subs.add_parser('init', help='Create REPORT.md from a proposal run, every experiment PENDING')
    init.add_argument('run_dir', type=Path, help='an agsci propose run directory')
    init.add_argument('--out', type=Path, required=True)
    init.add_argument('--title', required=True)
    init.add_argument('--ids', nargs='*', help='proposal ids to include (default: selected.jsonl, else all)')
    init.add_argument('--method-file', type=Path, help='your own method text to use instead of the proposals')
    init.add_argument('--paper', action='store_true', help='paper-like layout whose sections `report write` generates')
    init.add_argument('--spec', type=Path, help='outline JSON for --paper (default: the built-in paper outline)')
    init.add_argument('--task-notes', type=Path, help='notes on the task, baseline and metric, for the setup section')
    init.add_argument('--corpus-dir', type=Path, help='literature corpus (default: <run_dir>/literature)')
    create = subs.add_parser('create', help='Create a whole report from an idea: literature, gaps, derivation, design, paper')
    idea = create.add_mutually_exclusive_group(required=True)
    idea.add_argument('--idea')
    idea.add_argument('--idea-file', type=Path)
    create.add_argument('--out', type=Path, required=True)
    create.add_argument('--title', required=True)
    create.add_argument('--source', action='append', default=[], help='literature source, as for `agsci literature build`')
    create.add_argument('--corpus-dir', type=Path, help='an existing corpus instead of --source')
    create.add_argument('--lit-review', type=Path, help='a literature review manuscript to use as input')
    create.add_argument('--method-file', type=Path, help='your own method text; the derivation stage structures and checks it')
    create.add_argument('--task-notes', type=Path)
    create.add_argument('--gaps', type=Path, help='your own gaps JSON ({"gaps": [{id, statement, why_open, evidence}]})')
    create.add_argument('--glossary', type=Path, help='your own canonical glossary JSON ({"glossary": [{term, meaning, avoid}]})')
    create.add_argument('--agent', default='codex')
    create.add_argument('--model')
    create.add_argument('--reasoning-effort')
    create.add_argument('--review-agent', help='a different agent for the derivation review and the draft review')
    create.add_argument('--review-model')
    create.add_argument('--derive-rounds', type=int, default=1, help='max derive-review-revise rounds (stops early when verdict is ok and no checks fail)')
    create.add_argument('--polish', action='store_true', help='run a second clarity-editing pass on every generated section')
    create.add_argument('--polish-agent', help='a different agent for the clarity-editing pass (implies --polish)')
    create.add_argument('--polish-model')
    create.add_argument('--no-outline', action='store_true', help='skip planning the paragraph-by-paragraph section outline before writing')
    create.add_argument('--no-write', action='store_true', help='stop after the design; do not write the prose')
    write = subs.add_parser('write', help='Write the generated sections of a --paper report, with validation')
    write.add_argument('out', type=Path)
    write.add_argument('--agent', default='codex')
    write.add_argument('--model')
    write.add_argument('--reasoning-effort')
    write.add_argument('--only', nargs='*', help='section ids to (re)write')
    write.add_argument('--outline', type=Path, help='use a custom outline JSON instead of generating one')
    write.add_argument('--no-outline', action='store_true', help='skip planning the paragraph-by-paragraph section outline before writing')
    write.add_argument('--polish', action='store_true', help='run a second clarity-editing pass on every written section')
    write.add_argument('--polish-agent', help='a different agent for the clarity-editing pass (implies --polish)')
    write.add_argument('--polish-model')
    write.add_argument('--review', action='store_true', help='then review the whole draft once')
    write.add_argument('--review-agent', help='a different agent for the review')
    write.add_argument('--review-model')
    for name in ('status', 'verify'):
        subs.add_parser(name).add_argument('out', type=Path)
    run = subs.add_parser('running', help='Mark an experiment RUNNING')
    run.add_argument('out', type=Path)
    run.add_argument('experiment')
    result = subs.add_parser('result', help='Record a finished experiment and its evidence')
    result.add_argument('out', type=Path)
    result.add_argument('experiment')
    result.add_argument('status', choices=report.FINISHED)
    result.add_argument('--metrics', type=Path, help='JSON object of metric name to value')
    result.add_argument('--verdict', default='')
    result.add_argument('--job-id', default='')
    result.add_argument('--commit', default='')
    result.add_argument('--files', nargs='*', default=[])
    result.add_argument('--narrative-file', type=Path)
    amend = subs.add_parser('amend', help='Change a frozen field as a numbered amendment')
    amend.add_argument('out', type=Path)
    amend.add_argument('experiment')
    amend.add_argument('field')
    amend.add_argument('value')
    amend.add_argument('--reason', required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == 'init':
            rows = _rows(args.run_dir / 'proposals.jsonl')
            wanted = args.ids or ([r['id'] for r in _rows(args.run_dir / 'selected.jsonl')]
                                  if (args.run_dir / 'selected.jsonl').exists() else [r['id'] for r in rows])
            unknown = set(wanted) - {r['id'] for r in rows}
            if unknown:
                raise ValueError('unknown proposal ids: ' + ', '.join(sorted(unknown)))
            chosen = [r for r in rows if r['id'] in wanted]
            gaps = json.loads((args.run_dir / 'gaps.json').read_text()).get('gaps', []) if (args.run_dir / 'gaps.json').exists() else []
            goal = (args.run_dir / 'goal.md').read_text() if (args.run_dir / 'goal.md').exists() else ''
            method = args.method_file.read_text() if args.method_file else ''
            risks = sorted({risk for r in chosen for risk in r['bundle'].get('risks', [])})
            if args.paper:
                from src.ideation.literature.corpus import load_corpus
                from . import paper
                from .spec import load_spec
                corpus_dir = args.corpus_dir or args.run_dir / 'literature'
                context = paper.build_context(
                    goal=goal, gaps=gaps, proposals=chosen, method_text=method,
                    task_notes=args.task_notes.read_text() if args.task_notes else '',
                    corpus=load_corpus(corpus_dir) if (corpus_dir / 'manifest.json').exists() else ())
                print(paper.init_paper_report(args.out, title=args.title, context=context, proposals=chosen,
                                              spec=load_spec(args.spec) if args.spec else None))
                return 0
            print(report.init_report(args.out, title=args.title, goal=goal, proposals=chosen, gaps=gaps,
                                     method_text=method, risks=risks))
        elif args.command == 'create':
            from src.ideation.role_runner import RoleAgent
            from src.research_discovery.artifacts import Steps
            from src.research_discovery.token_ledger import TokenLedger
            from . import create
            args.out.mkdir(parents=True, exist_ok=True)
            ledger = TokenLedger(args.out)
            steps = Steps(args.out / 'create_steps', RoleAgent(args.agent, args.model, args.reasoning_effort), ledger=ledger)
            reviewer = RoleAgent(args.review_agent, args.review_model, args.reasoning_effort) if args.review_agent else None
            polisher = RoleAgent(args.polish_agent, args.polish_model, args.reasoning_effort) if args.polish_agent else None
            print(create.create_report(
                args.out, steps, idea=args.idea if args.idea is not None else args.idea_file.read_text(), title=args.title,
                corpus_specs=args.source, corpus_dir=args.corpus_dir,
                lit_review=args.lit_review.read_text() if args.lit_review else '',
                method_text=args.method_file.read_text() if args.method_file else '',
                task_notes=args.task_notes.read_text() if args.task_notes else '',
                gaps=json.loads(args.gaps.read_text()).get('gaps') if args.gaps else None,
                glossary=json.loads(args.glossary.read_text()) if args.glossary else None,
                review_agent=reviewer, polish_agent=polisher, write=not args.no_write,
                derive_rounds=args.derive_rounds, polish=args.polish, outline=not args.no_outline))
            print('\n'.join(ledger.lines()))
        elif args.command == 'write':
            from src.ideation.role_runner import RoleAgent
            from src.research_discovery.artifacts import Steps
            from src.research_discovery.token_ledger import TokenLedger
            from . import paper
            ledger = TokenLedger(args.out)
            steps = Steps(args.out / 'write_steps', RoleAgent(args.agent, args.model, args.reasoning_effort), ledger=ledger)
            polisher = RoleAgent(args.polish_agent, args.polish_model, args.reasoning_effort) if args.polish_agent else None
            outline_data = json.loads(args.outline.read_text()) if args.outline else None
            counts = paper.write_sections(
                args.out, steps, only=args.only, polish=args.polish, polish_agent=polisher,
                outline=not args.no_outline and outline_data is None, outline_data=outline_data)
            print('\n'.join(f'{sid}\t{words} words' for sid, words in counts.items()) or 'no sections written')
            if args.review:
                reviewer = RoleAgent(args.review_agent, args.review_model, args.reasoning_effort) if args.review_agent else None
                result = paper.review_report(args.out, steps, agent=reviewer)
                print(f"review: {result['verdict']}, {len(result['issues'])} issues (REVIEW.md)")
            print('\n'.join(ledger.lines()))
        elif args.command == 'status':
            experiments = json.loads((args.out / report.EXPERIMENTS).read_text())
            for e in experiments:
                print(f"{e['id']}\t{e['status']}\t{e['verdict'] or '-'}\t{e['title']}")
        elif args.command == 'verify':
            problems = report.verify(args.out)
            print('\n'.join(problems) or 'ok')
            return 1 if problems else 0
        elif args.command == 'running':
            report.set_status(args.out, args.experiment, 'RUNNING')
        elif args.command == 'result':
            metrics = json.loads(args.metrics.read_text()) if args.metrics else None
            narrative = args.narrative_file.read_text() if args.narrative_file else ''
            print(report.record_result(args.out, args.experiment, args.status, metrics=metrics, job_id=args.job_id,
                                       commit=args.commit, files=args.files, verdict=args.verdict, narrative=narrative))
        elif args.command == 'amend':
            print(report.amend(args.out, args.experiment, args.field, args.value, args.reason))
        return 0
    except (ValueError, KeyError, OSError) as exc:
        print(f'agsci report: {exc}', file=sys.stderr)
        return 2
