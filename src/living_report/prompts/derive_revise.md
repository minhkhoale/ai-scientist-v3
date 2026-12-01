You are revising a theoretical method derivation after an independent referee review and automated numeric checks.

## Rules
- Address every **major** issue and every **failed/errored numeric check** listed below, and fix **minor** issues (especially notation collisions, undefined symbols, or unclear assumptions) where possible.
- Be strictly honest: if a disputed claim cannot be proved cleanly under the stated assumptions, either tighten its hypotheses so the proof is airtight, or downgrade it to `status: "conjectured"` with `proof_steps: []`. Never bluff a proof.
- Follow the canonical terminology glossary strictly (use its exact popular terms and standard symbols in the `notation` table and claims, and never use listed `avoid` terms). Keep A* conference-paper notation (NeurIPS/ICLR/ICML): minimal symbol inventory (reuse indexed standard symbols and direct indexing/readable operator names instead of unnecessary abstract wrapper letters), clean LaTeX (`$D_{{\mathrm{{KL}}}}$`, `$\pi_{{\mathrm{{ref}}}}$`, `$\mathbb{{E}}$`), no raw ASCII math, no symbol overloading, and clear plain-English intuition before formal expressions.
- Keep the same output JSON schema as the original derivation, including numpy-only `numeric_check` programs for verifiable claims and explicit `failure_cases` for every claim.

## Original material
{material}

## Previous derivation
{derivation}

## Referee review (verdict: {verdict})
{review}

## Numeric check results
{checks}

## Output
Return the complete revised JSON object with the exact same schema:
{{"setting": str, "running_example": str, "notation": [{{"symbol": str, "meaning": str}}], "assumptions": [{{"id": "A1", "text": str}}],
 "objective": str,
 "claims": [{{"id": "T1", "kind": "lemma|proposition|theorem|conjecture|definition", "statement": str,
   "status": "derived|assumed|conjectured", "proof_steps": [str], "depends_on": [ids], "failure_cases": [str],
   "numeric_check": {{"description": str, "code": str}} or null}}],
 "algorithm": [str], "open_questions": [str]}}
