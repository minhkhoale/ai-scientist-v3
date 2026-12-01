"""Write a deep, paper-like report section by section, grounded in the run's own artifacts."""
import json
import re
from pathlib import Path

from src.ideation.literature.corpus import _atomic_write
from src.research_discovery.models import ValidationError
from . import experiments as exp
from . import report as rep
from .blocks import block, read_block, replace_block
from .spec import DEFAULT_SPEC, load_spec

CONTEXT = 'context.json'
SPEC_FILE = 'spec.json'
OUTLINE_JSON = 'outline.json'
OUTLINE_MD = 'outline.md'
PENDING_SECTION = '**PENDING**: this section has not been written yet. Run `agsci report write`.'
_CITATION = re.compile(r'\bL[0-9a-f]{8}\b')
_HEADING = re.compile(r'^#{1,2}\s', re.M)
PROMPTS = Path(__file__).parent / 'prompts'
MAX_PREVIOUS_CHARS = 6000
MAX_REVIEW_DRAFT_CHARS = 60000
ABSTRACT_CHARS = 700
_FROZEN_AT = re.compile(r'frozen at [0-9T:+-]+Z?')


def build_context(*, goal, gaps, proposals, method_text='', task_notes='', corpus=(), derivation='', lit_review='', idea='', glossary=()):
    return {
        'goal': goal.strip(), 'idea': (idea or goal).strip(), 'method_text': method_text.strip(), 'task_notes': task_notes.strip(),
        'derivation': derivation.strip(), 'lit_review': lit_review.strip(), 'glossary': list(glossary),
        'gaps': [{'id': g['id'], 'statement': ' '.join(str(g.get('statement', '')).split())} for g in gaps],
        'proposals': [{'id': r['id'], 'title': r['bundle']['title'], 'statement': r['bundle']['statement'],
                       'mechanism': r['bundle'].get('mechanism', ''), 'gap_id': r['bundle'].get('gap_id', ''),
                       'falsifier': r['bundle'].get('falsifier', {}), 'first_experiment': r['bundle'].get('first_experiment', {}),
                       'risks': r['bundle'].get('risks', [])} for r in proposals],
        'corpus': [{'id': c.id, 'title': c.title, 'year': c.year, 'abstract': ' '.join(c.abstract.split())[:ABSTRACT_CHARS]}
                   for c in corpus]}


def init_paper_report(out, *, title, context, proposals, spec=None):
    """Create the report skeleton and freeze the preregistration. Generated sections start as PENDING."""
    out = Path(out)
    spec = spec or DEFAULT_SPEC
    if (out / rep.REPORT).exists():
        raise FileExistsError(f'{out / rep.REPORT} exists')
    if not proposals:
        raise ValueError('at least one proposal is required')
    out.mkdir(parents=True, exist_ok=True)
    experiments = [exp.experiment_from_proposal(i, row) for i, row in enumerate(proposals, 1)]
    prereg = {'hash': exp.prereg_hash(experiments), 'frozen_at': exp.now(), 'frozen': exp.frozen_view(experiments)}
    risks = sorted({r for p in context['proposals'] for r in p['risks']})
    bodies = {
        'progress': rep._render_progress(experiments, []),
        'experiments': rep._render_experiments(experiments),
        'prereg': f"Thresholds, metrics and falsifiers were frozen at {prereg['frozen_at']}. SHA-256 `{prereg['hash']}`. "
                  'Later changes are numbered amendments.',
        'amendments': rep._render_amendments([]),
        'risks': '\n'.join(f'- {" ".join(str(r).split())}' for r in risks) or 'None recorded.',
        'evidence': rep._render_evidence([]),
        'derivation': context.get('derivation') or 'No derivation was produced for this report.',
        'results': '\n\n'.join(block(f"result-{e['id']}", rep._render_result(e, [])) for e in experiments)}
    lines = [f'# {title}', '']
    for section in spec['sections']:
        lines += ['#' * section.get('level', 2) + ' ' + section['title'], '']
        if section['kind'] == 'generated':
            lines += [block(f"sec-{section['id']}", PENDING_SECTION), '']
        else:
            lines += [bodies[section['block']], '' ] if section['block'] == 'results' else [block(section['block'], bodies[section['block']]), '']
    rep._write(out / rep.EXPERIMENTS, experiments)
    rep._write(out / rep.EVIDENCE, [])
    rep._write(out / rep.AMENDMENTS, [])
    rep._write(out / rep.PREREG, prereg)
    rep._write(out / CONTEXT, context)
    rep._write(out / SPEC_FILE, spec)
    _atomic_write(out / rep.REPORT, '\n'.join(lines).encode())
    return out / rep.REPORT


def _render_input(name, ctx, out, written):
    experiments, evidence, _ = rep._state(out)
    if name == 'goal':
        return ctx['goal'] or 'No goal text supplied.'
    if name == 'glossary':
        entries = ctx.get('glossary') or []
        if not entries:
            return 'No glossary supplied.'
        lines = []
        for entry in entries:
            sym = f" ({entry['symbol']})" if entry.get('symbol') else ''
            avoid = f" (avoid: {', '.join(entry['avoid'])})" if entry.get('avoid') else ''
            lines.append(f"- **{entry['term']}**{sym}: {entry['meaning']}{avoid}")
        return '\n'.join(lines)
    if name == 'gaps':
        return '\n'.join(f"- {g['id']}: {g['statement']}" for g in ctx['gaps']) or 'No gaps supplied.'
    if name == 'proposals':
        return '\n\n'.join(
            f"### {p['id']} {p['title']} (gap {p['gap_id']})\nClaim: {p['statement']}\nMechanism: {p['mechanism']}\n"
            f"Falsifier: {p['falsifier'].get('description', '')} Measurement: {p['falsifier'].get('measurement', '')}\n"
            f"First experiment: {p['first_experiment'].get('description', '')} Scale: {p['first_experiment'].get('scale', '')} "
            f"Success: {p['first_experiment'].get('success_criterion', '')}\nRisks: {'; '.join(p['risks'])}"
            for p in ctx['proposals'])
    if name == 'idea':
        return ctx.get('idea') or ctx['goal']
    if name == 'derivation':
        return ctx.get('derivation') or 'No derivation supplied. Do not state derivations; mark them **PENDING (derivation)**.'
    if name == 'lit_review':
        return ctx.get('lit_review') or 'No literature review supplied.'
    if name == 'method_text':
        if ctx['method_text']:
            return ctx['method_text']
        if ctx.get('derivation'):
            return 'No separate user method text supplied; use the derivation input.'
        return 'No method text supplied. Do not state derivations; mark them **PENDING (derivation)**.'
    if name == 'task_notes':
        return ctx['task_notes'] or 'No task notes supplied.'
    if name == 'corpus':
        return '\n'.join(f"[{c['id']}] {c['title']} ({c['year']}): {c['abstract']}" for c in ctx['corpus']) or 'No corpus supplied.'
    if name == 'experiments':
        return rep._render_experiments(experiments)
    if name == 'experiments_summary':
        return '\n'.join(
            f"- {e['id']} [{e['status']}{(' / ' + e['verdict']) if e.get('verdict') else ''}] {e['title']}: "
            f"{e['claim']} (metric: {e['metric']}; budget: {e['cost_gpu_hours']} GPU-h)"
            for e in experiments) or 'No experiments recorded.'
    if name == 'evidence':
        return rep._render_evidence(evidence) + '\n\n' + '\n'.join(
            f"[{v['id']}] {v['experiment']}: {json.dumps(v['metrics'], ensure_ascii=False)}" for v in evidence)
    if name == 'previous':
        return '\n\n'.join(f"## {t}\n{b[:MAX_PREVIOUS_CHARS]}" for t, b in written) or 'Nothing written yet.'
    raise ValueError(name)


def validate_outline(raw, section_ids):
    if not isinstance(raw, dict):
        raise ValidationError('outline must be a JSON object')
    story = str(raw.get('story', '')).strip()
    if not story:
        raise ValidationError('outline needs a non-empty `story`')
    raw_sections = raw.get('sections')
    if not isinstance(raw_sections, dict):
        raise ValidationError('outline needs a `sections` object mapping section ids to paragraph lists')
    cleaned = {}
    for sid in section_ids:
        paras = raw_sections.get(sid)
        if not isinstance(paras, list) or not paras:
            raise ValidationError(f'outline is missing a non-empty paragraph list for section {sid!r}')
        items = []
        for idx, p in enumerate(paras, 1):
            if not isinstance(p, dict):
                raise ValidationError(f'outline section {sid!r} paragraph {idx} must be an object')
            label = str(p.get('paragraph', '')).strip()
            points = [str(pt).strip() for pt in (p.get('key_points') or []) if str(pt).strip()] if isinstance(p.get('key_points'), list) else []
            role = str(p.get('story_role', '')).strip()
            check = str(p.get('reader_check', '')).strip()
            if not label or not points or not role or not check:
                raise ValidationError(f'outline section {sid!r} paragraph {idx} needs paragraph, key_points, story_role, and reader_check')
            items.append({'paragraph': label, 'key_points': points, 'story_role': role, 'reader_check': check})
        cleaned[sid] = items
    return {'story': story, 'sections': cleaned}


def render_section_outline(outline, section_id):
    paras = (outline.get('sections') or {}).get(section_id) or []
    if not paras:
        return ''
    lines = [f"**Paper story:** {outline.get('story', '')}", '']
    for idx, p in enumerate(paras, 1):
        lines.append(f"{idx}. **{p['paragraph']}**")
        for pt in p['key_points']:
            lines.append(f"   - {pt}")
        lines.append(f"   - *Story role:* {p['story_role']}")
        lines.append(f"   - *Reader & necessity check:* {p['reader_check']}")
    return '\n'.join(lines)


def render_outline_md(outline, spec):
    lines = ['# Paper Outline', '', '## Story', '', outline.get('story', ''), '']
    for s in spec['sections']:
        if s['kind'] != 'generated':
            continue
        paras = (outline.get('sections') or {}).get(s['id']) or []
        if not paras:
            continue
        lines.extend([f"## {s['title']} (`{s['id']}`)", ''])
        for idx, p in enumerate(paras, 1):
            lines.append(f"{idx}. **{p['paragraph']}**")
            for pt in p['key_points']:
                lines.append(f"   - {pt}")
            lines.append(f"   - *Story role:* {p['story_role']}")
            lines.append(f"   - *Reader & necessity check:* {p['reader_check']}")
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def plan_outline(out, steps, *, agent=None):
    """Plan the paper story and bullet-point paragraph outline for every generated section. Cached by prompt hash."""
    out = Path(out)
    spec = load_spec(out / SPEC_FILE)
    ctx = json.loads((out / CONTEXT).read_text())
    generated = [s for s in spec['sections'] if s['kind'] == 'generated']
    section_ids = [s['id'] for s in generated]
    sections_desc = '\n'.join(
        f"- `{s['id']}` ({s['title']}, {s['min_words']}-{s.get('max_words', '?')} words): {s['purpose']} Required: {'; '.join(s['required'])}"
        for s in generated
    )
    input_names = ('goal', 'glossary', 'gaps', 'corpus', 'derivation', 'method_text', 'experiments_summary')
    inputs = '\n\n'.join(f"### {name}\n{_render_input(name, ctx, out, [])}" for name in input_names)
    prompt = (PROMPTS / 'outline.md').read_text().format(sections=sections_desc, inputs=inputs)
    result = steps.run('report_outline', f'outline_{exp_hash(prompt)}', prompt,
                       lambda raw: validate_outline(raw, section_ids), agent=agent)
    rep._write(out / OUTLINE_JSON, result)
    _atomic_write(out / OUTLINE_MD, render_outline_md(result, spec).encode())
    return result


def section_prompt(section, ctx, out, written, retry_note='', outline=None):
    parts = [f"### {name}\n{_render_input(name, ctx, out, written)}" for name in section.get('inputs', [])]
    if outline is None and (Path(out) / OUTLINE_JSON).exists():
        outline = json.loads((Path(out) / OUTLINE_JSON).read_text())
    if outline:
        sec_outline = render_section_outline(outline, section['id'])
        if sec_outline:
            parts.append(f"### Section outline\n{sec_outline}")
    inputs = '\n\n'.join(parts)
    retry = f'\n## Your previous attempt was rejected\n{retry_note}\nFix exactly this and keep everything else.\n' if retry_note else ''
    max_words_line = f"\nMaximum length: {section['max_words']} words (be concise; do not exceed this)." if section.get('max_words') else ''
    return (PROMPTS / 'section.md').read_text().format(
        title=section['title'], purpose=section['purpose'], min_words=section['min_words'], max_words_line=max_words_line,
        required='\n'.join(f'- {r}' for r in section['required']), retry=retry, inputs=inputs), inputs


def validate_section(raw, section, ctx, inputs_text):
    """Raises ValidationError with a message the writer can feed back to the model."""
    body = raw.get('markdown') if isinstance(raw, dict) else None
    if not isinstance(body, str) or not body.strip():
        raise ValidationError('`markdown` must be a non-empty string')
    words = len(body.split())
    if words < 0.7 * section['min_words']:
        raise ValidationError(f"too short: {words} words, at least {section['min_words']} wanted")
    if _HEADING.search(body):
        raise ValidationError('do not write # or ## headings; use ### if needed')
    known = {c['id'] for c in ctx['corpus']}
    unknown = sorted(set(_CITATION.findall(body)) - known)
    if unknown:
        raise ValidationError('citations that are not corpus ids: ' + ', '.join(unknown))
    covers = {str(c).strip().lower() for c in raw.get('covers', [])} if isinstance(raw.get('covers'), list) else set()
    missing = [r for r in section['required'] if r.lower() not in covers]
    if missing:
        raise ValidationError('`covers` is missing required elements: ' + '; '.join(missing))
    try:
        exp.check_narrative(_strip_ids(body), [inputs_text, section['title']])
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    for entry in ctx.get('glossary') or []:
        for bad in entry.get('avoid') or []:
            if re.search(rf'\b{re.escape(bad)}\b', body, re.I):
                raise ValidationError(f"avoided term {bad!r} used; use canonical term {entry['term']!r} instead")
    max_words = section.get('max_words')
    if max_words and words > int(1.25 * max_words):
        raise ValidationError(f"too long: {words} words, keep under {max_words} words")
    return body.strip()


def _strip_ids(text):
    """Corpus ids, gap/experiment ids and small counting numbers are not measurements."""
    text = _CITATION.sub('', text)
    text = re.sub(r'\b[GXEA]\d+\b', '', text)
    text = re.sub(r'(?<![\w.,])(?:[0-9]|10)(?![\w.%,])', '', text)
    return re.sub(r'\b(?:19|20)\d\d\b', '', text)


def polish_prompt(section, draft, retry_note='', glossary=''):
    retry = f'\n## Your previous polish attempt was rejected\n{retry_note}\nFix exactly this and keep everything else.\n' if retry_note else ''
    max_words_line = f"\nMaximum length: {section['max_words']} words (be concise; do not exceed this)." if section.get('max_words') else ''
    glossary_block = f'\n## Canonical terminology glossary\n{glossary}\n' if glossary and glossary != 'No glossary supplied.' else ''
    return (PROMPTS / 'polish.md').read_text().format(
        title=section['title'], min_words=section['min_words'], max_words_line=max_words_line,
        required='\n'.join(f'- {r}' for r in section['required']), glossary=glossary_block, retry=retry, draft=draft)


def write_sections(out, steps, *, only=None, attempts=2, polish=False, polish_agent=None, outline=False, outline_data=None):
    """Write every generated section (or `only` ids). Returns {section id: words}. Cached by input hash."""
    out = Path(out)
    spec = load_spec(out / SPEC_FILE)
    ctx = json.loads((out / CONTEXT).read_text())
    text = (out / rep.REPORT).read_text()
    written, counts = [], {}
    generated = [s for s in spec['sections'] if s['kind'] == 'generated']
    active_outline = None
    if outline_data is not None:
        active_outline = validate_outline(outline_data, [s['id'] for s in generated])
        rep._write(out / OUTLINE_JSON, active_outline)
        _atomic_write(out / OUTLINE_MD, render_outline_md(active_outline, spec).encode())
    elif outline:
        active_outline = plan_outline(out, steps)
    ordered = [s for s in generated if not s.get('write_last')] + [s for s in generated if s.get('write_last')]
    for section in ordered:
        sid = section['id']
        if only and sid not in only:
            body = _existing(text, sid)
            if body:
                written.append((section['title'], body))
            continue
        retry_note, body, inputs_text = '', None, ''
        for attempt in range(attempts):
            prompt, inputs_text = section_prompt(section, ctx, out, written, retry_note, outline=active_outline)
            step = f"{sid}_{exp_hash(prompt)}"
            try:
                body = steps.run('report_section', step, prompt, lambda raw: validate_section(raw, section, ctx, inputs_text))
                break
            except ValidationError as exc:
                retry_note = str(exc)
        if body is None:
            raise ValidationError(f'section {sid} failed validation after {attempts} attempts: {retry_note}')
        if polish or polish_agent is not None:
            p_retry, polished = '', None
            g_text = _render_input('glossary', ctx, out, written)
            for attempt in range(attempts):
                p_prompt = polish_prompt(section, body, p_retry, glossary=g_text)
                p_step = f"{sid}_polish_{exp_hash(p_prompt)}"
                try:
                    polished = steps.run(
                        'report_polish', p_step, p_prompt,
                        lambda raw: validate_section(raw, section, ctx, inputs_text),
                        agent=polish_agent,
                    )
                    break
                except ValidationError as exc:
                    p_retry = str(exc)
            if polished is not None:
                body = polished
        text = replace_block(text, f'sec-{sid}', body)
        _atomic_write(out / rep.REPORT, text.encode())
        written.append((section['title'], body))
        counts[sid] = len(body.split())
    return counts


def _existing(text, sid):
    try:
        body = read_block(text, f'sec-{sid}')
    except KeyError:
        return ''
    return '' if body.startswith('**PENDING**: this section') else body


def exp_hash(prompt):
    import hashlib
    return hashlib.sha256(prompt.encode()).hexdigest()[:10]


def review_report(out, steps, *, agent=None):
    """One independent review of the whole draft against the outline. Writes REVIEW.md and review.json."""
    out = Path(out)
    spec = load_spec(out / SPEC_FILE)
    outline = '\n'.join(f"- {s['id']}: {s['title']} ({s['kind']}); required: {'; '.join(s.get('required', []))}"
                        for s in spec['sections'])
    draft = _FROZEN_AT.sub('frozen at <timestamp>', (out / rep.REPORT).read_text())
    if len(draft) > MAX_REVIEW_DRAFT_CHARS:
        draft = draft[:MAX_REVIEW_DRAFT_CHARS] + '\n\n[Draft truncated for review length cap.]\n'
    prompt = (PROMPTS / 'review.md').read_text().format(outline=outline, draft=draft)

    def check(raw):
        if raw.get('verdict') not in ('ok', 'revise') or not isinstance(raw.get('issues'), list):
            raise ValidationError('review needs verdict ok|revise and an issues list')
        for issue in raw['issues']:
            if not {'section', 'severity', 'problem'} <= set(issue) or issue['severity'] not in ('major', 'minor'):
                raise ValidationError('each issue needs section, severity (major|minor) and problem')
        return raw

    result = steps.run('report_review', f'review_{exp_hash(prompt)}', prompt, check, agent=agent)
    rep._write(out / 'review.json', result)
    lines = [f"# Review ({result['verdict']})", ''] + [
        f"- **{i['severity']}** `{i['section']}`: {i['problem']}" for i in result['issues']]
    _atomic_write(out / 'REVIEW.md', ('\n'.join(lines) + '\n').encode())
    return result
