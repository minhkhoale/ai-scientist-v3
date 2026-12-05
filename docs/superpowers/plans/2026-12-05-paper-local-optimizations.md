# Paper local optimizations implementation plan

Goal: implement the approved stage-specific skills, safe local mechanical fixes, and validated artifact reuse.

- [x] Narrow active skills at each agent invocation, retaining scientific evidence and profile-specific writer contracts; keep custom skills and legacy behavior.
- [x] Apply bounded deterministic generated-preview repairs before host validation, log actions, and retain all scientific/citation decisions and validation gates.
- [x] Reuse plans/reference results/figure preparation only on matching input and output hashes and fresh local contract validation. Record cache hit/miss reasons; no reuse of unvalidated or stale artifacts.
- [x] Add regression tests for invalidation, missing/changed outputs, scientific-status changes, skills per stage, unsafe paths and non-editing repairs.
- [x] Run focused and existing paper/accounting regression checks, shell syntax and lint; document limits and actual observed checks.

The user approved these three optimizations directly. Existing dirty repository files are preserved. No live paid paper run is necessary for implementation verification; savings remain unmeasured until benchmarked.

Verification: 258 focused/existing paper, data, and accounting tests pass; the pre-existing venue-catalog assertion for an untracked ICML venue is deselected. New local tests execute actual staging/helper shell branches with fake agents; mechanical tests use fake local renderer executables and no model/network calls. Ruff, shell syntax, compilation and whitespace checks are included. Live token savings remain unmeasured.

Additional verification: real pdftoppm recovery succeeded for a temporary copy of method_loop.pdf, and a cache receipt for the real bibliography plus declared task alias produced a validated hit. Review findings for normal symlink aliases and preparation timestamps are covered by regressions. Existing manuscript artifacts were not changed by these checks.
