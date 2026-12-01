"""The outline a report is written to. Edit it (or pass your own JSON) to control depth and content."""
import json
from pathlib import Path

BLOCK_KINDS = ('progress', 'experiments', 'prereg', 'amendments', 'results', 'risks', 'evidence', 'derivation')

DEFAULT_SPEC = {'sections': [
    {'id': 'abstract', 'title': 'Abstract', 'kind': 'generated', 'min_words': 150, 'max_words': 260, 'write_last': True,
     'purpose': 'Follow Widom technical-paper style: keep background to 1 sentence, then state the problem, your concrete approach, and main contributions in plain active English, closing with 1-2 clean sentences on what is checked versus PENDING. No internal IDs (T1, X1, G1), no per-experiment hyperparameters/GPU-hours, and no repeating PENDING in every sentence.',
     'required': ['problem', 'approach', 'established versus pending'],
     'inputs': ['goal', 'glossary', 'gaps', 'experiments_summary', 'evidence', 'previous']},
    {'id': 'progress', 'title': 'Research objective and progress', 'kind': 'block', 'block': 'progress'},
    {'id': 'introduction', 'title': '1. Introduction', 'kind': 'generated', 'min_words': 350, 'max_words': 750,
     'purpose': 'Follow Widom 5-paragraph introduction structure: (1) what is the problem, (2) why it is interesting and important, (3) why it is hard and why naive approaches fail, (4) why prior work has not solved it (naming the gaps with their gap ids) and how our approach differs, and (5) key components of our approach, what will be measured, and specific limitations/unverified claims. Use a concrete running example if supplied; no full equations or experiment tables.',
     'required': ['motivating problem', 'the gap with its gap ids', 'the idea', 'what is measured',
                  'contributions stated as claims not yet verified'],
     'inputs': ['goal', 'glossary', 'gaps', 'corpus', 'lit_review', 'experiments_summary']},
    {'id': 'preliminaries', 'title': '2. Preliminaries', 'kind': 'generated', 'min_words': 250, 'max_words': 600,
     'purpose': 'Concisely fix notation, definitions, assumptions, and the objective being optimised, clearly separating standard background from our formulation. Ground abstract objects with the running example if supplied; include a compact Notation table.',
     'required': ['notation and definitions taken from the method text', 'the objective being optimised'],
     'inputs': ['glossary', 'method_text', 'derivation', 'goal']},
    {'id': 'method', 'title': '3. Method', 'kind': 'generated', 'min_words': 500, 'max_words': 1600,
     'purpose': 'Present the method top-down like a NeurIPS/ICLR paper: (1) open with a 2-3 sentence roadmap and bottleneck intuition (anchored in the running example if supplied), (2) explain each core mechanism, assumptions, and failure cases in causal active English with explicit display equations for every update rule, objective/regularization term, schedule, trigger, and training target, (3) include a concise numbered training/inference algorithm showing how the pieces fit together, and (4) if formal theorems or propositions are central to the paper, state the key results as standalone bold blocks (e.g., **Theorem 1 (...).**) with their main equations and a 1-2 sentence intuition/sketch while deferring full proofs and secondary lemmas to Appendix A (omit theorem blocks for purely empirical/algorithmic papers).',
     'required': ['each proposal mechanism', 'assumptions', 'failure cases', 'derivations or a PENDING (derivation) marker'],
     'inputs': ['glossary', 'method_text', 'derivation', 'proposals', 'previous']},
    {'id': 'related', 'title': '4. Related work', 'kind': 'generated', 'min_words': 300, 'max_words': 650,
     'purpose': 'Group the literature by theme and contrast it with each gap. Cite only corpus ids.',
     'required': ['grouped by theme', 'contrast with each gap', 'citations are corpus ids'],
     'inputs': ['glossary', 'corpus', 'lit_review', 'gaps', 'experiments_summary']},
    {'id': 'setup', 'title': '5.1 Experimental setup', 'kind': 'generated', 'min_words': 200, 'max_words': 500,
     'purpose': 'Describe the tasks, baselines, metrics, seeds, and compute budget concisely without duplicating the Section 5.2 table row by row.',
     'required': ['task and baseline', 'metric', 'budget and seeds'],
     'inputs': ['glossary', 'task_notes', 'experiments', 'proposals']},
    {'id': 'experiments', 'title': '5.2 Required experiments', 'kind': 'block', 'block': 'experiments'},
    {'id': 'prereg', 'title': '5.3 Preregistration', 'kind': 'block', 'block': 'prereg'},
    {'id': 'amendments', 'title': '5.4 Amendments', 'kind': 'block', 'block': 'amendments'},
    {'id': 'results', 'title': '5.5 Results', 'kind': 'block', 'block': 'results'},
    {'id': 'discussion', 'title': '6. Discussion and limitations', 'kind': 'generated', 'min_words': 250, 'max_words': 550,
     'purpose': 'Say what each possible outcome would mean, name threats to validity, and state what is not established.',
     'required': ['what each outcome would mean', 'threats to validity', 'what is not established'],
     'inputs': ['glossary', 'experiments_summary', 'evidence', 'previous']},
    {'id': 'conclusion', 'title': '7. Conclusion', 'kind': 'generated', 'min_words': 100, 'max_words': 250,
     'purpose': 'Summarise only what is supported by evidence and list the open items.',
     'required': ['supported findings only', 'open items'], 'inputs': ['glossary', 'experiments_summary', 'evidence']},
    {'id': 'risks', 'title': 'Risks', 'kind': 'block', 'block': 'risks'},
    {'id': 'derivation', 'title': 'Appendix A. Derivations and their status', 'kind': 'block', 'block': 'derivation'},
    {'id': 'evidence', 'title': 'Appendix B. Evidence and provenance', 'kind': 'block', 'block': 'evidence'},
]}

INPUTS = ('goal', 'idea', 'glossary', 'gaps', 'proposals', 'method_text', 'derivation', 'lit_review', 'task_notes', 'corpus', 'experiments',
          'experiments_summary', 'evidence', 'previous')


def validate_spec(spec):
    ids = [s['id'] for s in spec['sections']]
    if len(set(ids)) != len(ids):
        raise ValueError('section ids must be unique')
    for s in spec['sections']:
        if s['kind'] == 'block':
            if s.get('block') not in BLOCK_KINDS:
                raise ValueError(f"section {s['id']!r}: block must be one of {BLOCK_KINDS}")
        elif s['kind'] == 'generated':
            if not s.get('min_words', 0) > 0 or not s.get('required'):
                raise ValueError(f"section {s['id']!r}: generated sections need min_words and required elements")
            if s.get('max_words') is not None and s['max_words'] < s['min_words']:
                raise ValueError(f"section {s['id']!r}: max_words must be >= min_words")
            unknown = set(s.get('inputs', [])) - set(INPUTS)
            if unknown:
                raise ValueError(f"section {s['id']!r}: unknown inputs {sorted(unknown)}")
        else:
            raise ValueError(f"section {s['id']!r}: kind must be generated or block")
    return spec


def load_spec(path=None):
    spec = json.loads(Path(path).read_text()) if path else DEFAULT_SPEC
    return validate_spec(spec)
