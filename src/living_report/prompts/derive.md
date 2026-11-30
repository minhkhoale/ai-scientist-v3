You are deriving the method for a research idea. A reviewer and numeric checks will examine every claim, so be exact and honest.

## Rules
- Define the setting, notation, assumptions and the objective first. Then give claims (definition, lemma, proposition, theorem or conjecture).
- **A* paper notation, terminology & clarity:**
  - Prefer standard, widely established terminology from the cited literature corpus over invented metaphors or unnecessary custom jargon. If the input idea uses informal or bespoke terms, map them to standard field terminology while preserving the exact meaning; only coin a new term when no standard name exists, and define it in one plain sentence.
  - Use clean, standard NeurIPS/ICLR/ICML notation with visually distinct symbols (e.g., $s_t, a_t, H, K, c, g_j, \beta, \gamma$).
  - Never overload a symbol or mix visually colliding letters (e.g., never use $K, k, \kappa$ together, or reuse $m$ for two different indices).
  - Keep the symbol inventory minimal: introduce a symbol only when it is reused. Write clean LaTeX math (`$D_{{\mathrm{{KL}}}}$`, `$\pi_{{\mathrm{{ref}}}}$`, `$\mathbb{{E}}$`) rather than raw ASCII identifiers (`D_KL`, `pi_ref_k`, `E_pi`).
  - Write `setting` and `claim` statements clearly: give a concise plain-English intuitive sentence before or alongside the formal math.
- Mark each claim `derived` only if you give proof steps (at least two, each a concrete step a reader can check). Mark it `assumed` if it is
  taken as given, and `conjectured` if you believe it but cannot prove it. A conjecture has no proof steps. Do not present a guess as a proof.
- Use only results that appear in the material below or that are standard textbook facts you state explicitly. Do not cite papers that are not listed.
- Every claim needs at least one failure case: a condition under which it does not hold.
- Where a claim can be tested numerically on a small instance (an identity, an inequality, an unbiasedness property), give `numeric_check`:
  a short Python program using only numpy that prints, as its LAST line, JSON like {{"passed": true, "detail": "max error 1e-9"}}. It must not
  read files, use the network or import os, sys, subprocess or socket. Set it to null when no honest check exists.
- State the method as a short numbered algorithm.
- Include a brief `running_example` (2-4 concrete sentences with small illustrative numbers) that makes the setting and mechanism easy to picture throughout the paper.
- List open questions that your derivation does not settle.

## Material
{material}

## Output
One JSON object:
{{"setting": str, "running_example": str, "notation": [{{"symbol": str, "meaning": str}}], "assumptions": [{{"id": "A1", "text": str}}],
 "objective": str,
 "claims": [{{"id": "T1", "kind": "lemma|proposition|theorem|conjecture|definition", "statement": str,
   "status": "derived|assumed|conjectured", "proof_steps": [str], "depends_on": [ids], "failure_cases": [str],
   "numeric_check": {{"description": str, "code": str}} or null}}],
 "algorithm": [str], "open_questions": [str]}}
