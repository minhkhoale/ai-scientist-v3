"""Create a report from an idea: literature, gaps, derived method, experiment design, then the written paper."""
import json
import re
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write, build_corpus, load_corpus
from src.research_discovery.models import ValidationError
from . import derive as derivation
from . import paper
from .spec import DEFAULT_SPEC

PROMPTS = Path(__file__).parent / 'prompts'
MAX_LIT_REVIEW_CHARS = 20000
OPEN_STATUSES = ('conjecture', 'failed_check', 'disputed', 'derived_unchecked')


def _corpus_text(corpus, limit=500):
    return '\n'.join(f'[{c.id}] {c.title} ({c.year}): {" ".join(c.abstract.split())[:limit]}' for c in corpus)


def validate_glossary(raw):
    items = raw.get('glossary') if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise ValidationError('`glossary` must be a non-empty list')
    cleaned = []
    for entry in items:
        if not isinstance(entry, dict) or not str(entry.get('term', '')).strip() or not str(entry.get('meaning', '')).strip():
            raise ValidationError('each glossary entry needs non-empty `term` and `meaning`')
        avoid = entry.get('avoid') or []
        if not isinstance(avoid, list) or not all(isinstance(a, str) for a in avoid):
            raise ValidationError(f"glossary term {entry['term']!r}: `avoid` must be a list of strings")
        cleaned.append({
            'term': str(entry['term']).strip(),
            'symbol': str(entry.get('symbol') or '').strip(),
            'meaning': str(entry['meaning']).strip(),
            'avoid': [a.strip() for a in avoid if a.strip()],
        })
    return cleaned


def render_glossary(glossary):
    if not glossary:
        return 'No glossary supplied.'
    lines = []
    for entry in glossary:
        sym = f" ({entry['symbol']})" if entry.get('symbol') else ''
        avoid = f" (avoid: {', '.join(entry['avoid'])})" if entry.get('avoid') else ''
        lines.append(f"- **{entry['term']}**{sym}: {entry['meaning']}{avoid}")
    return '\n'.join(lines)


def validate_gaps(raw, corpus_ids):
    gaps = raw.get('gaps') if isinstance(raw, dict) else None
    if not isinstance(gaps, list) or not gaps:
        raise ValidationError('`gaps` must be a non-empty list')
    seen = set()
    for gap in gaps:
        if not re.fullmatch(r'G\d+', str(gap.get('id', ''))) or gap['id'] in seen:
            raise ValidationError('gap ids must be unique and look like G1, G2')
        seen.add(gap['id'])
        if not gap.get('statement') or not gap.get('why_open'):
            raise ValidationError(f"{gap['id']}: statement and why_open are required")
        evidence = gap.get('evidence')
        if not isinstance(evidence, list) or not evidence or set(evidence) - corpus_ids:
            raise ValidationError(f"{gap['id']}: evidence must be a non-empty list of corpus ids; unknown: "
                                  f"{sorted(set(evidence or []) - corpus_ids)}")
    return gaps


def validate_design(raw, claims):
    experiments = raw.get('experiments') if isinstance(raw, dict) else None
    if not isinstance(experiments, list) or not experiments:
        raise ValidationError('`experiments` must be a non-empty list')
    known, covered = {c['id']: c for c in claims}, set()
    for e in experiments:
        for key in ('claim_id', 'title', 'question', 'baseline', 'stages', 'metric', 'threshold', 'falsifier', 'analysis'):
            if not isinstance(e.get(key), str) or not e[key].strip():
                raise ValidationError(f"experiment {e.get('title', '?')!r}: `{key}` must be a non-empty string")
        if e['claim_id'] not in known:
            raise ValidationError(f"unknown claim_id {e['claim_id']!r}")
        if not isinstance(e.get('gpu_hours'), (int, float)) or e['gpu_hours'] < 0 or not isinstance(e.get('seeds'), int) or e['seeds'] < 1:
            raise ValidationError(f"{e['title']!r}: gpu_hours must be a number >= 0 and seeds an integer >= 1")
        if not re.search(r'\d', e['threshold']):
            raise ValidationError(f"{e['title']!r}: the threshold must contain a number")
        covered.add(e['claim_id'])
    need = {c['id'] for c in claims if c['final_status'] in OPEN_STATUSES and c['kind'] != 'definition'}
    if need - covered:
        raise ValidationError('claims with no experiment: ' + ', '.join(sorted(need - covered)))
    return experiments, raw.get('risks', [])


def design_to_proposals(experiments, risks, assessed):
    claims = {c['id']: c for c in assessed['claims']}
    rows = []
    for i, e in enumerate(experiments, 1):
        claim = claims[e['claim_id']]
        rows.append({'id': f'design_{i}', 'elo': 0.0, 'bundle': {
            'title': e['title'], 'statement': f"{claim['id']} ({derivation.BADGE[claim['final_status']]}): {e['question']}",
            'mechanism': f"Tests {claim['id']} under the derived method (see Section 3 and Appendix A).", 'gap_id': '',
            'falsifier': {'description': e['falsifier'], 'measurement': e['metric']},
            'first_experiment': {'description': e['question'], 'scale': f"{e['stages']} Baseline: {e['baseline']}. Seeds: {e['seeds']}. "
                                 f"Analysis: {e['analysis']}", 'success_criterion': e['threshold'],
                                 'compute_estimate_gpu_hours': e['gpu_hours']},
            'risks': list(risks) + [f'confound: {c}' for c in e.get('confounds', [])]}})
    return rows


def create_report(out, steps, *, idea, title, corpus_specs=(), corpus_dir=None, lit_review='', method_text='', task_notes='',
                  gaps=None, glossary=None, review_agent=None, polish_agent=None, python=None, spec=None, write=True, review=True,
                  derive_rounds=1, polish=False, outline=True):
    """Run the whole chain. Every model step is cached, so a failed run resumes where it stopped."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    directory = Path(corpus_dir) if corpus_dir else out / 'literature'
    if corpus_specs:
        build_corpus(directory, list(corpus_specs), require_nonempty=True)
    corpus = load_corpus(directory) if (directory / 'manifest.json').exists() else []
    corpus_ids = {c.id for c in corpus}
    lit_text = lit_review.strip()[:MAX_LIT_REVIEW_CHARS]
    if glossary is None and corpus:
        g_prompt = (PROMPTS / 'glossary.md').read_text().format(idea=idea, corpus=_corpus_text(corpus, 400))
        glossary = derivation.run_checked(steps, 'report_glossary', 'glossary', g_prompt, validate_glossary)
    elif glossary is not None:
        glossary = validate_glossary(glossary)
    else:
        glossary = []
    if glossary:
        _atomic_write(out / 'glossary.json', (json.dumps({'glossary': glossary}, indent=2, ensure_ascii=False) + '\n').encode())
    glossary_text = render_glossary(glossary)
    if gaps is None:
        prompt = (PROMPTS / 'gaps.md').read_text().format(idea=idea, corpus=_corpus_text(corpus) or 'No corpus.', lit_review=lit_text or 'None.')
        gaps = derivation.run_checked(steps, 'report_gaps', 'gaps', prompt, lambda raw: validate_gaps(raw, corpus_ids))
    assessed = derivation.derive(out, steps, {'idea': idea, 'canonical terminology glossary': glossary_text if glossary else '',
                                              'gaps': json.dumps(gaps, ensure_ascii=False), 'literature': _corpus_text(corpus, 300),
                                              'literature review': lit_text, 'method text supplied by the user': method_text.strip()},
                                 review_agent=review_agent, max_rounds=derive_rounds, **({'python': python} if python else {}))
    design_prompt = (PROMPTS / 'design.md').read_text().format(
        idea=idea, gaps=json.dumps(gaps, ensure_ascii=False), derivation=derivation.render(assessed), task_notes=task_notes or 'None.')
    experiments, risks = derivation.run_checked(steps, 'report_design', 'design', design_prompt, lambda raw: validate_design(raw, assessed['claims']))
    proposals = design_to_proposals(experiments, risks, assessed)
    context = paper.build_context(goal=idea, gaps=gaps, proposals=proposals, method_text=method_text, task_notes=task_notes,
                                  corpus=corpus, derivation=derivation.render(assessed), lit_review=lit_text, idea=idea, glossary=glossary)
    path = paper.init_paper_report(out / 'report', title=title, context=context, proposals=proposals, spec=spec or DEFAULT_SPEC)
    if write:
        paper.write_sections(out / 'report', steps, polish=polish, polish_agent=polish_agent, outline=outline)
        if review:
            paper.review_report(out / 'report', steps, agent=review_agent)
    return path
