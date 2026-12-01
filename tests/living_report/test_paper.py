import json
import re

import pytest

from src.ideation.literature.sources import LiteratureRecord
from src.ideation.role_runner import RoleAgent
from src.living_report import cli, paper, report
from src.living_report.blocks import read_block
from src.research_discovery.artifacts import Steps
from src.research_discovery.models import ValidationError
from tests.living_report.test_living_report import proposal

CORPUS = [LiteratureRecord(id='L1a2b3c4d', title='Streaming diffusion policies', abstract='Window of actions.', year=2025)]


def make(tmp_path, spec=None):
    chosen = [proposal(1), proposal(2)]
    ctx = paper.build_context(goal='Solve X with K=8.', gaps=[{'id': 'G1', 'statement': 'gap one'}], proposals=chosen,
                              method_text='We define the soft advantage A.', corpus=CORPUS)
    return paper.init_paper_report(tmp_path / 'rep', title='T', context=ctx, proposals=chosen, spec=spec), tmp_path / 'rep'


def role(calls, body=None, covers=None, review=None):
    def run(name, prompt, **kw):
        calls.append(name)
        if name == 'report_review':
            return review or {'verdict': 'ok', 'issues': []}
        if name == 'report_outline':
            sids = re.findall(r'^- `([^`]+)`', prompt, re.M)
            return {'story': 'Solve X clearly.', 'sections': {
                sid: [{'paragraph': f'Beat for {sid}', 'key_points': ['Key point.'],
                       'story_role': 'Advances the story.', 'reader_check': 'Needed for clarity.'}]
                for sid in sids}}
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## Rules')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        return {'markdown': body if body is not None else ' '.join(['word'] * (words + 5)),
                'covers': required if covers is None else covers}
    return run


def steps(out, calls, **kw):
    return Steps(out / 'write_steps', RoleAgent('codex'), run_role_fn=role(calls, **kw))


def test_skeleton_has_every_section_and_pending_generated_blocks(tmp_path):
    path, out = make(tmp_path)
    text = path.read_text()
    for title in ('## Abstract', '## 1. Introduction', '## 3. Method', '## 5.2 Required experiments', '## 5.5 Results'):
        assert title in text
    assert 'block:sec-introduction' in text and text.count('this section has not been written yet') == 8
    assert 'block:result-X1' in text and report.verify(out) == []


def test_write_fills_generated_sections_and_second_run_costs_nothing(tmp_path):
    _, out = make(tmp_path)
    calls = []
    counts = paper.write_sections(out, steps(out, calls))
    assert set(counts) >= {'abstract', 'introduction', 'method', 'related'} and len(calls) == 8
    assert 'this section has not been written yet' not in (out / report.REPORT).read_text()
    paper.write_sections(out, steps(out, calls))
    assert len(calls) == 8


def test_only_rewrites_just_the_named_sections(tmp_path):
    _, out = make(tmp_path)
    calls = []
    paper.write_sections(out, steps(out, calls), only=['abstract'])
    assert calls == ['report_section'] and 'block:sec-method' in (out / report.REPORT).read_text()
    assert read_block((out / report.REPORT).read_text(), 'sec-method').startswith('**PENDING**')


@pytest.mark.parametrize('body,covers,message', [
    ('too short', None, 'too short'),
    ('## Heading\n' + ' '.join(['w'] * 400), None, 'headings'),
    (' '.join(['w'] * 400) + ' see Lffffffff', None, 'not corpus ids'),
    (' '.join(['w'] * 400) + ' accuracy reached 91.7', None, 'absent from the evidence'),
    (None, ['problem'], 'missing required'),
])
def test_validation_rejects_bad_sections_and_leaves_the_report_unchanged(tmp_path, body, covers, message):
    _, out = make(tmp_path)
    before = (out / report.REPORT).read_text()
    with pytest.raises(ValidationError, match=message):
        paper.write_sections(out, steps(out, [], body=body, covers=covers), only=['abstract'], attempts=1)
    assert (out / report.REPORT).read_text() == before


def test_a_rejected_attempt_is_retried_with_the_reason(tmp_path):
    _, out = make(tmp_path)
    prompts = []

    def flaky(name, prompt, **kw):
        prompts.append(prompt)
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## Rules')[0].splitlines() if l.startswith('- ')]
        return {'markdown': 'short' if len(prompts) == 1 else ' '.join(['w'] * 300), 'covers': required}
    paper.write_sections(out, Steps(out / 's', RoleAgent('codex'), run_role_fn=flaky), only=['abstract'])
    assert len(prompts) == 2 and 'too short' in prompts[1] and 'previous attempt was rejected' in prompts[1]


def test_numbers_and_ids_from_the_inputs_are_accepted(tmp_path):
    _, out = make(tmp_path)
    body = ' '.join(['w'] * 300) + ' The window uses K=8 and gap G1 and experiment X2 cites [L1a2b3c4d].'
    paper.write_sections(out, steps(out, [], body=body), only=['related'])
    assert '[L1a2b3c4d]' in (out / report.REPORT).read_text()
    assert paper._strip_ids('Total budget is 1,048 GPU-hours across 3 seeds.') == 'Total budget is 1,048 GPU-hours across  seeds.'


def test_results_update_still_works_after_writing(tmp_path):
    _, out = make(tmp_path)
    paper.write_sections(out, steps(out, []), only=['abstract'])
    report.record_result(out, 'X1', 'DONE', metrics={'m': 1.5}, verdict='supported')
    text = (out / report.REPORT).read_text()
    assert 'DONE (supported)' in text and 'sec-abstract' in text and report.verify(out) == []


def test_review_writes_issues_and_rejects_malformed_output(tmp_path):
    _, out = make(tmp_path)
    issues = {'verdict': 'revise', 'issues': [{'section': 'method', 'severity': 'major', 'problem': 'no assumptions stated'}]}
    result = paper.review_report(out, steps(out, [], review=issues))
    assert result['verdict'] == 'revise' and 'no assumptions stated' in (out / 'REVIEW.md').read_text()
    with pytest.raises(ValidationError):
        paper.review_report(tmp_path / 'rep', Steps(out / 'bad', RoleAgent('codex'),
                            run_role_fn=lambda *a, **k: {'verdict': 'maybe', 'issues': []}))


def test_custom_spec_is_validated_and_controls_the_outline(tmp_path):
    from src.living_report.spec import validate_spec
    with pytest.raises(ValueError):
        validate_spec({'sections': [{'id': 'a', 'title': 'A', 'kind': 'generated'}]})
    spec = {'sections': [
        {'id': 'summary', 'title': 'Summary', 'kind': 'generated', 'min_words': 20, 'purpose': 'p', 'required': ['one thing'], 'inputs': ['goal']},
        {'id': 'experiments', 'title': 'Experiments', 'kind': 'block', 'block': 'experiments'},
        {'id': 'results', 'title': 'Results', 'kind': 'block', 'block': 'results'}]}
    path, out = make(tmp_path, validate_spec(spec))
    assert path.read_text().count('\n## ') == 3
    paper.write_sections(out, steps(out, []))
    assert 'word word' in read_block((out / report.REPORT).read_text(), 'sec-summary')


def test_cli_init_paper_and_write(tmp_path, monkeypatch, capsys):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'proposals.jsonl').write_text(json.dumps(proposal(1)) + '\n')
    (run / 'gaps.json').write_text(json.dumps({'gaps': [{'id': 'G1', 'statement': 's'}]}))
    (run / 'goal.md').write_text('goal')
    out = tmp_path / 'rep'
    assert cli.main(['init', str(run), '--out', str(out), '--title', 'T', '--paper']) == 0
    assert (out / paper.CONTEXT).exists() and (out / paper.SPEC_FILE).exists()
    monkeypatch.setattr('src.research_discovery.artifacts.native_role', role([]))
    monkeypatch.setattr('src.research_discovery.artifacts.Steps.__init__', lambda self, root, agent, run_role_fn=None, ledger=None: (
        setattr(self, 'root', root), setattr(self, 'agent', agent), setattr(self, 'run_role_fn', role([])), setattr(self, 'ledger', ledger), None)[-1])
    assert cli.main(['write', str(out), '--only', 'abstract']) == 0
    assert 'abstract\t' in capsys.readouterr().out


def test_max_words_rejects_overly_verbose_sections(tmp_path):
    _, out = make(tmp_path)
    with pytest.raises(ValidationError, match='too long'):
        paper.write_sections(out, steps(out, [], body=' '.join(['word'] * 450)), only=['abstract'], attempts=1)


def test_abstract_is_written_last_and_derivation_suppresses_pending_method_note(tmp_path):
    chosen = [proposal(1)]
    ctx = paper.build_context(goal='Solve X.', gaps=[{'id': 'G1', 'statement': 'gap one'}], proposals=chosen,
                              method_text='', derivation='**Setting.** Derived math.', corpus=CORPUS)
    _, out = paper.init_paper_report(tmp_path / 'rep', title='T', context=ctx, proposals=chosen), tmp_path / 'rep'
    seen_titles, prompts = [], {}

    def capture(name, prompt, **kw):
        title = re.search(r'^Title: (.+)$', prompt, re.M).group(1)
        seen_titles.append(title)
        prompts[title] = prompt
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## Rules')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        return {'markdown': ' '.join(['word'] * (words + 5)), 'covers': required}

    paper.write_sections(out, Steps(out / 's', RoleAgent('codex'), run_role_fn=capture))
    assert seen_titles[-1] == 'Abstract'
    assert '## 3. Method' in prompts['Abstract']
    assert 'Do not state derivations; mark them **PENDING (derivation)**.' not in prompts['3. Method']


def test_polish_pass_runs_caches_and_falls_back_on_invalid_polish(tmp_path):
    _, out = make(tmp_path)
    calls = []

    def two_pass(name, prompt, **kw):
        calls.append(name)
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## ')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        if name == 'report_polish':
            return {'markdown': ' '.join(['clear'] * (words + 5)), 'covers': required}
        return {'markdown': ' '.join(['draft'] * (words + 5)), 'covers': required}

    s = Steps(out / 's', RoleAgent('codex'), run_role_fn=two_pass)
    paper.write_sections(out, s, only=['abstract'], polish=True)
    assert calls == ['report_section', 'report_polish']
    assert 'clear clear' in read_block((out / report.REPORT).read_text(), 'sec-abstract')
    paper.write_sections(out, s, only=['abstract'], polish=True)
    assert len(calls) == 2

    # If polish fails validation (e.g., invents an ungrounded number), keep the valid Pass 1 draft.
    _, out2 = make(tmp_path / 'fallback')

    def bad_polish(name, prompt, **kw):
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## ')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        if name == 'report_polish':
            return {'markdown': ' '.join(['bad'] * (words + 5)) + ' accuracy 99.9', 'covers': required}
        return {'markdown': ' '.join(['draft'] * (words + 5)), 'covers': required}

    paper.write_sections(out2, Steps(out2 / 's', RoleAgent('codex'), run_role_fn=bad_polish), only=['abstract'], polish=True)
    assert 'draft draft' in read_block((out2 / report.REPORT).read_text(), 'sec-abstract')


def test_glossary_avoid_terms_are_rejected_by_validation(tmp_path):
    chosen = [proposal(1)]
    ctx = paper.build_context(
        goal='Solve X.', gaps=[{'id': 'G1', 'statement': 'gap one'}], proposals=chosen, corpus=CORPUS,
        glossary=[{'term': 'denoising step', 'meaning': 'one reverse diffusion update', 'avoid': ['primitive replacement']}],
    )
    _, out = paper.init_paper_report(tmp_path / 'rep', title='T', context=ctx, proposals=chosen), tmp_path / 'rep'
    bad_body = ' '.join(['word'] * 180) + ' We run one primitive replacement per action.'
    with pytest.raises(ValidationError, match="use canonical term 'denoising step'"):
        paper.write_sections(out, steps(out, [], body=bad_body), only=['abstract'], attempts=1)


def test_outline_stage_saves_md_injects_into_section_prompts_and_caches(tmp_path):
    _, out = make(tmp_path)
    calls, section_prompts = [], {}

    def run(name, prompt, **kw):
        calls.append(name)
        if name == 'report_outline':
            sids = re.findall(r'^- `([^`]+)`', prompt, re.M)
            return {
                'story': 'Our paper bridges reactivity and coherence.',
                'sections': {
                    sid: [{
                        'paragraph': f'Opening beat for {sid}',
                        'key_points': [f'State the core point of {sid}.'],
                        'story_role': 'Connects directly to the paper story.',
                        'reader_check': 'Essential for reader clarity; defer proofs to Appendix A.',
                    }]
                    for sid in sids
                },
            }
        title = re.search(r'^Title: (.+)$', prompt, re.M).group(1)
        section_prompts[title] = prompt
        required = [l[2:] for l in prompt.split('Required elements')[1].split('## Rules')[0].splitlines() if l.startswith('- ')]
        words = int(re.search(r'Minimum length: (\d+) words', prompt).group(1))
        return {'markdown': ' '.join(['word'] * (words + 5)), 'covers': required}

    s = Steps(out / 's', RoleAgent('codex'), run_role_fn=run)
    paper.write_sections(out, s, only=['introduction'], outline=True)
    assert calls == ['report_outline', 'report_section']
    assert (out / paper.OUTLINE_JSON).exists() and (out / paper.OUTLINE_MD).exists()
    assert 'Our paper bridges reactivity and coherence.' in (out / paper.OUTLINE_MD).read_text()
    assert '### Section outline' in section_prompts['1. Introduction']
    assert 'Opening beat for introduction' in section_prompts['1. Introduction']
    # Resuming costs zero new calls.
    paper.write_sections(out, s, only=['introduction'], outline=True)
    assert len(calls) == 2




