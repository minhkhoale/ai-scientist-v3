# Paper token workflow implementation plan

Goal: implement the six approved paper stages and per-stage usage reporting in both draft and edit entry points.

Architecture: a shared Python helper prepares compact source-linked evidence and a frozen plan, renders bounded draft/repair context, and validates plan references locally. Existing shell stages continue to run writers, figures, compile/grounding validators, reviews, and audits. A separate accounting helper derives stage usage from existing events without additional model calls.

- [x] Add bounded evidence packet and source/claim/citation validation. Preserve full sources for on-demand inspection and explicitly retain scientific-status distinctions.
- [x] Add a pre-draft plan agent contract with section/claim/citation mapping, figure list, and original exemplar notes; validate then freeze its hashes.
- [x] Draft once from packet and frozen plan with citations integrated; disable automatic post-draft weaving for this workflow.
- [x] Keep the existing batch validation gate, generating concise targeted repair context from all feedback and fresh independent agent invocations.
- [x] Run final global coherence/scientific-scope review through existing reviewer/audit infrastructure.
- [x] Add per-stage token usage, calls/tool counts, missing data and repair reporting.
- [x] Add regression tests for scientific-status/source preservation, invalid plans, frozen-plan mutation, compact prompts, and both shell integrations; syntax checks and focused test runs.

The user approved steps 1–6 and per-stage reporting in the preceding conversation. Default to this staged workflow; provide an explicit legacy escape hatch for compatibility. Do not run a live paid paper campaign for implementation verification.

Verification: focused scientific-boundary, shell integration, accounting, and existing paper regression tests pass. The broader selection has a pre-existing venue-catalog assertion that assumes only ALife/ICLR; the checkout already contains an untracked ICML venue. No live model campaign or measured token-savings claim is included.
