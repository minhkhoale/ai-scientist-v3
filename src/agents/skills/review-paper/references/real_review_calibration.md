# Real Review Calibration Memory

Use this file to calibrate AI/ML paper reviews against real OpenReview/TMLR review behavior.

This memory is not a substitute for reading the paper, checking references, or running a literature/SOTA search. Apply it only after the mandatory anti-hallucination and literature checks.

## Current Strict Calibration Set

Strict calibration means the simulated review was produced only after the workflow created:

- a paper/source artifact
- a real-review aggregate
- a literature/SOTA artifact
- an anti-hallucination note
- a reference spot-check when the source exposed references

Current strict comparisons:

- TMLR accept as is: simulated `strong_accept`, real `strong_accept`, alignment `helpful`
- TMLR minor revision: simulated `weak_accept`, real `weak_accept`, alignment `helpful`
- TMLR reject: simulated `reject`, real `reject`, alignment `helpful`
- EMNLP main: simulated `accept`, real `accept`, alignment `helpful`
- EMNLP Findings: simulated `borderline`, real `borderline`, alignment `helpful`
- EMNLP reject: simulated `reject`, real `reject`, alignment `helpful`
- UAI accept: simulated `accept`, real `accept`, alignment `helpful`
- UAI reject: simulated `reject`, real `reject`, alignment `helpful`

## Reviewer Lens Calibration

Personas are review-style lenses, not pretend independent expertise.

- empirical benchmark skeptic: often slightly more conservative than the final panel when empirical breadth or variance is incomplete
- theory mechanism purist: often slightly more conservative when novelty is mostly an application or synthesis of known methods
- systems and reproducibility realist: often slightly more conservative when compute, code, scalability, or deployment details are unclear
- field impact calibrator: often best matches final accept/reject decisions because final panels synthesize significance, fit, and fixability

Do not average personas mechanically. A good meta-review explains why a conservative lens is outweighed, or why it is decisive.

## Venue-Level Decision Patterns

### Relative Venue Bar

Before assigning a recommendation, identify the publication track and calibrate to its relative bar. Do not collapse all positive outcomes into one generic "accept."

High-level mapping:

- Top NLP/ML main tracks (`ACL`, `EMNLP`, `NAACL`, `NeurIPS`, `ICML`, `ICLR`): require a contribution competitive with a selective flagship venue. Technical soundness alone is insufficient. The paper should offer clear novelty, significance, strong evidence, current baselines, and useful insight or artifact value for the venue community.
- Secondary archival tracks (`ACL Findings`, `EMNLP Findings`, similar findings-style tracks): require soundness, relevance, clarity, and usefulness, but can tolerate more limited novelty or excitement. These map to internal `borderline` relative to main-track decisions.
- Archival review journals (`TMLR`, `JMLR`, similar): emphasize technical correctness, completeness, clarity, and durable value. TMLR minor revision can be positive even when a top-conference main-track reviewer would call the same paper borderline on excitement.
- Specialized theory/statistics venues (`UAI`, `AISTATS`, COLT-adjacent work): require correctness and conceptual payoff for uncertainty, statistical learning, causality, optimization, or theory audiences. Accessibility and motivation matter when the result is narrow.
- Lower-h5 selective venues (`WACV`, `BMVC`, `ICDM`, `WSDM`, `CIKM`, and similar): one band below the flagship main tracks. A solid, well-executed, moderately novel paper is genuinely competitive; `borderline` resolves either way on execution and fit. Do NOT import a stricter sibling venue's bar (e.g. ECCV/CVPR/ICCV onto WACV) — judge to this venue's own tier.
- Workshops/shared tasks: lower novelty and completeness bar, but no relaxation on honesty, factual correctness, metric validity, or claim-evidence alignment.

Recommendation discipline:

- `strong_accept`: unusually broad, decisive, or field-shaping for that venue's main track; not just "good."
- `accept`: clears the main-track bar for significance, evidence, and venue relevance.
- `weak_accept`: positive but with meaningful concerns; for top main tracks this should still be competitive, not merely sound.
- `borderline`: publishable or Findings-level work, but not clearly above the main-track bar.
- `reject`: evidence, novelty, correctness, clarity, reproducibility, or fit does not support publication in the requested track.

### TMLR

TMLR accepts mature, archival papers even when reviewers request clarifications, extra discussion, or modest additional experiments.

`accept as is` pattern:

- central contribution is technically sound and clearly useful
- reviewers agree the work is interesting and relevant
- remaining issues are presentation, extra analysis, or optional empirical breadth
- strong agreement after rebuttal can justify `strong_accept`

`accept with minor revision` pattern:

- contribution clears the bar but needs targeted revisions
- common issues: related-work positioning, constants/assumptions, clarity of algorithms, integration of rebuttal explanations
- decision should often be `weak_accept`, not `borderline`, when reviewers agree proofs/contribution are sound

`reject` pattern:

- interesting idea but evidence remains insufficient after revision/rebuttal
- common issues: unfair or weak baselines, high variance, unclear benefit over strong baselines, missing ablations, unconvincing added complexity
- TMLR rejects when a revision improves the paper but not enough to establish archival reliability

`additional case lesson: pathway-level EHR modeling`:

- Papers with moderate technical novelty but a useful systems or integration contribution can still clear TMLR if the claims are narrowed honestly and the evidence package is broad.
- A single-dataset retrospective evaluation is not automatically fatal for TMLR when the paper is positioned as a feasibility or pathway-level modeling study rather than a generalization or deployment claim.
- Missing ideal baselines matter, but are not always decisive when task definitions, input spaces, and output spaces only partially overlap; reviewers may accept a paper that is transparent about these comparability limits and adds matched-subset analyses.
- In longitudinal EHR modeling, baseline complaints should be graded by true task overlap. A missing direct MIMIC-IV trajectory or multitask forecasting baseline can be serious, while comparisons to partly overlapping systems (for example, note-centric, concept-centric, or restricted-variable models) are often treated as informative but non-decisive if the paper clearly separates "broader coverage" from "better modeling".
- Clinical or application-facing papers can still receive positive evidence judgments when they add plausibility, subgroup, or error-mode analyses during revision, even if they do not yet provide prospective clinical validation.
- For this kind of paper, overclaiming about deployment readiness or scalability across institutions is more damaging than moderate novelty. Narrowing the title, abstract, and conclusion to the demonstrated scope can be enough to move a paper from doubtful to publishable.
- Calibration implication: if a reviewer's main remaining concerns are "better baseline coverage would strengthen the paper", "external validation is still missing", and "the framing should be narrower", this often maps better to `weak_accept` / `Leaning Accept` than to `reject`, provided the core retrospective claims are supported.

### EMNLP

EMNLP is a top NLP conference. Main-track acceptance favors practical relevance, clarity, and reusable contribution, but it still requires a contribution competitive with a selective flagship NLP venue. Moderate novelty can clear the bar only when the evidence is strong, the framing is clearly NLP-relevant, baselines are current, and the paper offers reusable insight, artifact value, or clear empirical payoff.

`main` pattern:

- useful contribution in an active NLP area
- clear problem framing and plausible empirical gains
- current, fair baselines and task setup for the subfield
- analysis or ablations that explain why the method works, not only that it wins
- contribution rises above routine application, small benchmark gain, or "yet another prompting/fine-tuning recipe"
- concerns about variance, sensitivity, or baseline breadth are not fatal if the method is well motivated, likely useful, and still competitive for a top NLP main track
- decision should often be `accept`, not `strong_accept`, unless the contribution is unusually broad or decisive

`Findings` pattern:

- interesting and sound idea, but only moderately exciting
- technical novelty is limited or mostly an extension to a new modality/task
- baseline or dataset-split concerns remain but do not undermine publishability
- useful artifact, dataset, analysis, or negative result whose value is real but below main-track significance
- map to internal `borderline` when comparing to main-conference decisions

`reject` pattern:

- ambitious framing but empirical evidence does not support the claim
- missing strong contemporary baselines is often decisive
- unclear metrics, weak QA/task results, or unresolved reproducibility concerns can outweigh novelty
- paper is technically sound but too incremental, narrow, or weakly analyzed for EMNLP main and not clearly useful enough for Findings
- if the real decision says `Reject`, ensure parser reads the actual `decision:` field, not phrases like `Reasons to reject` inside an accepted decision

### ACL / NAACL

Use the same flagship NLP bar as EMNLP unless the call explicitly defines a different track. Main-track acceptance requires more than correctness: the paper should matter to a substantial NLP audience or establish a reusable resource, method, analysis, or benchmark. Findings-style tracks tolerate lower excitement but still require soundness and clear value.

`main` pattern:

- strong NLP relevance and clear contribution over current literature
- convincing empirical or analytical evidence, including task-appropriate baselines
- broad enough interest for the ACL-family main program
- limitations and ethical/reproducibility issues are handled responsibly

`Findings / borderline` pattern:

- sound and useful, but novelty/significance is moderate
- limited scope, limited analysis, or some non-fatal baseline/data concerns
- likely useful to a subcommunity but not clearly main-track competitive

`reject` pattern:

- weak claim-evidence fit, missing obvious baselines, unclear task formulation, or poor reproducibility
- primarily an engineering/application paper without enough NLP insight or reusable value

### NeurIPS / ICML / ICLR

These are top general ML venues. The main-track bar is usually higher on novelty, generality, and empirical/theoretical rigor than findings-style NLP tracks.

`main` pattern:

- clear technical or scientific novelty, not only a useful implementation variant
- rigorous comparison to current baselines and ablations that isolate the claimed mechanism
- significance beyond one narrow dataset or product-style use case
- reproducibility details sufficient for independent scrutiny
- for empirical LLM papers, evaluation must go beyond fragile leaderboards or single-judge claims when central claims are broad

`borderline` pattern:

- technically sound and useful, but too incremental, narrow, or weakly analyzed for a flagship ML main track
- evidence suggests promise but does not yet establish the stronger novelty/generalization claim

`reject` pattern:

- missing current baselines or critical controls
- broad claims supported by narrow experiments
- novelty is mostly packaging of known components without decisive evidence of new insight

### UAI

UAI accepts useful uncertainty/robustness/theory contributions even when novelty is moderate, but rejects work that remains too inaccessible or practically under-justified.

`accept` pattern:

- coherent integration of known tools can clear the bar if the problem is important and the guarantee/framework is useful
- novelty may be moderate when the paper extends existing methods to a meaningful setting
- empirical tradeoffs must be explained carefully, especially coverage vs set size or robustness vs usability

`reject` pattern:

- theoretically interesting but too specialized, hard to understand, or insufficiently connected to practice
- unclear payoff for the broader UAI audience is a serious issue
- high background burden can be decisive when the contribution is not distilled clearly

### AISTATS

AISTATS has a statistical ML bar: correctness, evaluation protocol, uncertainty/estimation claims, and methodological clarity matter more than broad system spectacle. Incremental empirical work can clear the bar when it gives a clean statistical insight, a reliable benchmark lesson, or a well-justified method with strong controls.

`accept` pattern:

- technically correct method, theorem, estimator, evaluation protocol, or empirical analysis
- clear relevance to statistical ML, probabilistic modeling, optimization, causality, inference, or robust evaluation
- assumptions and limitations are stated precisely
- empirical claims include strong baselines, uncertainty/variance reporting where relevant, and ablations that isolate the claimed mechanism

`borderline` pattern:

- sound and useful but narrow, mostly empirical, or weakly differentiated from known methods
- theory is correct but payoff is unclear, or experiments are promising but insufficiently controlled

`reject` pattern:

- weak assumptions, missing proofs/controls, unjustified metrics, or unclear statistical payoff
- result reads as generic ML engineering without enough statistical or methodological contribution for AISTATS

## Common Calibration Lessons

- Do not punish a paper solely because novelty is moderate; real panels often accept useful, well-executed work.
- Do not reward a paper solely because the idea is interesting; real panels reject when evidence, baselines, or clarity do not support the claim.
- Missing strong baselines are most damaging when the paper already cites or clearly knows the baseline family.
- Findings/borderline decisions often mean "sound and moderately exciting," not "bad paper."
- Rebuttal matters: if reviewers say concerns were addressed, calibrate upward; if concerns remain after revision, calibrate downward.
- Literature/SOTA search quality matters. If the search is noisy, explicitly say so and avoid unverified missing-baseline claims.
- An uncertain OpenAlex reference match is not evidence of fabrication; it is a flag for manual follow-up.
- PRESENTATION IS NOT A WEAKNESS. Typos, arithmetic-transcription slips, non-conformable notation, and wording nits collapse to one optional minor line — never a numbered major weakness — unless a defect changes the correctness of a claim the decision rests on. Senior reviewers who caught the same nits still wrote "minor weaknesses: none"; listing a paragraph of nits beside substantive concerns distorts their weight.
- CLAIM-STRENGTH DISCIPLINE. Before writing "borrowed", "transposition", "incremental", or "relabeling", name (a) what is the SAME as the prior work and (b) what had to be NEWLY ESTABLISHED for it to hold in this setting. If (b) is non-empty, the verb is "adapts"/"extends", not "transposes"/"borrows", and the criticism scales to the size of the gap the authors closed — not to lexical/citation overlap. Transporting a known intuition into a new regime and making it precise is real work, not borrowing. (Still incremental if the mechanism is genuinely established in adjacent prior art with only a relabeling on top — but that verdict must survive this test, not rest on citation overlap.)
- REGIME-AWARE SEEDS. Absent multi-seed/error-bars is a caveat on confidence in a CLOSE margin, not a standalone decision-lowering weakness. For large-model or expensive-training regimes where single runs are the community norm, do not make "run ≥3 seeds on a model this size" a headline blocker; phrase it as "single-run, consistent with venue norms at this scale."
- DECISION-SEVERITY GATE. A full `reject` requires one DEMONSTRATED fatal flaw (a claim contradicted by the paper's own numbers, a shown-not-hypothesized unfair-comparison/leakage problem, or a central claim whose isolating evidence is absent). "Many discounts, no single demonstrated fatal flaw" maps to `weak_reject`/`borderline`. Weigh the paper's single strongest contribution opposite its worst flaw before landing; the length of the weakness list must not, by itself, harden the decision a notch.

## Meta-Review Heuristics

When synthesizing persona reviews:

- final decision should track the strongest evidence threshold, not the harshest single reviewer
- weigh field-impact and fixability heavily for conference accept decisions
- weigh completeness and archival maturity heavily for TMLR
- preserve conservative empirical/systems concerns as required revisions when they are not fatal
- make the decision rationale venue-specific

## Decision Mapping

Use these internal mappings for compare-to-real calibration:

- oral/top-tier accept: `strong_accept`
- poster/main accept: `accept`
- Findings/minor revision/borderline publication: `borderline` or `weak_accept` depending on venue
- TMLR accept with minor revision: `weak_accept`
- reject: `reject`

Do not force every venue into one scale without recording the venue-specific meaning.
